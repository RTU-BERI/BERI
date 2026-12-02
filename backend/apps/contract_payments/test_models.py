"""Additional P2 SQL/storage boundaries beyond the foundation constraints."""

from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase, override_settings

from apps.academic_test_support import AcademicFixtures

from . import services
from .models import ContractPayment, RentalExtension
from .test_services import synthetic_result


@override_settings(DEBUG=True, PAYMENT_ADAPTER="test", PAYMENT_TEST_SCENARIO="pending")
class ContractPaymentBoundaryTests(AcademicFixtures, TestCase):
    def test_postgresql_requires_exact_duration_in_hours(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_extension(duration_days=30, proposed_end_at=self.contract.current_end_at + timedelta(days=30, seconds=1))

    def test_model_clean_requires_exact_duration_too(self):
        extension = RentalExtension(contract=self.contract, old_end_at=self.contract.current_end_at,
            proposed_end_at=self.contract.current_end_at + timedelta(days=29), duration_days=30,
            amount=self.contract.initial_amount, status="pending", created_at=self.now)
        with self.assertRaises(ValidationError):
            extension.clean()

    def test_historical_extension_fk_is_protected(self):
        extension = self.make_extension(status="failed")
        self.make_contract_payment(status="failed", purpose="extension", extension=extension)
        with self.assertRaises(ProtectedError):
            models.Model.delete(extension)

    def test_financial_amount_above_decimal_limit_is_rejected_by_postgresql(self):
        from django.db import DataError
        for factory in (self.make_contract_payment, self.make_extension):
            with self.subTest(factory=factory), self.assertRaises((IntegrityError, DataError)), transaction.atomic():
                factory(amount=Decimal("10000000000.00"))

    def test_service_rejects_cross_contract_extension_before_p1_transition(self):
        other = self.make_contract(status="active", reservation=self.make_reservation(item=self.make_item()))
        extension = self.make_extension(contract=other)
        payment = self.make_contract_payment(purpose="extension", extension=extension)
        with self.assertRaises(services.ContractPaymentError) as error:
            services.record_contract_payment_result(payment_id=payment.pk, result=synthetic_result(payment))
        self.assertEqual(error.exception.code, "conflict")
        payment.refresh_from_db()
        extension.refresh_from_db()
        self.assertEqual((payment.status, extension.status), ("pending", "pending"))
        self.assertFalse(self.contract.transitions.exists())

    def test_service_rejects_payment_extension_amount_mismatch(self):
        extension = self.make_extension(amount=Decimal("1.00"))
        payment = self.make_contract_payment(purpose="extension", extension=extension)
        with self.assertRaises(services.ContractPaymentError) as error:
            services.record_contract_payment_result(payment_id=payment.pk, result=synthetic_result(payment))
        self.assertEqual(error.exception.code, "conflict")
        self.assertEqual(ContractPayment.objects.get(pk=payment.pk).status, "pending")

    def test_service_rejects_foreign_payment_method(self):
        foreign = self.make_method(customer=self.other_customer, confirmed=True)
        payment = self.make_contract_payment(payment_method=foreign)
        with self.assertRaises(services.ContractPaymentError) as error:
            services.record_contract_payment_result(payment_id=payment.pk, result=synthetic_result(payment))
        self.assertEqual(error.exception.code, "conflict")
        self.assertEqual(ContractPayment.objects.get(pk=payment.pk).status, "pending")
