from django.db import IntegrityError, transaction
from django.test import TestCase
from apps.academic_test_support import AcademicFixtures
from .models import RentalDocument


class DocumentSchemaTests(AcademicFixtures, TestCase):
    def test_synthetic_ready_document_and_no_public_url(self):
        doc=self.make_document();self.assertEqual(doc.type,"contract")
        self.assertFalse(hasattr(doc,"url"))

    def test_event_number_and_path_unique(self):
        doc=self.make_document()
        for field in ("event_key","number","storage_path"):
            with self.subTest(field=field),self.assertRaises(IntegrityError),transaction.atomic():
                self.make_document(**{field:getattr(doc,field)})

    def test_document_type_and_checksum_checks(self):
        for values in ({"type":"other"},{"type":"extension_receipt"},{"sha256":"x"*64},{"number":"wrong"},{"storage_path":""}):
            with self.subTest(values=values),self.assertRaises(IntegrityError),transaction.atomic():self.make_document(**values)
