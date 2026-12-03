"""Explicit integration gate: requires implemented P2, never silently skips.

Run: manage.py test apps.documents.integration_checks.p2_flow
Not auto-discovered on foundation-only branches (filename intentionally not test*).
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, models
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from apps.contracts import services as contracts
from apps.contracts.test_lifecycle import ContractFixtures, DEMO_LESSOR
from apps.contract_payments import services as payments
from apps.payments.adapters import TestPaymentAdapter
from apps.rentals.issuance import start_rental
from apps.rentals.services import record_pre_issue
from apps.documents.models import RentalDocument


@override_settings(**DEMO_LESSOR, DEBUG=True, PAYMENT_ADAPTER="test", PAYMENT_TEST_SCENARIO="succeeded")
class ActualP2FlowTests(ContractFixtures, TransactionTestCase):
    def setUp(self):
        self.start = datetime(2026, 12, 2, 10, tzinfo=timezone.utc)
        clock = patch("django.utils.timezone.now", return_value=self.start)
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        super().setUp()
        self.files = TemporaryDirectory(prefix="ac-p3-p2-")
        self.addCleanup(self.files.cleanup)
        settings = override_settings(AC_PRIVATE_DOCUMENT_ROOT=Path(self.files.name))
        settings.enable()
        self.addCleanup(settings.disable)
        self.tariff.hourly_rate = Decimal("5.00")
        models.Model.save(self.tariff, update_fields=["hourly_rate"])
        self.product.name = "Учебная аккумуляторная дрель"
        self.product.save(update_fields=["name"])
        self.point.name, self.point.address = "Учебный пункт выдачи", "Вымышленный город, Учебная улица, дом 2"
        self.point.save(update_fields=["name", "address"])
        with connection.cursor() as cursor:
            cursor.execute("UPDATE payment_method SET is_default=TRUE, verification_status='confirmed' WHERE id=%s", [self.method.pk])
        self.contract, _ = contracts.create_contract(**{**self.request, "duration_days":30, "expected_initial_amount":Decimal("3600.00")})

    def generate(self):
        call_command("generate_contract_documents", stdout=StringIO(), stderr=StringIO())

    def test_initial_issue_extension_replay_history_and_owner_download(self):
        key = uuid4()
        payment = payments.pay_contract(customer_id=self.customer.pk, contract_id=self.contract.pk, idempotency_key=key)
        self.assertEqual(payment.status, "succeeded")
        self.generate()
        self.assertEqual(RentalDocument.objects.count(), 2)
        original_document = RentalDocument.objects.get(type="contract")
        original = (Path(self.files.name)/original_document.storage_path).read_bytes()
        self.grant_employee(self.actor)
        self.clock.return_value += timedelta(seconds=1)
        args = self.issue_args(self.contract)
        record_pre_issue(**args, condition_ok=True, completeness_ok=True)
        start_rental(**args)
        self.contract.refresh_from_db()
        self.clock.return_value = datetime(2026,12,22,10,tzinfo=timezone.utc)
        old_end = self.contract.current_end_at
        extension_key = uuid4()
        result = payments.extend_contract(customer_id=self.customer.pk, contract_id=self.contract.pk,
            expected_current_end_at=old_end, idempotency_key=extension_key)
        self.assertEqual(result.status, "succeeded")
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.current_end_at, datetime(2027,1,31,10,tzinfo=timezone.utc))
        self.assertEqual(self.contract.total_paid_amount, Decimal("7200.00"))
        with patch.object(TestPaymentAdapter, "charge") as charge:
            with patch("apps.documents.storage.publish", side_effect=OSError("synthetic storage failure")):
                with self.assertRaises(CommandError):
                    self.generate()
            self.contract.refresh_from_db()
            result.refresh_from_db()
            self.assertEqual(result.status, "succeeded")
            self.assertEqual(self.contract.total_paid_amount, Decimal("7200.00"))
            self.generate()
        charge.assert_not_called()
        self.assertEqual(RentalDocument.objects.count(), 4)
        self.assertEqual((Path(self.files.name)/original_document.storage_path).read_bytes(), original)
        self.generate()
        with patch.object(TestPaymentAdapter, "charge") as charge:
            replay = payments.pay_contract(customer_id=self.customer.pk, contract_id=self.contract.pk, idempotency_key=key)
            self.assertEqual(replay.pk, payment.pk)
            replay = payments.extend_contract(customer_id=self.customer.pk, contract_id=self.contract.pk,
                expected_current_end_at=old_end, idempotency_key=extension_key)
            self.assertEqual(replay.pk, result.pk)
            self.generate()
        charge.assert_not_called()
        self.assertEqual(RentalDocument.objects.count(), 4)
        client = APIClient()
        client.force_login(self.customer)
        dto = client.get(f"/api/contracts/{self.contract.pk}/documents/").json()
        self.assertEqual((len(dto["documents"]), dto["pending_types"]), (4, []))
        export = os.environ.get("AC_P3_DEMO_OUTPUT", "")
        for document in dto["documents"]:
            response = client.get(document["download_url"])
            self.assertEqual(response.status_code, 200)
            content = b"".join(response.streaming_content)
            response.close()
            if export:
                target = Path(export)
                target.mkdir(parents=True, exist_ok=True)
                (target/f"sandbox-{document['type']}.pdf").write_bytes(content)
        # A second successful extension adds its own pair and leaves every old byte intact.
        saved = {d.pk:(Path(self.files.name)/d.storage_path).read_bytes() for d in RentalDocument.objects.all()}
        self.clock.return_value += timedelta(days=1)
        payments.extend_contract(customer_id=self.customer.pk, contract_id=self.contract.pk,
            expected_current_end_at=self.contract.current_end_at, idempotency_key=uuid4())
        self.generate()
        self.assertEqual(RentalDocument.objects.count(), 6)
        for document in RentalDocument.objects.filter(pk__in=saved):
            self.assertEqual((Path(self.files.name)/document.storage_path).read_bytes(), saved[document.pk])

    @override_settings(PAYMENT_TEST_SCENARIO="pending")
    def test_actual_pending_creates_no_documents(self):
        result = payments.pay_contract(customer_id=self.customer.pk, contract_id=self.contract.pk, idempotency_key=uuid4())
        self.assertEqual(result.status, "pending")
        self.generate()
        self.assertEqual(RentalDocument.objects.count(), 0)

    @override_settings(PAYMENT_TEST_SCENARIO="failed")
    def test_actual_failed_creates_no_documents(self):
        result = payments.pay_contract(customer_id=self.customer.pk, contract_id=self.contract.pk, idempotency_key=uuid4())
        self.assertEqual(result.status, "failed")
        self.generate()
        self.assertEqual(RentalDocument.objects.count(), 0)
