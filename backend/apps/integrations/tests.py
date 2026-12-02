from decimal import Decimal
from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from apps.academic_test_support import AcademicFixtures


class IntegrationSchemaTests(AcademicFixtures, TestCase):
    def test_organization_unique_inn_kpp_and_different_branch_allowed(self):
        self.make_organization();self.make_organization(kpp="000000001")
        with self.assertRaises(IntegrityError),transaction.atomic():self.make_organization()

    def test_literal_char_and_numeric_precision(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT table_name,column_name,data_type,character_maximum_length,numeric_precision,numeric_scale FROM information_schema.columns WHERE (table_name,column_name) IN (('organization','inn'),('telegram_link_token','token_hash'),('rental_document','sha256'),('exchange_rate','value_rub'))")
            rows={(r[0],r[1]):r[2:] for r in cursor.fetchall()}
        self.assertEqual(rows[("organization","inn")][:2],("character",10))
        self.assertEqual(rows[("telegram_link_token","token_hash")][:2],("character",64))
        self.assertEqual(rows[("rental_document","sha256")][:2],("character",64))
        self.assertEqual(rows[("exchange_rate","value_rub")][-2:],(20,8))

    def test_organization_shape_and_source_checks(self):
        for values in ({"inn":"123"},{"ogrn":"x"},{"source":"other"}):
            with self.subTest(values=values),self.assertRaises(IntegrityError),transaction.atomic():self.make_organization(**values)

    def test_exchange_rate_unique_currency_date_and_pair_allowed(self):
        self.make_rate();self.make_rate(currency="EUR")
        with self.assertRaises(IntegrityError),transaction.atomic():self.make_rate()

    def test_exchange_rate_positive_finite_and_currency_checks(self):
        for values in ({"nominal":0},{"value_rub":Decimal("0")},{"currency":"GBP"}):
            with self.subTest(values=values),self.assertRaises(IntegrityError),transaction.atomic():self.make_rate(**values)

    def test_kpp_does_not_have_an_unapproved_numeric_only_constraint(self):
        obj=self.make_organization(kpp="AB1234567")
        self.assertEqual(obj.kpp,"AB1234567")
