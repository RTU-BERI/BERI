"""The synthetic resolver is a trusted demo CLI, never another charge path."""

from io import StringIO
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid4, uuid5

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TransactionTestCase, override_settings

from apps.academic_test_support import AcademicFixtures

from . import services
from .models import ContractPayment


@override_settings(DEBUG=True, PAYMENT_ADAPTER="test", PAYMENT_TEST_SCENARIO="pending")
class ResolveContractPaymentCommandTests(AcademicFixtures, TransactionTestCase):
    def setUp(self):
        super().setUp()
        with connection.cursor() as cursor:
            cursor.execute("UPDATE payment_method SET verification_status='confirmed', is_default=TRUE WHERE id=%s",
                           [self.method.pk])

    def pending(self):
        return services.pay_contract(customer_id=self.customer.pk, contract_id=self.contract.pk,
                                     idempotency_key=uuid4())

    def evidence(self, payment):
        return "test-" + str(uuid5(NAMESPACE_URL, f"beri-test-payment:{payment.pk}:{payment.idempotency_key}"))

    def resolve(self, payment, result="succeeded", *, evidence=None, confirmation=True):
        args = ["--payment-id", str(payment.pk), "--result", result,
                "--synthetic-evidence", evidence or self.evidence(payment)]
        if confirmation:
            args.append("--confirm-synthetic-result")
        output = StringIO()
        call_command("resolve_contract_payment", *args, stdout=output)
        return output.getvalue()

    def test_resolves_existing_initial_and_replay_without_charge(self):
        payment = self.pending()
        with patch("apps.contract_payments.services.get_payment_adapter") as adapter:
            first = self.resolve(payment)
            second = self.resolve(payment)
            adapter.return_value.charge.assert_not_called()
        payment.refresh_from_db()
        self.contract.refresh_from_db()
        self.assertEqual(payment.status, "succeeded")
        self.assertEqual(payment.external_id, self.evidence(payment))
        self.assertEqual(self.contract.status, "paid")
        self.assertEqual(self.contract.total_paid_amount, payment.amount)
        self.assertEqual(ContractPayment.objects.count(), 1)
        self.assertIn(str(payment.pk), first + second)

    def test_failed_resolution_saves_safe_reason_and_releases_initial_hold(self):
        payment = self.pending()
        self.resolve(payment, "failed")
        payment.refresh_from_db()
        self.contract.refresh_from_db()
        self.assertEqual(payment.status, "failed")
        self.assertEqual(payment.failure_code, "test_declined")
        self.assertEqual(self.contract.status, "awaiting_payment")
        self.assertIsNone(self.contract.pending_operation_ref)

    def test_extension_resolution_applies_saved_period_once(self):
        self.contract = self.make_contract(status="active", reservation=self.make_reservation(item=self.make_item()))
        old_end = self.contract.current_end_at
        payment = services.extend_contract(customer_id=self.customer.pk, contract_id=self.contract.pk,
            expected_current_end_at=old_end, idempotency_key=uuid4())
        self.resolve(payment)
        self.resolve(payment)
        payment.refresh_from_db()
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.current_end_at, payment.extension.proposed_end_at)
        self.assertEqual(self.contract.total_paid_amount, self.contract.initial_amount * 2)

    def test_command_is_disabled_without_debug_or_test_adapter(self):
        payment = self.pending()
        for settings in ({"DEBUG": False}, {"PAYMENT_ADAPTER": "disabled"}):
            with self.subTest(settings=settings), override_settings(**settings), self.assertRaises(CommandError):
                self.resolve(payment)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "pending")

    def test_requires_explicit_synthetic_confirmation_and_matching_evidence(self):
        payment = self.pending()
        with self.assertRaises(CommandError):
            self.resolve(payment, confirmation=False)
        for evidence in ("test-forged", "test-" + str(uuid4())):
            with self.subTest(evidence=evidence), self.assertRaises(CommandError):
                self.resolve(payment, evidence=evidence)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "pending")

    def test_terminal_conflict_is_error_and_history_is_unchanged(self):
        payment = self.pending()
        self.resolve(payment)
        before = ContractPayment.objects.values().get(pk=payment.pk)
        with self.assertRaises(CommandError):
            self.resolve(payment, "failed")
        self.assertEqual(ContractPayment.objects.values().get(pk=payment.pk), before)

    def test_invalid_uuid_and_result_are_rejected(self):
        for key, result in (("not-a-uuid", "succeeded"), (str(uuid4()), "pending")):
            with self.subTest(key=key, result=result), self.assertRaises(CommandError):
                call_command("resolve_contract_payment", "--payment-id", key, "--result", result,
                             "--synthetic-evidence", "test-invalid", "--confirm-synthetic-result")
        self.assertFalse(ContractPayment.objects.exists())

    def test_missing_operation_does_not_create_payment_or_charge(self):
        with patch("apps.contract_payments.services.get_payment_adapter") as adapter, self.assertRaises(CommandError):
            call_command("resolve_contract_payment", "--payment-id", str(uuid4()), "--result", "succeeded",
                         "--synthetic-evidence", "test-missing", "--confirm-synthetic-result")
        adapter.return_value.charge.assert_not_called()
        self.assertFalse(ContractPayment.objects.exists())
