from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import close_old_connections, connection, models, transaction
from django.db.utils import NotSupportedError
from django.test import TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from apps.accounts.models import Employee
from apps.academic_test_support import insert_fact
from apps.integrations.models import Organization
from apps.integrations.services import ADDRESS_SALT
from apps.payments.models import Payment, PaymentMethod
from apps.payments.services import PaymentServiceError, create_payment_attempt
from apps.reservations.models import Reservation
from apps.reservations.services import ReservationConflict, cancel_reservation, expire_reservation
from apps.rentals.issuance import ISSUE_PERMISSIONS, start_rental
from apps.rentals.models import Rental
from apps.rentals.returns import RETURN_PERMISSIONS, complete_return
from apps.rentals.services import INSPECT_PERMISSIONS, REPLACE_PERMISSIONS, record_pre_issue, replace_after_inspection
from apps.rentals.test_support import FixtureMixin

from . import services
from .models import RentalContract


class ContractFixtures(FixtureMixin):
    def setUp(self):
        super().setUp()
        self.stock = self.make_item()
        self.request = dict(
            customer_id=self.customer.pk, product_id=self.product.pk, pickup_point_id=self.point.pk,
            duration_days=2, party_type="individual", creation_key=uuid4(),
            expected_initial_amount=Decimal("576.00"),
            party_input={"full_name": "Учебный клиент", "address_token": signing.dumps(
                {"value": "Учебный адрес", "fias_id": None}, salt=ADDRESS_SALT)},
        )

    def settle_initial(self, contract, *, operation=None):
        operation = operation or self.pending(contract)
        return self.transition(contract, services.confirm_initial_payment, operation_id=operation,
                               amount=contract.initial_amount, resolved_at=timezone.now())

    def pending(self, contract):
        method = self.make_method(confirmed=True)
        with connection.cursor() as cursor:
            cursor.execute("UPDATE payment_method SET is_default = TRUE WHERE id = %s", [method.pk])
        operation = uuid4()
        self.transition(contract, services.mark_payment_pending, operation_id=operation,
                        payment_method_id=method.pk, amount=contract.initial_amount)
        return operation

    def transition(self, contract, service, **options):
        with transaction.atomic():
            services.lock_contract_for_payment(customer_id=contract.customer_id, contract_id=contract.pk)
            return service(contract_id=contract.pk, **options)

    def grant_employee(self, actor):
        for perm in set(ISSUE_PERMISSIONS + INSPECT_PERMISSIONS + REPLACE_PERMISSIONS + RETURN_PERMISSIONS):
            app, code = perm.split(".")
            actor.user_permissions.add(Permission.objects.get(content_type__app_label=app, codename=code))

    def issue_args(self, contract):
        return dict(actor_account_id=self.actor.pk, reservation_id=contract.reservation_id,
                    expected_assignment_id=contract.reservation.assignments.get(released_at__isnull=True).pk)


DEMO_LESSOR = dict(AC_LESSOR_NAME="Учебный арендодатель", AC_LESSOR_ADDRESS="Учебный адрес",
                   AC_LESSOR_INN="0000000000")


@override_settings(**DEMO_LESSOR)
class ContractLifecycleTests(ContractFixtures, TestCase):
    def test_quote_enforces_duration_and_decimal_amount_boundaries(self):
        ids = dict(product_id=self.product.pk, pickup_point_id=self.point.pk)
        for days, amount in ((1, "288.00"), (365, "105120.00")):
            self.assertEqual(services.quote_contract(**ids, duration_days=days)["initial_amount"], amount)
        for days in (0, 366, True, 1.5):
            with self.subTest(days=days), self.assertRaises(services.ContractError) as error:
                services.quote_contract(**ids, duration_days=days)
            self.assertEqual(error.exception.code, "invalid_input")
        self.tariff.hourly_rate = Decimal("0.04")
        models.Model.save(self.tariff, update_fields=("hourly_rate",))
        with self.assertRaises(services.ContractError) as error:
            services.quote_contract(**ids, duration_days=1)
        self.assertEqual(error.exception.code, "invalid_input")

    def test_create_snapshots_and_replay_without_second_booking(self):
        contract, created = services.create_contract(**self.request)
        self.assertTrue(created)
        self.assertEqual(contract.reservation.assigned_product_item_id, self.stock.pk)
        self.assertEqual(contract.planned_end_at - contract.planned_start_at, timedelta(days=2))
        self.assertEqual(contract.initial_amount, Decimal("576.00"))
        self.assertEqual(contract.party_snapshot["phone"], self.customer.phone)
        replay, created = services.create_contract(**self.request)
        self.assertFalse(created)
        self.assertEqual(replay.pk, contract.pk)
        with self.assertRaises(services.ContractError) as error:
            services.create_contract(**{**self.request, "duration_days": 3})
        self.assertEqual(error.exception.code, "idempotency_conflict")
        self.assertNotIn(self.request["party_input"]["address_token"], contract.creation_fingerprint)
        with patch("apps.contracts.creation.verify_address_token", side_effect=AssertionError("revalidated token")):
            self.assertEqual(services.create_contract(**self.request)[0].pk, contract.pk)

    def test_tariff_cannot_close_at_contract_start_before_issue(self):
        contract, _ = services.create_contract(**self.request)
        tariff = contract.tariff
        tariff.valid_to = contract.planned_start_at

        with self.assertRaises(ValidationError) as error:
            tariff.save(update_fields=("valid_to",))

        self.assertIn("valid_to", error.exception.message_dict)
        tariff.refresh_from_db()
        self.assertIsNone(tariff.valid_to)

    def test_tariff_can_close_between_contract_start_and_physical_issue(self):
        contract, _ = services.create_contract(**self.request)
        self.settle_initial(contract)
        self.grant_employee(self.actor)
        args = self.issue_args(contract)
        closure_at = contract.planned_start_at + timedelta(minutes=5)
        issue_at = contract.planned_start_at + timedelta(minutes=10)
        tariff = contract.tariff

        with patch("django.utils.timezone.now", return_value=issue_at):
            record_pre_issue(**args, condition_ok=True, completeness_ok=True)
            rental, _ = start_rental(**args)
            tariff.valid_to = closure_at
            tariff.save(update_fields=("valid_to",))

        tariff.refresh_from_db()
        self.assertEqual(tariff.valid_to, closure_at)
        self.assertEqual(rental.started_at, issue_at)
        self.assertEqual(rental.tariff_id, tariff.pk)

    def test_creation_does_not_log_personal_snapshots_in_sql_debugging(self):
        marker = "synthetic-private-contract-name"
        party = {**self.request["party_input"], "full_name": marker}
        with CaptureQueriesContext(connection) as queries, self.assertLogs("django.db.backends", level="DEBUG") as log:
            contract, _ = services.create_contract(**{**self.request, "party_input": party})
        self.assertEqual(contract.party_snapshot["full_name"], marker)
        self.assertNotIn(marker, str(list(queries)))
        self.assertNotIn(marker, "\n".join(log.output))

    def test_stale_price_rolls_back_booking_and_inventory_then_create_is_possible(self):
        with self.assertRaises(services.ContractError) as error:
            services.create_contract(**{**self.request, "expected_initial_amount": Decimal("1.00")})
        self.assertEqual(error.exception.code, "stale_quote")
        self.assertFalse(RentalContract.objects.exists())
        self.assertFalse(Reservation.objects.filter(assigned_product_item=self.stock).exists())
        self.stock.refresh_from_db()
        self.assertEqual(self.stock.status, "available")
        self.assertTrue(services.create_contract(**self.request)[1])

    def test_organization_snapshot_survives_changes_to_source(self):
        organization = insert_fact(Organization, inn="0000000000", kpp="", ogrn="0000000000000",
                                   name="Учебная организация", legal_address="Первый адрес", source="dadata",
                                   fetched_at=timezone.now())
        contract, _ = services.create_contract(**{**self.request, "party_type": "organization", "party_input": {
            "organization_id": str(organization.pk), "representative_name": "Учебный представитель", "confirmed": True,
        }})
        organization.legal_address = "Исправленный адрес"
        models.Model.save(organization, update_fields=("legal_address",))
        contract.refresh_from_db()
        self.assertEqual(contract.party_snapshot["legal_address"], "Первый адрес")
        self.assertEqual(contract.party_snapshot["organization_id"], str(organization.pk))

    def test_pending_guards_cancellation_and_success_is_applied_once(self):
        contract, _ = services.create_contract(**self.request)
        operation = self.pending(contract)
        with self.assertRaises(ReservationConflict):
            cancel_reservation(contract.reservation_id)
        resolved_at = timezone.now()
        for _ in range(2):
            with transaction.atomic():
                services.lock_contract_for_payment(customer_id=self.customer.pk, contract_id=contract.pk)
                services.confirm_initial_payment(contract_id=contract.pk, operation_id=operation,
                                                 amount=contract.initial_amount, resolved_at=resolved_at)
        contract.refresh_from_db()
        self.assertEqual(contract.status, "paid")
        self.assertEqual(contract.total_paid_amount, contract.initial_amount)
        self.assertEqual(list(contract.transitions.values_list("to_status", flat=True)),
                         ["awaiting_payment", "payment_pending", "paid"])

    def test_pending_expiry_is_a_hold_and_late_failure_releases(self):
        contract, _ = services.create_contract(**self.request)
        operation = self.pending(contract)
        later = contract.reservation.expires_at + timedelta(seconds=1)
        with patch("django.utils.timezone.now", return_value=later):
            self.assertFalse(expire_reservation(contract.reservation_id))
            self.stock.refresh_from_db()
            self.assertEqual(self.stock.status, "reserved")
            self.transition(contract, services.reject_initial_payment, operation_id=operation, resolved_at=later)
        contract.refresh_from_db()
        self.stock.refresh_from_db()
        self.assertEqual((contract.status, contract.reservation.status, self.stock.status), ("cancelled", "expired", "available"))
        self.assertIsNone(contract.payment_method_id)

    def test_late_success_needs_attention_and_keeps_the_open_assignment(self):
        contract, _ = services.create_contract(**self.request)
        operation = self.pending(contract)
        later = contract.current_end_at + timedelta(minutes=5)
        with patch("django.utils.timezone.now", return_value=later):
            self.settle_initial(contract, operation=operation)
            self.assertFalse(expire_reservation(contract.reservation_id))
        contract.refresh_from_db()
        self.assertTrue(contract.requires_attention)
        self.assertEqual(contract.status, "paid")
        self.assertTrue(contract.reservation.assignments.filter(released_at__isnull=True).exists())
        method = contract.payment_method
        method.status = PaymentMethod.Status.INACTIVE
        with self.assertRaises(NotSupportedError):
            method.save()
        with self.assertRaises(NotSupportedError):
            PaymentMethod.objects.filter(pk=method.pk).update(status=PaymentMethod.Status.INACTIVE)

    def test_inactive_customer_cannot_start_payment_but_trusted_pending_result_still_resolves(self):
        contract, _ = services.create_contract(**self.request)
        method = self.make_method(confirmed=True)
        self.customer.is_active = False
        self.customer.save(update_fields=("is_active",))
        with self.assertRaises(services.ContractError) as error:
            self.transition(contract, services.mark_payment_pending, operation_id=uuid4(),
                            payment_method_id=method.pk, amount=contract.initial_amount)
        self.assertEqual(error.exception.code, "permission_denied")
        self.customer.is_active = True
        self.customer.save(update_fields=("is_active",))
        operation = self.pending(contract)
        self.customer.is_active = False
        self.customer.save(update_fields=("is_active",))
        resolved = self.settle_initial(contract, operation=operation)
        self.assertEqual(resolved.status, "paid")
        self.assertIsNone(resolved.pending_operation_ref)
        with self.assertRaises(services.ContractError) as error:
            services.get_contract(customer_id=self.customer.pk, contract_id=contract.pk)
        self.assertEqual(error.exception.code, "permission_denied")

    def test_paid_refusal_keeps_damage_and_blocks_availability(self):
        contract, _ = services.create_contract(**self.request)
        self.settle_initial(contract)
        self.grant_employee(self.actor)
        inspection, _, assignment = replace_after_inspection(
            **self.issue_args(contract), condition_ok=False, completeness_ok=True,
            problems=[{"problem_type": "damage", "description": "Учебное повреждение"}],
            reason="damaged", decline_replacement=True, completion_reason="declined",
        )
        contract.refresh_from_db()
        self.stock.refresh_from_db()
        self.assertEqual(inspection.product_item_id, self.stock.pk)
        self.assertIsNone(assignment.released_at)
        self.assertEqual((contract.status, contract.reservation.status, self.stock.status), ("paid", "active", "unavailable"))
        self.assertTrue(contract.requires_attention)
        with self.assertRaises(ReservationConflict):
            start_rental(**self.issue_args(contract))
        self.assertFalse(Rental.objects.filter(reservation=contract.reservation).exists())

    def test_paid_issue_after_reservation_ttl_then_extension_and_return(self):
        contract, _ = services.create_contract(**self.request)
        self.grant_employee(self.actor)
        args = self.issue_args(contract)
        with self.assertRaises(ReservationConflict):
            start_rental(**args)
        settled = self.settle_initial(contract)
        outsider = self.make_customer(account_type="employee")
        Employee.objects.create(account=outsider, pickup_point=self.other_point)
        self.grant_employee(outsider)
        self.tariff.valid_to = contract.reservation.expires_at
        models.Model.save(self.tariff, update_fields=("valid_to",))
        just_after_ttl = contract.reservation.expires_at + timedelta(minutes=3)
        with patch("django.utils.timezone.now", return_value=just_after_ttl):
            self.assertFalse(expire_reservation(contract.reservation_id))
            record_pre_issue(**args, condition_ok=True, completeness_ok=True)
            with self.assertRaises(PermissionDenied):
                start_rental(**{**args, "actor_account_id": outsider.pk})
            rental, created = start_rental(**args)
            replay, second_created = start_rental(**args)
            terms = services.get_extension_terms(customer_id=self.customer.pk, contract_id=contract.pk)
            operation, extension = uuid4(), uuid4()
            extension_args = dict(operation_id=operation, expected_current_end_at=terms["old_end_at"],
                                  new_end_at=terms["new_end_at"], amount=terms["amount"])
            self.transition(contract, services.reserve_extension, **extension_args)
            self.transition(contract, services.release_extension, operation_id=operation)
            contract.refresh_from_db()
            self.assertEqual((contract.current_end_at, contract.total_paid_amount),
                             (terms["old_end_at"], contract.initial_amount))
            extension_args["operation_id"] = uuid4()
            self.transition(contract, services.reserve_extension, **extension_args)
        self.assertTrue(created)
        self.assertFalse(second_created)
        self.assertEqual(replay.pk, rental.pk)
        self.assertEqual((rental.tariff_id, rental.hourly_rate_applied, rental.payment_method_id),
                         (contract.tariff_id, contract.hourly_rate_applied, settled.payment_method_id))
        return_args = dict(actor_account_id=self.actor.pk, rental_id=rental.pk, condition_ok=True, completeness_ok=True)
        with self.assertRaises(ReservationConflict):
            complete_return(**return_args)
        later = terms["old_end_at"] + timedelta(hours=5)
        with patch("django.utils.timezone.now", return_value=later):
            for _ in range(2):
                self.transition(contract, services.apply_extension, **extension_args, extension_id=extension,
                                resolved_at=later)
            rental, _, _ = complete_return(**return_args)
        contract.refresh_from_db()
        self.stock.refresh_from_db()
        self.assertEqual((contract.status, self.stock.status), ("completed", "available"))
        self.assertEqual(rental.ended_at, later)
        self.assertEqual(contract.current_end_at, terms["new_end_at"])
        self.assertEqual(rental.final_amount, 2 * contract.initial_amount)
        with patch("apps.payments.services.get_payment_adapter") as adapter, self.assertRaises(PaymentServiceError):
            create_payment_attempt(rental_id=rental.pk, idempotency_key=str(uuid4()))
        adapter.assert_not_called()
        self.assertFalse(Payment.objects.filter(rental=rental).exists())

    def test_paid_replacement_keeps_contract_and_an_employee_sees_current_assignment(self):
        contract, _ = services.create_contract(**self.request)
        self.settle_initial(contract)
        self.grant_employee(self.actor)
        self.actor.user_permissions.add(Permission.objects.get(content_type__app_label="rentals", codename="view_inspection"))
        spare = self.make_item()
        args = self.issue_args(contract)
        _, reservation, assignment = replace_after_inspection(
            **args, condition_ok=False, completeness_ok=True,
            problems=[{"problem_type": "damage", "description": "Учебное повреждение"}],
            reason="damaged", replacement_item_id=spare.pk,
        )
        self.assertEqual(reservation.assigned_product_item_id, spare.pk)
        self.assertEqual(assignment.sequence_no, 2)
        self.assertEqual(reservation.contract.pk, contract.pk)
        self.assertEqual(reservation.contract.status, "paid")
        with self.assertRaises(ReservationConflict):
            start_rental(**args)

        client = APIClient()
        client.force_login(self.actor)
        response = client.get(f"/api/employee/reservations/{reservation.pk}/inspections/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["contract_id"], str(contract.pk))
        self.assertEqual(response.data["expected_assignment_id"], assignment.pk)
        self.assertTrue(response.data["contract_can_issue"])
        self.assertNotIn("party_snapshot", response.data)

    def test_http_owner_csrf_server_fields_and_cancel_replay(self):
        client = APIClient(enforce_csrf_checks=True)
        self.assertEqual(client.get("/api/contracts/").status_code, 403)
        client.force_login(self.customer)
        payload = {key: value for key, value in self.request.items() if key != "customer_id"}
        payload.update(creation_key=str(payload["creation_key"]), expected_initial_amount="576.00")
        self.assertEqual(client.post("/api/contracts/", payload, format="json").status_code, 403)
        client.get("/api/auth/csrf/")
        csrf = {"HTTP_X_CSRFTOKEN": client.cookies["csrftoken"].value}
        bad = client.post("/api/contracts/", {**payload, "status": "paid"}, format="json", **csrf)
        self.assertEqual((bad.status_code, bad.data["code"]), (400, "invalid_input"))
        quote = client.post("/api/contracts/quote/", {key: payload[key] for key in (
            "product_id", "pickup_point_id", "duration_days")}, format="json", **csrf)
        self.assertEqual((quote.status_code, quote.data["initial_amount"], quote.data["available_count"]), (200, "576.00", 1))
        self.assertFalse(RentalContract.objects.exists())
        created = client.post("/api/contracts/", payload, format="json", **csrf)
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data["status"], "awaiting_payment")
        self.assertTrue(created.data["planned_start_at"].endswith("Z"))
        self.assertEqual(created["Cache-Control"], "private, no-store")
        contract_id = created.data["id"]
        path = f"/api/contracts/{contract_id}/"
        self.assertEqual(client.post("/api/contracts/", payload, format="json", **csrf).status_code, 200)
        for _ in range(2):
            cancelled = client.post(path + "cancel/", {}, format="json", **csrf)
            self.assertEqual((cancelled.status_code, cancelled.data["status"]), (200, "cancelled"))
        client.force_login(self.other_customer)
        self.assertEqual(client.get("/api/contracts/").data, [])
        self.assertEqual(client.get(path).status_code, 404)


@override_settings(**DEMO_LESSOR)
class ContractRaceTests(ContractFixtures, TransactionTestCase):
    def race(self, *actions):
        start = Barrier(len(actions), timeout=10)

        def run(action):
            close_old_connections()
            try:
                start.wait()
                return action()
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=len(actions)) as pool:
            return list(pool.map(run, actions))

    def test_last_item_cannot_be_allocated_to_two_contracts(self):
        def create(customer):
            try:
                contract, _ = services.create_contract(**{**self.request, "customer_id": customer.pk,
                                                          "creation_key": uuid4()})
                return contract.reservation.assigned_product_item_id
            except services.ContractError as error:
                return error.code

        outcomes = self.race(lambda: create(self.customer), lambda: create(self.other_customer))
        self.assertCountEqual(outcomes, [self.stock.pk, "no_availability"])
        self.assertEqual(RentalContract.objects.count(), 1)
        self.assertEqual(self.stock.reservation_assignments.filter(released_at__isnull=True).count(), 1)

    def test_parallel_replay_creates_one_contract(self):
        def create():
            contract, created = services.create_contract(**self.request)
            return contract.pk, created

        first, second = self.race(create, create)
        self.assertEqual(first[0], second[0])
        self.assertCountEqual([first[1], second[1]], [True, False])

    def test_legacy_expiry_and_late_success_preserve_hold_under_concurrency(self):
        contract, _ = services.create_contract(**self.request)
        operation = self.pending(contract)
        later = contract.reservation.expires_at + timedelta(minutes=1)
        with patch("django.utils.timezone.now", return_value=later):
            expired, paid = self.race(lambda: expire_reservation(contract.reservation_id),
                                     lambda: self.settle_initial(contract, operation=operation).status)
        self.assertFalse(expired)
        self.assertEqual(paid, "paid")
        self.stock.refresh_from_db()
        self.assertEqual(self.stock.status, "reserved")
        self.assertTrue(contract.reservation.assignments.filter(released_at__isnull=True).exists())

    def test_extension_reservation_and_return_are_mutually_exclusive(self):
        contract, _ = services.create_contract(**self.request)
        self.settle_initial(contract)
        self.grant_employee(self.actor)
        issue_args = self.issue_args(contract)
        record_pre_issue(**issue_args, condition_ok=True, completeness_ok=True)
        rental, _ = start_rental(**issue_args)
        terms = services.get_extension_terms(customer_id=self.customer.pk, contract_id=contract.pk)

        def reserve():
            try:
                self.transition(contract, services.reserve_extension, operation_id=uuid4(),
                                expected_current_end_at=terms["old_end_at"], new_end_at=terms["new_end_at"],
                                amount=terms["amount"])
                return True
            except services.ContractError as error:
                self.assertEqual(error.code, "invalid_state")
                return False

        def finish():
            try:
                complete_return(actor_account_id=self.actor.pk, rental_id=rental.pk,
                                condition_ok=True, completeness_ok=True)
                return True
            except ReservationConflict:
                return False

        reserved, returned = self.race(reserve, finish)
        self.assertNotEqual(reserved, returned)
        contract.refresh_from_db()
        rental.refresh_from_db()
        self.assertEqual(contract.status, "completed" if returned else "active")
        self.assertEqual(rental.status, contract.status)
        self.assertEqual(contract.pending_kind, "extension" if reserved else None)
