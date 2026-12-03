"""P2 financial orchestration against PostgreSQL and the real P1 transitions."""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid4, uuid5

from django.db import OperationalError, connection, models, transaction
from django.db.utils import NotSupportedError
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from apps.academic_support import MAX_AMOUNT
from apps.academic_test_support import AcademicFixtures
from apps.contracts import services as contracts
from apps.contracts.models import RentalContract
from apps.contracts.test_lifecycle import ContractFixtures
from apps.payments.adapters import PaymentResult, TestPaymentAdapter
from apps.payments.models import Debt, Payment, PaymentMethod
from apps.reservations.services import expire_reservation

from . import services
from .models import ContractPayment, RentalExtension


def synthetic_result(payment, status="succeeded"):
    identifier = uuid5(NAMESPACE_URL, f"beri-test-payment:{payment.pk}:{payment.idempotency_key}")
    return PaymentResult(status=status, external_id=f"test-{identifier}",
                         failure_code="test_declined" if status == "failed" else None)


class PaymentFixtures(AcademicFixtures):
    def setUp(self):
        super().setUp()
        with connection.cursor() as cursor:
            cursor.execute("UPDATE payment_method SET is_default=TRUE, verification_status='confirmed' WHERE id=%s",
                           [self.method.pk])
        self.method.refresh_from_db()

    def pay(self, *, contract=None, key=None):
        contract = self.contract if contract is None else contract
        return services.pay_contract(customer_id=contract.customer_id, contract_id=contract.pk,
                                     idempotency_key=key or uuid4())

    def active_contract(self, **overrides):
        reservation = self.make_reservation(item=self.make_item())
        return self.make_contract(status="active", reservation=reservation, **overrides)

    def extend(self, contract, *, key=None, expected=None):
        return services.extend_contract(customer_id=contract.customer_id, contract_id=contract.pk,
                                        expected_current_end_at=contract.current_end_at if expected is None else expected,
                                        idempotency_key=key or uuid4())

    def assert_code(self, code, action):
        with self.assertRaises((services.ContractPaymentError, contracts.ContractError)) as error:
            action()
        self.assertEqual(error.exception.code, code)


@override_settings(DEBUG=True, PAYMENT_ADAPTER="test", PAYMENT_TEST_SCENARIO="succeeded")
class InitialPaymentTests(PaymentFixtures, TransactionTestCase):
    def test_initial_success_commits_before_adapter_and_never_uses_legacy_tables(self):
        original_charge = TestPaymentAdapter.charge

        def charge(adapter, **arguments):
            self.assertFalse(connection.in_atomic_block)
            self.assertTrue(connection.get_autocommit())
            pending = ContractPayment.objects.get(pk=arguments["operation_id"])
            self.assertEqual((pending.status, pending.amount), ("pending", self.contract.initial_amount))
            self.assertEqual(RentalContract.objects.get(pk=self.contract.pk).status, "payment_pending")
            self.assertIsInstance(arguments["amount"], Decimal)
            return original_charge(adapter, **arguments)

        with patch.object(TestPaymentAdapter, "charge", autospec=True, side_effect=charge) as adapter:
            payment = self.pay()
        adapter.assert_called_once()
        self.contract.refresh_from_db()
        self.assertEqual((payment.status, self.contract.status), ("succeeded", "paid"))
        self.assertEqual(self.contract.total_paid_amount, self.contract.initial_amount)
        self.assertEqual(self.contract.initial_paid_operation_ref, payment.pk)
        self.assertEqual(self.contract.payment_method_id, self.method.pk)
        self.assertEqual((Payment.objects.count(), Debt.objects.count()), (0, 0))

    def test_successful_initial_replay_does_not_transition_or_charge_twice(self):
        key = uuid4()
        payment = self.pay(key=key)
        original_dates = (payment.created_at, payment.resolved_at)
        transition_count = self.contract.transitions.count()
        with patch.object(TestPaymentAdapter, "charge") as charge:
            replay = self.pay(key=key)
        charge.assert_not_called()
        self.assertEqual((replay.pk, replay.created_at, replay.resolved_at), (payment.pk, *original_dates))
        self.assertEqual(self.contract.transitions.count(), transition_count)
        self.assertEqual(ContractPayment.objects.count(), 1)

    @override_settings(PAYMENT_TEST_SCENARIO="failed")
    def test_failed_initial_releases_method_but_keeps_live_reservation(self):
        payment = self.pay()
        self.contract.refresh_from_db()
        self.assertEqual((payment.status, self.contract.status), ("failed", "awaiting_payment"))
        self.assertIsNone(self.contract.payment_method_id)
        self.assertEqual(self.contract.total_paid_amount, Decimal("0.00"))
        self.assertEqual(self.contract.reservation.status, "active")

    @override_settings(PAYMENT_TEST_SCENARIO="failed")
    def test_failed_replay_is_historical_and_new_key_creates_distinct_attempt(self):
        key = uuid4()
        payment = self.pay(key=key)
        with patch.object(TestPaymentAdapter, "charge") as charge:
            replay = self.pay(key=key)
        charge.assert_not_called()
        self.assertEqual((replay.pk, replay.status), (payment.pk, "failed"))
        with self.settings(PAYMENT_TEST_SCENARIO="succeeded"):
            second = self.pay()
        self.assertNotEqual(second.pk, payment.pk)
        self.assertEqual(list(ContractPayment.objects.order_by("created_at").values_list("status", flat=True)),
                         ["failed", "succeeded"])

    @override_settings(PAYMENT_TEST_SCENARIO="pending")
    def test_pending_initial_holds_item_after_ttl_and_blocks_new_key(self):
        key = uuid4()
        payment = self.pay(key=key)
        self.contract.refresh_from_db()
        self.assertEqual((payment.status, self.contract.status), ("pending", "payment_pending"))
        later = self.contract.reservation.expires_at + timedelta(seconds=1)
        with patch("django.utils.timezone.now", return_value=later):
            self.assertFalse(expire_reservation(self.contract.reservation_id))
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, "reserved")
        with patch.object(TestPaymentAdapter, "charge") as charge:
            self.assertEqual(self.pay(key=key).pk, payment.pk)
            self.assert_code("payment_pending", self.pay)
        charge.assert_not_called()
        self.assertEqual(ContractPayment.objects.count(), 1)

    @override_settings(PAYMENT_TEST_SCENARIO="pending")
    def test_late_initial_failure_cancels_expired_reservation(self):
        payment = self.pay()
        later = self.contract.reservation.expires_at + timedelta(seconds=1)
        with patch("django.utils.timezone.now", return_value=later):
            result = services.record_contract_payment_result(payment_id=payment.pk, result=synthetic_result(payment, "failed"))
        self.contract.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual((result.status, self.contract.status, self.item.status), ("failed", "cancelled", "available"))
        self.assertEqual(self.contract.reservation.status, "expired")

    @override_settings(PAYMENT_TEST_SCENARIO="pending")
    def test_late_initial_success_keeps_item_reserved_even_after_ttl(self):
        payment = self.pay()
        later = self.contract.reservation.expires_at + timedelta(seconds=1)
        with patch("django.utils.timezone.now", return_value=later):
            services.record_contract_payment_result(payment_id=payment.pk, result=synthetic_result(payment))
        self.contract.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual((self.contract.status, self.item.status), ("paid", "reserved"))
        self.assertTrue(self.contract.reservation.assignments.filter(released_at__isnull=True).exists())

    def test_expired_unpaid_reservation_cannot_start_charge(self):
        with patch("django.utils.timezone.now", return_value=self.contract.reservation.expires_at + timedelta(seconds=1)), \
                patch.object(TestPaymentAdapter, "charge") as charge:
            self.assert_code("invalid_state", self.pay)
        charge.assert_not_called()
        self.assertFalse(ContractPayment.objects.exists())

    def test_no_default_or_unconfirmed_method_rejects_without_charge(self):
        for verification in ("confirmed", "pending"):
            with self.subTest(verification=verification), connection.cursor() as cursor:
                cursor.execute("UPDATE payment_method SET is_default=FALSE, verification_status=%s WHERE id=%s",
                               [verification, self.method.pk])
            with patch.object(TestPaymentAdapter, "charge") as charge:
                self.assert_code("invalid_state", self.pay)
            charge.assert_not_called()
        self.assertFalse(ContractPayment.objects.exists())

    def test_other_customers_default_is_not_selected(self):
        with connection.cursor() as cursor:
            cursor.execute("UPDATE payment_method SET is_default=FALSE WHERE id=%s", [self.method.pk])
        other = self.make_method(customer=self.other_customer, confirmed=True)
        with connection.cursor() as cursor:
            cursor.execute("UPDATE payment_method SET is_default=TRUE WHERE id=%s", [other.pk])
        self.assert_code("invalid_state", self.pay)
        self.assertFalse(ContractPayment.objects.exists())

    def test_open_legacy_debt_prevents_initial(self):
        rental = self.make_rental(reservation=self.make_reservation(item=self.make_item()), status="completed",
                                  final_amount=Decimal("20.00"))
        self.raw_insert(Debt, id=uuid4(), rental=rental, amount=Decimal("20.00"), status="open",
                        created_at=timezone.now(), settled_at=None)
        with patch.object(TestPaymentAdapter, "charge") as charge:
            self.assert_code("invalid_state", self.pay)
        charge.assert_not_called()
        self.assertFalse(ContractPayment.objects.exists())

    def test_new_initial_key_after_success_is_rejected(self):
        self.pay()
        with patch.object(TestPaymentAdapter, "charge") as charge:
            self.assert_code("invalid_state", self.pay)
        charge.assert_not_called()
        self.assertEqual(ContractPayment.objects.count(), 1)

    def test_foreign_owner_is_not_found_for_all_owner_services(self):
        arguments = dict(customer_id=self.other_customer.pk, contract_id=self.contract.pk)
        for action in (lambda: services.pay_contract(**arguments, idempotency_key=uuid4()),
                       lambda: services.quote_extension(**arguments),
                       lambda: services.extend_contract(**arguments, expected_current_end_at=self.contract.current_end_at,
                                                        idempotency_key=uuid4()),
                       lambda: services.list_contract_payments(**arguments),
                       lambda: services.list_contract_extensions(**arguments)):
            with self.subTest(action=action):
                self.assert_code("not_found", action)

    def test_inactive_customer_rejected_but_pending_can_resolve(self):
        with self.settings(PAYMENT_TEST_SCENARIO="pending"):
            payment = self.pay()
        self.customer.is_active = False
        self.customer.save(update_fields=("is_active",))
        self.assert_code("permission_denied", lambda: self.pay(key=payment.idempotency_key))
        result = services.record_contract_payment_result(payment_id=payment.pk, result=synthetic_result(payment))
        self.assertEqual(result.status, "succeeded")

    def test_outer_transaction_and_disabled_autocommit_are_rejected(self):
        with transaction.atomic(), patch.object(TestPaymentAdapter, "charge") as charge:
            self.assert_code("invalid_state", self.pay)
        charge.assert_not_called()
        connection.set_autocommit(False)
        try:
            self.assert_code("invalid_state", self.pay)
        finally:
            connection.rollback()
            connection.set_autocommit(True)
        self.assertFalse(ContractPayment.objects.exists())

    @override_settings(PAYMENT_ADAPTER="disabled")
    def test_disabled_configuration_does_not_reserve_an_undispatchable_payment(self):
        self.assert_code("upstream_unavailable", self.pay)
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.status, "awaiting_payment")
        self.assertFalse(ContractPayment.objects.exists())


@override_settings(DEBUG=True, PAYMENT_ADAPTER="test", PAYMENT_TEST_SCENARIO="succeeded")
class ExtensionPaymentTests(PaymentFixtures, TransactionTestCase):
    def test_quote_has_no_financial_writes_and_uses_p1(self):
        contract = self.active_contract()
        with patch.object(contracts, "get_extension_terms", wraps=contracts.get_extension_terms) as terms:
            quote = services.quote_extension(customer_id=self.customer.pk, contract_id=contract.pk)
        terms.assert_called_once_with(customer_id=self.customer.pk, contract_id=contract.pk)
        self.assertEqual(quote["expected_current_end_at"], contract.current_end_at)
        self.assertEqual(quote["new_end_at"], contract.current_end_at + timedelta(days=30))
        self.assertEqual((quote["duration_days"], quote["amount"], quote["currency"]), (30, contract.initial_amount, "RUB"))
        self.assertFalse(ContractPayment.objects.exists())
        self.assertFalse(RentalExtension.objects.exists())

    def test_multiple_extensions_and_historical_replay_use_pinned_method_and_amount(self):
        contract = self.active_contract()
        old_end = contract.current_end_at
        pinned_method = contract.payment_method_id
        self.tariff.hourly_rate = Decimal("100.00")
        models.Model.save(self.tariff, update_fields=("hourly_rate",))
        key = uuid4()
        first = self.extend(contract, key=key)
        contract.refresh_from_db()
        second = self.extend(contract)
        contract.refresh_from_db()
        self.assertEqual(contract.current_end_at, old_end + timedelta(days=60))
        self.assertEqual(contract.total_paid_amount, 3 * contract.initial_amount)
        self.assertEqual((first.payment_method_id, second.payment_method_id), (pinned_method, pinned_method))
        self.assertEqual((first.amount, second.amount), (Decimal("8640.00"), Decimal("8640.00")))
        transitions = contract.transitions.count()
        with patch.object(TestPaymentAdapter, "charge") as charge:
            replay = self.extend(contract, key=key, expected=old_end)
        charge.assert_not_called()
        self.assertEqual((replay.pk, replay.resolved_at), (first.pk, first.resolved_at))
        self.assertEqual(contract.transitions.count(), transitions)
        self.assertEqual((ContractPayment.objects.count(), RentalExtension.objects.count()), (2, 2))

    def test_stale_quote_does_not_create_payment_or_charge(self):
        contract = self.active_contract()
        old_end = contract.current_end_at
        self.extend(contract)
        contract.refresh_from_db()
        with patch.object(TestPaymentAdapter, "charge") as charge:
            self.assert_code("stale_quote", lambda: self.extend(contract, expected=old_end))
        charge.assert_not_called()
        self.assertEqual((ContractPayment.objects.count(), RentalExtension.objects.count()), (1, 1))

    @override_settings(PAYMENT_TEST_SCENARIO="failed")
    def test_failed_extension_keeps_deadline_and_new_attempt_preserves_failed_history(self):
        contract = self.active_contract()
        initial_end, initial_total = contract.current_end_at, contract.total_paid_amount
        payment = self.extend(contract)
        contract.refresh_from_db()
        self.assertEqual((payment.status, payment.extension.status), ("failed", "failed"))
        self.assertIsNone(payment.extension.applied_at)
        self.assertIsNone(contract.pending_operation_ref)
        self.assertEqual((contract.current_end_at, contract.total_paid_amount), (initial_end, initial_total))
        with self.settings(PAYMENT_TEST_SCENARIO="succeeded"):
            next_payment = self.extend(contract)
        self.assertNotEqual(next_payment.extension_id, payment.extension_id)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "failed")

    @override_settings(PAYMENT_TEST_SCENARIO="pending")
    def test_pending_extension_retains_active_and_late_success_applies_saved_period_once(self):
        contract = self.active_contract()
        old_end, total = contract.current_end_at, contract.total_paid_amount
        payment = self.extend(contract)
        contract.refresh_from_db()
        self.assertEqual((contract.status, contract.current_end_at, contract.total_paid_amount), ("active", old_end, total))
        self.assertEqual((payment.status, payment.extension.status), ("pending", "pending"))
        with patch.object(TestPaymentAdapter, "charge") as charge:
            self.assert_code("payment_pending", lambda: self.extend(contract))
            self.assertEqual(self.extend(contract, key=payment.idempotency_key, expected=old_end).pk, payment.pk)
            with patch("django.utils.timezone.now", return_value=old_end + timedelta(days=2)):
                for _ in range(2):
                    services.record_contract_payment_result(payment_id=payment.pk, result=synthetic_result(payment))
        charge.assert_not_called()
        contract.refresh_from_db()
        payment.refresh_from_db()
        payment.extension.refresh_from_db()
        self.assertEqual(contract.current_end_at, old_end + timedelta(days=30))
        self.assertEqual(contract.total_paid_amount, total + contract.initial_amount)
        self.assertEqual((payment.status, payment.extension.status), ("succeeded", "succeeded"))
        self.assertEqual(payment.extension.applied_at, payment.resolved_at)
        self.assertIsNone(contract.pending_operation_ref)

    @override_settings(PAYMENT_TEST_SCENARIO="pending")
    def test_late_failed_extension_releases_without_changing_deadline(self):
        contract = self.active_contract()
        old_end, total = contract.current_end_at, contract.total_paid_amount
        payment = self.extend(contract)
        with patch("django.utils.timezone.now", return_value=old_end + timedelta(days=1)):
            services.record_contract_payment_result(payment_id=payment.pk, result=synthetic_result(payment, "failed"))
        contract.refresh_from_db()
        self.assertEqual((contract.current_end_at, contract.total_paid_amount), (old_end, total))
        self.assertIsNone(contract.pending_operation_ref)

    def test_unavailable_states_and_attention_cannot_extend(self):
        for status in ("awaiting_payment", "payment_pending", "paid", "completed", "cancelled"):
            contract = self.make_contract(status=status, reservation=self.make_reservation(item=self.make_item()))
            with self.subTest(status=status), patch.object(TestPaymentAdapter, "charge") as charge:
                self.assert_code("payment_pending" if status == "payment_pending" else "invalid_state",
                                 lambda: self.extend(contract))
            charge.assert_not_called()
        contract = self.active_contract(requires_attention=True, attention_reason="synthetic-test")
        self.assert_code("invalid_state", lambda: self.extend(contract))
        self.assertFalse(ContractPayment.objects.exists())

    def test_expired_active_and_total_overflow_are_rejected(self):
        contract = self.active_contract()
        with patch("django.utils.timezone.now", return_value=contract.current_end_at):
            self.assert_code("invalid_state", lambda: self.extend(contract))
        high_total = self.active_contract(total_paid_amount=MAX_AMOUNT)
        self.assert_code("invalid_state", lambda: self.extend(high_total))
        self.assertFalse(RentalExtension.objects.exists())

    def test_duration_boundaries_and_aware_equal_instant(self):
        from datetime import timezone as datetime_timezone
        for days in (1, 365):
            now = timezone.now()
            contract = self.active_contract(original_duration_days=days, planned_start_at=now,
                planned_end_at=now + timedelta(days=days), current_end_at=now + timedelta(days=days))
            expected = contract.current_end_at.astimezone(datetime_timezone(timedelta(hours=3)))
            payment = self.extend(contract, expected=expected)
            self.assertEqual(payment.extension.duration_days, days)
            self.assertEqual(payment.extension.proposed_end_at - payment.extension.old_end_at, timedelta(days=days))

    def test_naive_expected_time_and_outer_transaction_rejected(self):
        contract = self.active_contract()
        self.assert_code("invalid_input", lambda: self.extend(contract, expected=contract.current_end_at.replace(tzinfo=None)))
        with transaction.atomic():
            self.assert_code("invalid_state", lambda: self.extend(contract))
        self.assertFalse(ContractPayment.objects.exists())

    def test_idempotency_key_conflicts_across_contract_purpose_and_expected_time(self):
        initial = self.pay()
        contract = self.active_contract()
        self.assert_code("idempotency_conflict", lambda: self.extend(contract, key=initial.idempotency_key))
        payment = self.extend(contract)
        self.assert_code("idempotency_conflict", lambda: self.extend(contract, key=payment.idempotency_key,
                                                                   expected=payment.extension.old_end_at + timedelta(seconds=1)))
        other = self.active_contract()
        self.assert_code("idempotency_conflict", lambda: self.extend(other, key=payment.idempotency_key))
        self.assertEqual(ContractPayment.objects.count(), 2)


@override_settings(DEBUG=True, PAYMENT_ADAPTER="test", PAYMENT_TEST_SCENARIO="succeeded")
class PaymentRecoveryTests(PaymentFixtures, TransactionTestCase):
    def test_contradictory_synthetic_success_does_not_finalize_or_recharge(self):
        def malformed(adapter, **arguments):
            payment = ContractPayment.objects.get(pk=arguments["operation_id"])
            return PaymentResult("succeeded", synthetic_result(payment).external_id,
                                 failure_message="Synthetic payment failure.")

        key = uuid4()
        with patch.object(TestPaymentAdapter, "charge", autospec=True, side_effect=malformed) as charge:
            payment = self.pay(key=key)
            replay = self.pay(key=key)
        charge.assert_called_once()
        self.contract.refresh_from_db()
        self.assertEqual((payment.pk, payment.status), (replay.pk, "pending"))
        self.assertEqual((self.contract.status, self.contract.total_paid_amount),
                         ("payment_pending", Decimal("0.00")))

    def test_timeout_unknown_and_malformed_charge_results_stay_pending_without_recharge(self):
        results = (TimeoutError("synthetic timeout"), object(), PaymentResult("unknown", "unsafe-provider-value"),
                   PaymentResult([], "malformed"), PaymentResult({}, "malformed"))
        for result in results:
            contract = self.make_contract(reservation=self.make_reservation(item=self.make_item()))
            key = uuid4()
            options = {"side_effect": result} if isinstance(result, Exception) else {"return_value": result}
            with self.subTest(result=type(result).__name__), patch.object(TestPaymentAdapter, "charge", **options) as charge:
                payment = self.pay(contract=contract, key=key)
            charge.assert_called_once()
            contract.refresh_from_db()
            self.assertEqual((payment.status, contract.status), ("pending", "payment_pending"))
            with patch.object(TestPaymentAdapter, "charge") as replay_charge:
                self.assertEqual(self.pay(contract=contract, key=key).pk, payment.pk)
                self.assert_code("payment_pending", lambda: self.pay(contract=contract))
            replay_charge.assert_not_called()

    def test_initial_transition_failure_rolls_back_first_pending_commit(self):
        original = contracts.mark_payment_pending

        def fail_after_transition(**arguments):
            original(**arguments)
            raise OperationalError("synthetic database failure before initial commit")

        with patch.object(contracts, "mark_payment_pending", side_effect=fail_after_transition), \
                patch.object(TestPaymentAdapter, "charge") as charge, self.assertRaises(OperationalError):
            self.pay()
        charge.assert_not_called()
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.status, "awaiting_payment")
        self.assertFalse(ContractPayment.objects.exists())

    def test_db_failure_after_charge_leaves_original_pending_and_can_be_recovered(self):
        key = uuid4()
        original = contracts.confirm_initial_payment

        def fail_after_transition(**arguments):
            original(**arguments)
            raise OperationalError("synthetic database failure after adapter success")

        with patch.object(contracts, "confirm_initial_payment", side_effect=fail_after_transition), \
                self.assertRaises(OperationalError):
            self.pay(key=key)
        pending = ContractPayment.objects.get(idempotency_key=key)
        self.contract.refresh_from_db()
        self.assertEqual((pending.status, self.contract.status), ("pending", "payment_pending"))
        self.assertEqual(self.contract.total_paid_amount, Decimal("0.00"))
        with patch.object(TestPaymentAdapter, "charge") as charge:
            self.assertEqual(self.pay(key=key).pk, pending.pk)
            self.assert_code("payment_pending", self.pay)
            recovered = services.record_contract_payment_result(payment_id=pending.pk, result=synthetic_result(pending))
        charge.assert_not_called()
        self.assertEqual(recovered.status, "succeeded")
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.status, "paid")

    def test_extension_terminal_save_failure_rolls_back_payment_extension_and_p1(self):
        contract = self.active_contract()
        old_end, total = contract.current_end_at, contract.total_paid_amount
        original_save = models.Model.save

        def save(instance, *args, **kwargs):
            if isinstance(instance, RentalExtension) and instance.status == "succeeded":
                raise OperationalError("synthetic extension write failure")
            return original_save(instance, *args, **kwargs)

        with patch.object(models.Model, "save", autospec=True, side_effect=save), self.assertRaises(OperationalError):
            self.extend(contract)
        pending = ContractPayment.objects.get(contract=contract)
        contract.refresh_from_db()
        self.assertEqual((pending.status, pending.extension.status), ("pending", "pending"))
        self.assertEqual((contract.current_end_at, contract.total_paid_amount), (old_end, total))
        self.assertEqual(contract.pending_operation_ref, pending.pk)
        services.record_contract_payment_result(payment_id=pending.pk, result=synthetic_result(pending))
        contract.refresh_from_db()
        self.assertEqual(contract.current_end_at, old_end + timedelta(days=30))
        self.assertEqual(contract.total_paid_amount, total + contract.initial_amount)

    def test_payment_terminal_save_failure_rolls_back_p1_confirmation(self):
        original_save = models.Model.save

        def save(instance, *args, **kwargs):
            if isinstance(instance, ContractPayment) and instance.status == "succeeded":
                raise OperationalError("synthetic payment write failure")
            return original_save(instance, *args, **kwargs)

        with patch.object(models.Model, "save", autospec=True, side_effect=save), self.assertRaises(OperationalError):
            self.pay()
        self.contract.refresh_from_db()
        self.assertEqual((ContractPayment.objects.get().status, self.contract.status), ("pending", "payment_pending"))
        self.assertEqual(self.contract.total_paid_amount, Decimal("0.00"))

    def test_terminal_result_replay_is_immutable_and_conflicts_are_rejected(self):
        payment = self.pay()
        snapshot = ContractPayment.objects.values().get(pk=payment.pk)
        transitions = self.contract.transitions.count()
        result = synthetic_result(payment)
        for _ in range(2):
            self.assertEqual(services.record_contract_payment_result(payment_id=payment.pk, result=result).pk, payment.pk)
        self.assertEqual(ContractPayment.objects.values().get(pk=payment.pk), snapshot)
        self.assertEqual(self.contract.transitions.count(), transitions)
        self.assert_code("conflict", lambda: services.record_contract_payment_result(
            payment_id=payment.pk, result=synthetic_result(payment, "failed")))
        self.assertEqual(ContractPayment.objects.values().get(pk=payment.pk), snapshot)

    @override_settings(PAYMENT_TEST_SCENARIO="pending")
    def test_untrusted_or_inconsistent_result_cannot_finalize(self):
        payment = self.pay()
        for result in (object(), PaymentResult("succeeded", "test-other-operation"),
                       PaymentResult("succeeded", synthetic_result(payment).external_id, failure_code="test_declined"),
                       PaymentResult("failed", synthetic_result(payment).external_id, failure_code="raw-secret"),
                       PaymentResult([], synthetic_result(payment).external_id),
                       PaymentResult("succeeded", synthetic_result(payment).external_id, failure_message="Synthetic payment failure."),
                       PaymentResult("pending", synthetic_result(payment).external_id, failure_message="Synthetic payment failure."),
                       PaymentResult("failed", synthetic_result(payment).external_id, failure_code="test_declined", failure_message=object())):
            with self.subTest(result=result):
                self.assert_code("invalid_input", lambda: services.record_contract_payment_result(payment_id=payment.pk, result=result))
        payment.refresh_from_db()
        self.assertEqual(payment.status, "pending")

    def test_history_is_closed_to_public_orm_writers_and_uses_protect(self):
        from django.db.models.deletion import ProtectedError
        payment = self.pay()
        with self.assertRaises(NotSupportedError):
            payment.save()
        with self.assertRaises(NotSupportedError):
            ContractPayment.objects.filter(pk=payment.pk).update(amount=Decimal("1.00"))
        with self.assertRaises(NotSupportedError):
            payment.delete()
        with self.assertRaises(ProtectedError):
            models.Model.delete(payment.payment_method)


@override_settings(DEBUG=True, PAYMENT_ADAPTER="test", PAYMENT_TEST_SCENARIO="succeeded",
                   AC_LESSOR_NAME="Учебный арендодатель", AC_LESSOR_ADDRESS="Учебный адрес", AC_LESSOR_INN="0000000000")
class RealP1IntegrationTests(ContractFixtures, TransactionTestCase):
    """Real creation, issue and return; no fake successful P1 transitions."""

    def test_create_pay_issue_extend_replay_return_legacy_payment_blocked(self):
        from apps.payments.services import PaymentServiceError, create_payment_attempt
        from apps.rentals.issuance import start_rental
        from apps.rentals.returns import complete_return
        from apps.rentals.services import record_pre_issue

        contract, _ = contracts.create_contract(**self.request)
        method = self.make_method(confirmed=True)
        with connection.cursor() as cursor:
            cursor.execute("UPDATE payment_method SET is_default=TRUE WHERE id=%s", [method.pk])
        initial = services.pay_contract(customer_id=self.customer.pk, contract_id=contract.pk, idempotency_key=uuid4())
        self.assertEqual(initial.status, "succeeded")
        self.grant_employee(self.actor)
        issue = self.issue_args(contract)
        record_pre_issue(**issue, condition_ok=True, completeness_ok=True)
        rental, created = start_rental(**issue)
        self.assertTrue(created)
        contract.refresh_from_db()
        self.assertEqual(contract.status, "active")
        quote = services.quote_extension(customer_id=self.customer.pk, contract_id=contract.pk)
        key = uuid4()
        arguments = dict(customer_id=self.customer.pk, contract_id=contract.pk,
                         expected_current_end_at=quote["expected_current_end_at"], idempotency_key=key)
        payment = services.extend_contract(**arguments)
        with patch.object(TestPaymentAdapter, "charge") as charge:
            self.assertEqual(services.extend_contract(**arguments).pk, payment.pk)
        charge.assert_not_called()
        returned, _, _ = complete_return(actor_account_id=self.actor.pk, rental_id=rental.pk,
                                         condition_ok=True, completeness_ok=True)
        contract.refresh_from_db()
        self.assertEqual((contract.status, returned.status), ("completed", "completed"))
        self.assertEqual((returned.final_amount, contract.total_paid_amount), (Decimal("1152.00"), Decimal("1152.00")))
        with patch.object(TestPaymentAdapter, "charge") as charge:
            self.assertEqual(services.extend_contract(**arguments).pk, payment.pk)
            with self.assertRaises(PaymentServiceError):
                create_payment_attempt(rental_id=rental.pk, idempotency_key=str(uuid4()))
        charge.assert_not_called()
        self.assertEqual((Payment.objects.count(), Debt.objects.count()), (0, 0))

    def test_pending_extension_blocks_real_return_then_trusted_resolution_allows_it(self):
        from apps.reservations.services import ReservationConflict
        from apps.rentals.issuance import start_rental
        from apps.rentals.returns import complete_return
        from apps.rentals.services import record_pre_issue

        contract, _ = contracts.create_contract(**self.request)
        method = self.make_method(confirmed=True)
        with connection.cursor() as cursor:
            cursor.execute("UPDATE payment_method SET is_default=TRUE WHERE id=%s", [method.pk])
        services.pay_contract(customer_id=self.customer.pk, contract_id=contract.pk, idempotency_key=uuid4())
        self.grant_employee(self.actor)
        issue = self.issue_args(contract)
        record_pre_issue(**issue, condition_ok=True, completeness_ok=True)
        rental, _ = start_rental(**issue)
        contract.refresh_from_db()
        with self.settings(PAYMENT_TEST_SCENARIO="pending"):
            payment = services.extend_contract(customer_id=self.customer.pk, contract_id=contract.pk,
                expected_current_end_at=contract.current_end_at, idempotency_key=uuid4())
        arguments = dict(actor_account_id=self.actor.pk, rental_id=rental.pk, condition_ok=True, completeness_ok=True)
        with self.assertRaises(ReservationConflict):
            complete_return(**arguments)
        with patch.object(TestPaymentAdapter, "charge") as charge:
            services.record_contract_payment_result(payment_id=payment.pk, result=synthetic_result(payment))
            returned, _, _ = complete_return(**arguments)
        charge.assert_not_called()
        self.assertEqual(returned.final_amount, Decimal("1152.00"))
