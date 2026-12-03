"""PostgreSQL and filesystem tests on synthetic persisted P1/P2 facts."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone as utc
from decimal import Decimal
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import close_old_connections, connection, models, transaction
from django.test import TransactionTestCase, override_settings
from pypdf import PdfReader
from rest_framework.test import APIClient

from apps.academic_test_support import AcademicFixtures
from apps.contracts import services as contracts
from apps.contract_payments.models import ContractPayment
from .errors import DocumentError
from .events import expected_types
from .generation import generate_document
from .models import RentalDocument
from .pdf import render_pdf
from .services import get_document_for_download, list_contract_documents
from . import storage


class DocumentFixtures(AcademicFixtures):
    def setUp(self):
        super().setUp()
        self.now = self.contract.created_at
        self.files = TemporaryDirectory(prefix="ac-p3-")
        self.addCleanup(self.files.cleanup)
        self.config = override_settings(AC_PRIVATE_DOCUMENT_ROOT=Path(self.files.name))
        self.config.enable()
        self.addCleanup(self.config.disable)
        self.client = APIClient()
        self.client.force_authenticate(self.customer)

    def successful_initial(self):
        """Use actual P1 transitions plus a synthetic persisted P2 success."""
        payment_id = uuid4()
        method = self.make_method(confirmed=True)
        with connection.cursor() as cursor:
            cursor.execute("UPDATE payment_method SET is_default=TRUE WHERE id=%s", [method.pk])
        with transaction.atomic():
            contracts.lock_contract_for_payment(customer_id=self.customer.pk, contract_id=self.contract.pk)
            contracts.mark_payment_pending(contract_id=self.contract.pk, operation_id=payment_id,
                payment_method_id=method.pk, amount=self.contract.initial_amount)
            contracts.confirm_initial_payment(contract_id=self.contract.pk, operation_id=payment_id,
                amount=self.contract.initial_amount, resolved_at=self.now)
        self.contract.refresh_from_db()
        return self.make_contract_payment(id=payment_id, status="succeeded", payment_method=method,
            created_at=self.now, resolved_at=self.now)

    def extension_success(self, *, old_end=None):
        old_end = old_end or self.contract.current_end_at
        extension = self.make_extension(status="succeeded", old_end_at=old_end,
            proposed_end_at=old_end + timedelta(days=30))
        return self.make_contract_payment(status="succeeded", purpose="extension", extension=extension)

    def generate(self, payment, kind="contract", **kwargs):
        return generate_document(payment_id=payment.pk, document_type=kind, **kwargs)

    def run_command(self, **kwargs):
        output = StringIO()
        call_command("generate_contract_documents", stdout=output, stderr=StringIO(), **kwargs)
        return output.getvalue()

    def contents(self, document):
        return (Path(self.files.name) / document.storage_path).read_bytes()


class DocumentGenerationTests(DocumentFixtures, TransactionTestCase):
    def test_initial_pair_and_idempotent_command(self):
        payment = self.successful_initial()
        self.assertIn("created=2", self.run_command())
        documents = list(RentalDocument.objects.all())
        before = {d.pk: (d.number, d.sha256, d.created_at, self.contents(d)) for d in documents}
        self.assertIn("existing=2", self.run_command())
        self.assertEqual(RentalDocument.objects.count(), 2)
        self.assertEqual(before, {d.pk: (d.number, d.sha256, d.created_at, self.contents(d)) for d in RentalDocument.objects.all()})
        for doc in documents:
            self.assertEqual(doc.event_key, f"{doc.type}:{payment.pk}")
            self.assertEqual(doc.number, "DOC-" + doc.pk.hex)

    def test_pending_failed_never_generate(self):
        pending = self.make_contract_payment()
        failed = self.make_contract_payment(status="failed")
        self.assertEqual(expected_types(pending), ())
        self.assertEqual(expected_types(failed), ())
        self.assertIn("created=0", self.run_command())
        for payment in (pending, failed):
            with self.assertRaises(DocumentError):
                self.generate(payment)
        self.assertEqual(list(Path(self.files.name).iterdir()), [])

    def test_two_extensions_keep_separate_pairs_and_original(self):
        initial = self.successful_initial()
        self.run_command()
        contract = RentalDocument.objects.get(type="contract")
        before = self.contents(contract)
        first = self.extension_success()
        second = self.extension_success(old_end=first.extension.proposed_end_at)
        self.assertIn("created=4", self.run_command())
        self.assertEqual(RentalDocument.objects.count(), 6)
        self.assertEqual(self.contents(contract), before)
        for payment in (first, second):
            self.assertEqual(set(RentalDocument.objects.filter(payment=payment).values_list("type", flat=True)),
                             {"extension_agreement", "extension_receipt"})
        self.assertFalse(self.generate(initial)[1])

    def test_reject_inconsistent_relations_and_unapplied_extension(self):
        self.successful_initial()
        payment = self.extension_success()
        for field, value in (("status", "pending"), ("applied_at", None), ("contract_id", uuid4())):
            saved = getattr(payment.extension, field)
            setattr(payment.extension, field, value)
            self.assertEqual(expected_types(payment), ())
            setattr(payment.extension, field, saved)
        with connection.cursor() as cursor:
            cursor.execute("UPDATE contract_payment SET amount=amount+1 WHERE id=%s", [payment.pk])
        with self.assertRaises(DocumentError):
            self.generate(payment, "extension_agreement")

    def test_storage_failure_leaves_payment_and_recovers(self):
        payment = self.successful_initial()
        before = ContractPayment.objects.values().get(pk=payment.pk)
        with patch("apps.documents.storage.os.fsync", side_effect=OSError("sensitive local path")):
            with self.assertRaises(CommandError):
                self.run_command()
        self.assertFalse(RentalDocument.objects.exists())
        self.assertEqual(list(Path(self.files.name).iterdir()), [])
        self.assertEqual(ContractPayment.objects.values().get(pk=payment.pk), before)
        self.assertIn("created=2", self.run_command())
        self.assertEqual(ContractPayment.objects.values().get(pk=payment.pk), before)

    def test_sql_failure_complete_orphan_is_adopted(self):
        payment = self.successful_initial()
        with patch.object(models.Model, "save", side_effect=RuntimeError("unknown commit")):
            with self.assertRaises(RuntimeError):
                self.generate(payment)
        self.assertFalse(RentalDocument.objects.exists())
        self.assertEqual(len(list(Path(self.files.name).glob("*.pdf"))), 1)
        document, created = self.generate(payment)
        self.assertTrue(created)
        self.assertEqual(len(list(Path(self.files.name).glob("*.pdf"))), 1)
        self.assertEqual(storage.validate_pdf(self.contents(document)), document.sha256)

    def test_error_in_first_template_does_not_block_second(self):
        self.successful_initial()
        def sometimes(**kwargs):
            if kwargs["document_type"] == "contract":
                raise ValueError("unsafe template data")
            return render_pdf(**kwargs)
        with patch("apps.documents.generation.render_pdf", side_effect=sometimes):
            with self.assertRaises(CommandError):
                self.run_command()
        self.assertEqual(list(RentalDocument.objects.values_list("type", flat=True)), ["initial_receipt"])
        self.assertIn("created=1", self.run_command())

    def test_missing_corrupt_and_repair_preserve_identity_hash(self):
        payment = self.successful_initial()
        document, _ = self.generate(payment)
        path, original = Path(self.files.name) / document.storage_path, self.contents(document)
        path.unlink()
        with self.assertRaises(DocumentError):
            self.generate(payment)
        repaired, created = self.generate(payment, repair_files=True)
        self.assertFalse(created)
        self.assertEqual(repaired.pk, document.pk)
        self.assertEqual(path.read_bytes(), original)
        path.write_bytes(b"%PDF-partial")
        with self.assertRaises(DocumentError):
            get_document_for_download(customer_id=self.customer.pk, document_id=document.pk)
        self.generate(payment, repair_files=True)
        self.assertEqual(path.read_bytes(), original)
        with patch("apps.documents.generation.render_pdf", return_value=original + b"\n%%EOF"):
            path.unlink()
            with self.assertRaises(DocumentError) as error:
                self.generate(payment, repair_files=True)
        self.assertEqual(error.exception.code, "repair_checksum_mismatch")
        self.assertFalse(path.exists())

    def test_publish_never_overwrites_or_removes_other_file(self):
        name = f"{uuid4()}.pdf"
        content = b"%PDF-1.4\n" + b"x" * 200 + b"\n%%EOF"
        storage.publish(name, content)
        with self.assertRaises(FileExistsError):
            storage.publish(name, content + b"\n%%EOF")
        self.assertEqual((Path(self.files.name) / name).read_bytes(), content)
        self.assertFalse(list(Path(self.files.name).glob(".ac-p3-*")))

    def test_generation_refuses_financial_atomic_context(self):
        payment = self.successful_initial()
        with transaction.atomic(), self.assertRaises(DocumentError) as error:
            self.generate(payment)
        self.assertEqual(error.exception.code, "invalid_generation_context")

    def test_same_event_concurrency_and_lock_release(self):
        payment = self.successful_initial()
        entered, release = Event(), Event()
        def slow_render(**kwargs):
            if kwargs["document_type"] == "contract":
                entered.set()
                if not release.wait(20):
                    raise RuntimeError("test timeout")
            return render_pdf(**kwargs)
        def worker():
            close_old_connections()
            try:
                return self.run_command()
            finally:
                connection.close()
        with ThreadPoolExecutor(max_workers=1) as pool, patch("apps.documents.generation.render_pdf", side_effect=slow_render):
            future = pool.submit(worker)
            try:
                self.assertTrue(entered.wait(20))
                with self.assertRaises(DocumentError) as error:
                    self.generate(payment)
                self.assertEqual(error.exception.code, "event_busy")
                self.assertIn("busy=1", self.run_command())
            finally:
                release.set()
            self.assertIn("created=1", future.result(timeout=30))
        self.assertFalse(self.generate(payment)[1])
        self.assertEqual(RentalDocument.objects.filter(event_key=f"contract:{payment.pk}").count(), 1)

    def test_paths_reject_absolute_traversal_and_public_root(self):
        for name in ("../secret.pdf", "/etc/passwd", "C:/secret.pdf", "name.pdf", f"{uuid4()}.pdf/../x", "\\\\host\\secret.pdf"):
            with self.subTest(name=name), self.assertRaises(DocumentError):
                storage.path_for(name)
        with override_settings(AC_PRIVATE_DOCUMENT_ROOT=Path(self.files.name), MEDIA_ROOT=Path(self.files.name)):
            with self.assertRaises(DocumentError):
                storage.private_root()

    def test_internal_customer_role_and_owner_checks(self):
        payment = self.successful_initial()
        document, _ = self.generate(payment)
        for service, key, value in ((list_contract_documents, "contract_id", self.contract.pk),
                                    (get_document_for_download, "document_id", document.pk)):
            with self.assertRaises(DocumentError) as error:
                service(customer_id=self.other_customer.pk, **{key: value})
            self.assertEqual(error.exception.code, "not_found")
            with self.assertRaises(DocumentError) as error:
                service(customer_id=self.actor.pk, **{key: value})
            self.assertEqual(error.exception.code, "permission_denied")

    def test_api_list_pending_sort_and_safe_dto(self):
        route = f"/api/contracts/{self.contract.pk}/documents/"
        self.assertEqual(self.client.get(route).json(), {"documents": [], "pending_types": []})
        payment = self.successful_initial()
        self.assertEqual(self.client.get(route).json()["pending_types"], ["contract", "initial_receipt"])
        self.generate(payment)
        self.assertEqual(self.client.get(route).json()["pending_types"], ["initial_receipt"])
        self.run_command()
        docs = self.client.get(route).json()
        self.assertEqual(docs["pending_types"], [])
        self.assertEqual([x["id"] for x in docs["documents"]], [str(x.pk) for x in RentalDocument.objects.order_by("-created_at", "id")])
        for item in docs["documents"]:
            self.assertEqual(set(item), {"id", "type", "number", "created_at", "payment_id", "extension_id", "download_url"})
            self.assertTrue(item["created_at"].endswith("Z"))
            self.assertEqual(item["payment_id"], str(payment.pk))
            self.assertIsNone(item["extension_id"])
            self.assertNotIn("media", item["download_url"].lower())

    def test_api_download_headers_bytes_and_errors(self):
        document, _ = self.generate(self.successful_initial())
        route = f"/api/documents/{document.pk}/download/"
        response = self.client.get(route)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertEqual(response["Content-Disposition"], f'attachment; filename="{document.number}.pdf"')
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(b"".join(response.streaming_content), self.contents(document))
        response.close()
        (Path(self.files.name) / document.storage_path).write_bytes(b"broken")
        response = self.client.get(route)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "file_unavailable")
        self.assertNotIn(self.files.name, response.content.decode())

    def test_api_access_anonymous_employee_other_and_nonexistent(self):
        document, _ = self.generate(self.successful_initial())
        routes = [f"/api/contracts/{self.contract.pk}/documents/", f"/api/documents/{document.pk}/download/"]
        for actor, status in ((None, 403), (self.actor, 403), (self.other_customer, 404)):
            self.client.force_authenticate(actor)
            for route in routes:
                with self.subTest(actor=actor, route=route):
                    response = self.client.get(route)
                    self.assertEqual(response.status_code, status)
                    self.assertEqual(set(response.json()), {"code", "detail"})
        self.client.force_authenticate(self.customer)
        for route in (f"/api/contracts/{uuid4()}/documents/", f"/api/documents/{uuid4()}/download/"):
            self.assertEqual(self.client.get(route).status_code, 404)
        self.assertEqual(self.client.post(routes[0], {}).status_code, 405)

    def test_actual_session_authentication(self):
        self.successful_initial()
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.customer)
        self.assertEqual(client.get(f"/api/contracts/{self.contract.pk}/documents/").status_code, 200)
        self.customer.is_active = False
        self.customer.save(update_fields=["is_active"])
        self.assertEqual(client.get(f"/api/contracts/{self.contract.pk}/documents/").status_code, 403)


class DocumentContentTests(DocumentFixtures, TransactionTestCase):
    def extract(self, content):
        reader = PdfReader(BytesIO(content))
        self.assertTrue(all(abs(float(p.mediabox.width) - 595.28) < 1 and abs(float(p.mediabox.height) - 841.89) < 1 for p in reader.pages))
        return "\n".join(page.extract_text() for page in reader.pages)

    def test_all_four_pdf_types_russian_dates_money_and_snapshots(self):
        payment = self.successful_initial()
        extension = self.extension_success()
        for operation, types in ((payment, ("contract", "initial_receipt")), (extension, ("extension_agreement", "extension_receipt"))):
            for kind in types:
                with self.subTest(kind=kind):
                    document, _ = self.generate(operation, kind)
                    text = self.extract(self.contents(document))
                    self.assertIn(self.contract.number, text)
                    self.assertIn(document.number, text)
                    self.assertIn(str(operation.pk), text)
                    self.assertIn("Europe/Moscow, UTC+03:00", text)
                    self.assertIn("8640.00 RUB", text)
                    self.assertIn("Учебный образец", text)
                    self.assertNotIn("\ufffd", text)
                    if kind.endswith("receipt"):
                        self.assertIn("Не является кассовым чеком", text)
                    else:
                        self.assertIn(self.contract.party_snapshot["full_name"], text)
                    if kind.startswith("extension"):
                        self.assertIn(str(extension.extension_id), text)

    def test_organization_long_addresses_escape_and_automatic_pagination(self):
        payment = self.successful_initial()
        # Detached fixture models only: runtime snapshots are never modified.
        payment.contract.party_type = "organization"
        payment.contract.party_snapshot = dict(name='ООО «Учебная организация <тест> & образец»', inn="0000000000", kpp="000000000",
            ogrn="0000000000000", legal_address="Вымышленный длинный адрес " * 180,
            representative_name="Учебный Представитель", phone="+70000000000")
        payment.contract.item_snapshot["product_name"] = "Учебный очень длинный товар " * 80
        content = render_pdf(payment=payment, document_type="contract", number="DOC-"+uuid4().hex)
        text = self.extract(content)
        self.assertIn("<тест> & образец", text)
        self.assertIn("0000000000000", text)
        self.assertIn("Учебный Представитель", text)
        self.assertGreater(len(PdfReader(BytesIO(content)).pages), 2)

    def test_original_pdf_uses_original_end_after_live_data_and_end_change(self):
        payment = self.successful_initial()
        document, _ = self.generate(payment)
        original = self.contents(document)
        self.product.name = "Текущее изменённое имя"
        self.product.save(update_fields=["name"])
        self.point.address = "Текущий изменённый адрес"
        self.point.save(update_fields=["address"])
        with connection.cursor() as cursor:
            cursor.execute("UPDATE rental_contract SET current_end_at=current_end_at+interval '30 days' WHERE id=%s", [self.contract.pk])
        payment.refresh_from_db()
        # Regenerate to compare templates, not only check that a cached file exists.
        after = render_pdf(payment=payment, document_type="contract", number=document.number)
        self.assertEqual(original, after)
        text = self.extract(after)
        self.assertNotIn("Текущее изменённое", text)

    def test_demo_period_uses_saved_amounts_without_recalculation(self):
        payment = self.successful_initial()
        contract = payment.contract
        start = datetime(2026, 12, 2, 10, tzinfo=utc.utc)
        contract.created_at = contract.planned_start_at = start
        contract.planned_end_at = datetime(2027, 1, 1, 10, tzinfo=utc.utc)
        contract.current_end_at = datetime(2027, 1, 31, 10, tzinfo=utc.utc)
        contract.hourly_rate_applied, contract.initial_amount = Decimal("5.00"), Decimal("3600.00")
        payment.amount, payment.resolved_at = Decimal("3600.00"), start
        text = self.extract(render_pdf(payment=payment, document_type="contract", number="DOC-"+uuid4().hex))
        for expected in ("02.12.2026 13:00:00", "01.01.2027 13:00:00", "5.00 RUB", "3600.00 RUB"):
            self.assertIn(expected, text)
        self.assertNotIn("31.01.2027", text)
