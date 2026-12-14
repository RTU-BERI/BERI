"""Money state, safe recovery and payment-method ownership."""
from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.db import transaction
from django.test import TestCase, TransactionTestCase, override_settings

from apps.notifications.models import Notification
from apps.rentals.models import Rental
from apps.test_support import SANDBOX, PhysicalFlow, Shop, api, race

from .models import Debt, Payment, PaymentMethod
from .services import PaymentServiceError, manage_payment_method, resolve_due_payments, resolve_pending, settle_debt


@override_settings(**SANDBOX)
class ReturnBillingTests(PhysicalFlow, TransactionTestCase):
    def active_rental(self):
        self.healthy_inspection()
        return self.issue()[0]

    @override_settings(PAYMENT_TEST_SCENARIO="failed")
    def test_failed_return_creates_one_debt_and_settlement_reopens_booking(self):
        rental = self.active_rental()
        self.return_item(rental)
        self.return_item(rental)
        debt = Debt.objects.get(rental=rental)
        self.assertEqual(debt.status, "open")
        self.assertEqual(debt.amount, Rental.objects.get(pk=rental.pk).final_amount)
        self.assertEqual(Payment.objects.get(rental=rental).status, "failed")
        denied = self.client.post("/api/reservations/", {
            "product_id": self.product.pk, "pickup_point_id": self.point.pk, "request_id": str(uuid4()),
        }, format="json")
        self.assertEqual(denied.status_code, 409)
        self.assertEqual(denied.json()["error"]["code"], "open_debt")
        url = f"/api/debts/{debt.pk}/settle/"
        key = {"idempotency_key": str(uuid4())}
        self.assertEqual(api(self.other).post(url, key, format="json").status_code, 404)
        self.assertEqual(self.client.post(url, key | {"amount": "0.20"}, format="json").status_code, 400)
        reserved = {"idempotency_key": f"rental:{uuid4()}:initial"}
        self.assertEqual(self.client.post(url, reserved, format="json").status_code, 409)
        self.assertFalse(Payment.objects.filter(**reserved).exists())
        with override_settings(PAYMENT_TEST_SCENARIO="succeeded"):
            settled = self.client.post(url, key, format="json")
            replay = self.client.post(url, key, format="json")
        self.assertEqual(settled.status_code, 200)
        self.assertEqual(settled.json(), replay.json())
        debt.refresh_from_db()
        self.assertEqual(debt.status, "paid")
        self.assertIsNotNone(debt.settled_at)
        self.assertEqual(Payment.objects.filter(rental=rental).count(), 2)
        self.assertEqual(self.booking().status, "active")

    @override_settings(PAYMENT_TEST_SCENARIO="failed")
    def test_new_debt_prevents_issue_of_existing_booking(self):
        from apps.reservations.services import ReservationConflict
        rental = self.active_rental()
        self.stock("SECOND")
        self.reservation = self.booking()
        self.assignment = self.reservation.assignments.get()
        self.healthy_inspection()
        self.return_item(rental)
        with self.assertRaises(ReservationConflict):
            self.issue()
        self.assertEqual(Rental.objects.count(), 1)

    @override_settings(PAYMENT_TEST_SCENARIO="pending")
    def test_worker_finishes_existing_payment_only_after_delay(self):
        for outcome in ("succeeded", "failed"):
            with self.subTest(outcome=outcome), override_settings(PAYMENT_PENDING_RESULT=outcome):
                rental = self.active_rental()
                self.return_item(rental)
                payment = rental.payments.get()
                due = payment.created_at + timedelta(seconds=30)
                with patch("django.utils.timezone.now", return_value=due - timedelta(microseconds=1)):
                    resolve_due_payments()
                self.assertEqual(rental.payments.get().status, "pending")
                self.assertFalse(Debt.objects.filter(rental=rental).exists())
                with patch("django.utils.timezone.now", return_value=due):
                    resolve_due_payments()
                    resolve_due_payments()
                    call_command("process_initial_payments", stdout=StringIO())
                saved = rental.payments.get()
                self.assertEqual((saved.pk, saved.status, saved.resolved_at), (payment.pk, outcome, due))
                self.assertEqual(Debt.objects.filter(rental=rental, status="open").count(), int(outcome == "failed"))
                self.assertEqual(Notification.objects.filter(event_key=f"payment:{payment.pk}:result").count(), 1)
                if outcome == "succeeded":
                    self.reservation = self.booking()
                    self.assignment = self.reservation.assignments.get()

    def test_worker_atomically_resolves_pending_settlement(self):
        rental = self.active_rental()
        with override_settings(PAYMENT_TEST_SCENARIO="failed"):
            self.return_item(rental)
        debt = Debt.objects.get(rental=rental)
        with override_settings(PAYMENT_TEST_SCENARIO="pending"):
            attempt = settle_debt(customer_account_id=self.customer.pk, debt_id=debt.pk, idempotency_key=str(uuid4()))
        due = attempt.created_at + timedelta(seconds=30)
        with patch("django.utils.timezone.now", return_value=due):
            with patch("apps.payments.services.create_notification", side_effect=RuntimeError), self.assertLogs():
                resolve_due_payments()
            debt.refresh_from_db()
            attempt.refresh_from_db()
            self.assertEqual((debt.status, attempt.status, attempt.resolved_at), ("open", "pending", None))
            race(lambda _: resolve_due_payments(), None, None)
        debt.refresh_from_db()
        attempt.refresh_from_db()
        self.assertEqual((debt.status, attempt.status, debt.settled_at), ("paid", "succeeded", due))
        self.assertEqual(rental.payments.count(), 2)
        self.assertEqual(Notification.objects.filter(event_key=f"debt:{debt.pk}:created").count(), 1)
        self.assertEqual(Notification.objects.filter(event_key=f"payment:{attempt.pk}:result").count(), 1)

    def test_parallel_debt_settlement_reuses_one_payment(self):
        rental = self.active_rental()
        with override_settings(PAYMENT_TEST_SCENARIO="failed"):
            self.return_item(rental)
        debt = Debt.objects.get(rental=rental)
        key = str(uuid4())

        def settle(customer):
            return settle_debt(customer_account_id=customer.pk, debt_id=debt.pk,
                               idempotency_key=key).pk

        first, second = race(settle, self.customer, self.customer)
        self.assertEqual(first, second)
        self.assertEqual(Payment.objects.filter(rental=rental).count(), 2)
        debt.refresh_from_db()
        self.assertEqual(debt.status, "paid")

    @override_settings(PAYMENT_TEST_SCENARIO="pending")
    def test_pending_is_not_debt_and_recovery_does_not_redispatch(self):
        rental = self.active_rental()
        self.return_item(rental)
        with patch("apps.payments.services._result") as adapter:
            call_command("process_initial_payments", stdout=StringIO())
            self.return_item(rental)
        adapter.assert_not_called()
        self.assertEqual(Payment.objects.get(rental=rental).status, "pending")
        self.assertFalse(Debt.objects.exists())

        payment = Payment.objects.get(rental=rental)
        resolve_pending(payment.pk, "failed")
        self.assertEqual(Debt.objects.get(rental=rental).status, "open")
        with self.assertRaises(Payment.DoesNotExist):
            resolve_pending(payment.pk, "succeeded")
        self.assertEqual(Payment.objects.get(rental=rental).status, "failed")

    def test_local_failure_keeps_return_and_rolls_back_partial_payment(self):
        rental = self.active_rental()
        with patch("apps.payments.services.create_notification", side_effect=RuntimeError):
            self.return_item(rental)
        rental.refresh_from_db()
        self.assertEqual(rental.status, "completed")
        self.assertFalse(Payment.objects.exists())
        self.assertFalse(Debt.objects.exists())
        call_command("process_initial_payments", stdout=StringIO())
        self.assertEqual(Payment.objects.get(rental=rental).status, "succeeded")

    def test_recovery_after_a_return_without_callback_charges_once(self):
        rental = self.active_rental()
        with patch("apps.rentals.returns.initial_payment"):
            self.return_item(rental)
        self.assertFalse(Payment.objects.exists())
        for _ in range(2):
            call_command("process_initial_payments", stdout=StringIO())
        self.assertEqual(Payment.objects.get(rental=rental).status, "succeeded")

    def test_rollback_drops_payment_callback_and_return(self):
        rental = self.active_rental()
        with self.assertRaises(RuntimeError), transaction.atomic():
            self.return_item(rental)
            raise RuntimeError("Synthetic outer rollback")
        rental.refresh_from_db()
        self.assertEqual(rental.status, "active")
        self.assertFalse(Payment.objects.exists())

    def test_active_and_unpaid_rental_prevent_method_disabling(self):
        rental = self.active_rental()
        action = dict(customer_account_id=self.customer.pk, method_id=self.method.pk, action="deactivate")
        with self.assertRaises(PaymentServiceError):
            manage_payment_method(**action)
        with patch("apps.rentals.returns.initial_payment"):
            self.return_item(rental)
        with self.assertRaises(PaymentServiceError):
            manage_payment_method(**action)
        call_command("process_initial_payments", stdout=StringIO())
        self.assertEqual(manage_payment_method(**action).status, "inactive")
        self.assertEqual(Payment.objects.get(rental=rental).payment_method_id, self.method.pk)

    @override_settings(PAYMENT_TEST_SCENARIO="failed")
    def test_open_debt_prevents_method_disabling(self):
        rental = self.active_rental()
        self.return_item(rental)
        self.assertTrue(Debt.objects.filter(rental=rental, status="open").exists())
        path = f"/api/payment-methods/{self.method.pk}/deactivate/"
        self.assertEqual(self.client.post(path, {}, format="json").status_code, 409)
        self.method.refresh_from_db()
        self.assertEqual(self.method.status, "active")


@override_settings(**SANDBOX)
class PaymentMethodTests(Shop, TestCase):
    def test_create_switch_default_and_disable_without_exposing_tokens(self):
        url = "/api/payment-methods/"
        created = self.client.post(url, {}, format="json")
        self.assertEqual(created.status_code, 201)
        method = created.json()
        self.assertEqual(method["verification_status"], "confirmed")
        self.assertFalse(method["is_default"])
        self.assertNotIn("external_id", method)
        url = f"{url}{method['id']}/"
        self.assertEqual(self.client.post(url+"default/", {}, format="json").status_code, 200)
        self.method.refresh_from_db()
        self.assertFalse(self.method.is_default)
        self.assertEqual(self.client.post(url+"deactivate/", {}, format="json").status_code, 200)
        saved = PaymentMethod.objects.get(pk=method["id"])
        self.assertEqual((saved.status, saved.is_default), ("inactive", False))
        self.assertIsNotNone(saved.deactivated_at)
        self.assertEqual(self.client.post(url+"default/", {}, format="json").status_code, 409)

    def test_client_cannot_send_card_data_or_forge_ownership(self):
        for body in ({"external_id": "synthetic-forgery"}, {"verification_status": "confirmed"},
                     {"number": "synthetic-card-data", "cvv": "000"}):
            self.assertEqual(self.client.post("/api/payment-methods/", body, format="json").status_code, 400)
        self.assertEqual(PaymentMethod.objects.count(), 2)
        self.assertEqual(api(self.other).post(f"/api/payment-methods/{self.method.pk}/default/",
                                             {}, format="json").status_code, 404)
        self.assertNotIn(str(self.method.pk), str(api(self.other).get("/api/payment-methods/").json()))
        self.assertEqual(api(self.employee).get("/api/payment-methods/").status_code, 403)

    def test_creation_fails_closed_outside_local_sandbox(self):
        for settings in ({"DEBUG": False}, {"PAYMENT_ADAPTER": "disabled"},
                         {"BERI_LOCAL_BIND_CONFIRMED": False}):
            with self.subTest(settings=settings), override_settings(**settings):
                self.assertEqual(self.client.post("/api/payment-methods/", {}, format="json").status_code, 403)
        real_session = self.client.__class__(enforce_csrf_checks=True)
        real_session.force_login(self.customer)
        self.assertEqual(real_session.post("/api/payment-methods/", {}, format="json").status_code, 403)
        self.assertEqual(PaymentMethod.objects.count(), 2)


@override_settings(**SANDBOX)
class PaymentMethodRaceTest(Shop, TransactionTestCase):
    def set_default(self, method):
        return manage_payment_method(customer_account_id=self.customer.pk,
                                     method_id=method.pk, action="default")

    def test_two_parallel_default_requests_leave_exactly_one(self):
        another = manage_payment_method(customer_account_id=self.customer.pk, action="create")
        race(self.set_default, self.method, another)
        self.assertEqual(PaymentMethod.objects.filter(customer_account=self.customer,
                                                     is_default=True).count(), 1)
