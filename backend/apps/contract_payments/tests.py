import uuid
from datetime import timedelta
from django.db import IntegrityError, transaction
from django.test import TestCase
from apps.academic_test_support import AcademicFixtures


class ContractPaymentSchemaTests(AcademicFixtures, TestCase):
    def test_global_key_unique_across_contracts(self):
        payment=self.make_contract_payment(status="failed")
        other=self.make_contract(reservation=self.make_reservation(item=self.make_item()))
        with self.assertRaises(IntegrityError),transaction.atomic():self.make_contract_payment(contract=other,idempotency_key=payment.idempotency_key)

    def test_single_pending_and_successful_initial(self):
        self.make_contract_payment()
        with self.assertRaises(IntegrityError),transaction.atomic():self.make_contract_payment()
        self.make_contract_payment(status="succeeded")
        with self.assertRaises(IntegrityError),transaction.atomic():self.make_contract_payment(status="succeeded")
        self.make_contract_payment(status="failed");self.make_contract_payment(status="failed")

    def test_pending_excludes_initial_and_extension_race_at_sql_level(self):
        extension=self.make_extension();self.make_contract_payment()
        with self.assertRaises(IntegrityError),transaction.atomic():self.make_contract_payment(purpose="extension",extension=extension)

    def test_extension_pending_and_success_deadline_unique(self):
        self.make_extension()
        with self.assertRaises(IntegrityError),transaction.atomic():self.make_extension()
        self.make_extension(status="succeeded")
        with self.assertRaises(IntegrityError),transaction.atomic():self.make_extension(status="succeeded")
        self.make_extension(status="failed");self.make_extension(status="failed")

    def test_multiple_successful_periods_allowed_without_legacy_payment_constraint(self):
        self.make_contract_payment(status="succeeded")
        extension=self.make_extension(status="succeeded")
        self.make_contract_payment(purpose="extension",extension=extension,status="succeeded")
        next_extension=self.make_extension(status="succeeded",old_end_at=extension.proposed_end_at,proposed_end_at=extension.proposed_end_at+timedelta(days=30))
        self.make_contract_payment(purpose="extension",extension=next_extension,status="succeeded")

    def test_per_extension_success_unique(self):
        extension=self.make_extension(status="succeeded")
        self.make_contract_payment(purpose="extension",extension=extension,status="succeeded")
        with self.assertRaises(IntegrityError),transaction.atomic():self.make_contract_payment(purpose="extension",extension=extension,status="succeeded")

    def test_purpose_amount_currency_and_terminal_dates(self):
        for values in ({"purpose":"extension"},{"amount":"0"},{"currency":"USD"},{"status":"other"},{"status":"succeeded","resolved_at":None},{"resolved_at":self.now}):
            with self.subTest(values=values),self.assertRaises(IntegrityError),transaction.atomic():self.make_contract_payment(**values)

    def test_extension_duration_period_and_terminal_fields(self):
        for values in ({"duration_days":0},{"duration_days":366},{"amount":"0"},{"status":"other"},{"status":"succeeded","applied_at":None},{"proposed_end_at":self.contract.current_end_at}):
            with self.subTest(values=values),self.assertRaises(IntegrityError),transaction.atomic():self.make_extension(**values)
