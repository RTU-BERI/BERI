"""Customer read boundary on real PostgreSQL, no financial writers added."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Event
from unittest.mock import Mock, patch
from uuid import uuid4

from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.payments.adapters import PaymentResult
from apps.payments.models import Debt, Payment
from apps.payments.test_debts import DebtFixtures
from .customer_reads import customer_rentals


class CustomerRentalReadTests(DebtFixtures, TestCase):
    def write(self, instance, **values):
        self.raw_update(type(instance), instance.pk, **values)

    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_login(self.customer)
        self.list_url = reverse('customer-rental-list')
        self.detail_url = reverse('customer-rental-detail', kwargs={'pk': self.rental.pk})

    def test_explicit_fields_decimal_and_read_only_snapshot(self):
        before = self.snapshot()
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(set(response.data), {'id', 'contract_id', 'reservation_id', 'product_id', 'pickup_point_id',
            'status', 'started_at', 'ended_at', 'hourly_rate_applied', 'final_amount', 'payments', 'debt'})
        self.assertEqual(response.data['final_amount'], '12.00')
        self.assertEqual(response.data['hourly_rate_applied'], str(self.rental.hourly_rate_applied))
        self.assertEqual(response.data['payments'], [])
        self.assertIsNone(response.data['debt'])
        self.assertEqual(self.snapshot(), before)

    def test_anonymous_and_employee_forbidden_even_with_superuser(self):
        for account in (None, self.actor):
            self.client.logout()
            if account:
                self.write(account, is_staff=True, is_superuser=True)
                self.client.force_login(account)
            for url in (self.list_url, self.detail_url):
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_foreign_customer_cannot_claim_owner_or_elevate_with_staff(self):
        self.write(self.other_customer, is_staff=True, is_superuser=True)
        self.client.force_login(self.other_customer)
        response = self.client.get(self.list_url, {'customer_id': str(self.customer.pk)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])
        self.assertEqual(self.client.get(self.detail_url).status_code, 404)

    def test_inactive_and_role_changes_take_effect_on_next_read(self):
        self.assertEqual(self.client.get(self.list_url).status_code, 200)
        self.write(self.customer, account_type='employee')
        self.assertEqual(self.client.get(self.detail_url).status_code, 403)
        self.write(self.customer, account_type='customer', is_active=False)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)

    def test_unknown_invalid_and_foreign_uuid_not_found(self):
        for key in (uuid4(), 'not-a-uuid'):
            self.assertEqual(self.client.get(f'/api/rentals/{key}/').status_code, 404)

    def test_active_and_completed_history_are_in_one_list_sorted(self):
        active = self.make_rental(reservation=self.reservation)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data[0]['id'], str(active.pk))
        self.assertEqual(response.data[0]['status'], 'active')
        self.assertIsNone(response.data[0]['ended_at'])
        self.assertIsNone(response.data[0]['final_amount'])
        self.assertEqual(len(response.data), 2)

    def test_current_catalog_tariff_cannot_change_saved_rate_or_final_amount(self):
        before = self.client.get(self.detail_url).data
        self.write(self.tariff, hourly_rate=Decimal('999.00'))
        after = self.client.get(self.detail_url).data
        self.assertEqual(after['hourly_rate_applied'], before['hourly_rate_applied'])
        self.assertEqual(after['final_amount'], before['final_amount'])

    def test_zero_amount_is_a_decimal_string_not_null(self):
        self.raw_update(type(self.rental), self.rental.pk, final_amount=Decimal('0.00'))
        self.assertEqual(self.client.get(self.detail_url).data['final_amount'], '0.00')

    def test_financial_attempts_and_debt_are_safe_and_consistent(self):
        debt = self.open_debt()
        self.settle(debt)
        before = self.snapshot()
        row = self.client.get(self.detail_url).data
        self.assertEqual([p['status'] for p in row['payments']], ['failed', 'succeeded'])
        self.assertEqual(row['debt']['status'], 'paid')
        self.assertEqual(row['debt']['payment_status'], 'succeeded')
        self.assertEqual(row['debt']['amount'], row['final_amount'])
        for payment in row['payments']:
            self.assertEqual(set(payment), {'id', 'amount', 'status', 'created_at', 'resolved_at'})
        self.assertEqual(set(row['debt']), {'id', 'rental_id', 'amount', 'status', 'created_at', 'settled_at', 'payment_status'})
        for secret in ('external_id', 'idempotency_key', 'failure_message', 'failure_code', 'customer_phone', 'payment_method'):
            self.assertNotIn(secret, str(row))
        self.assertEqual(self.snapshot(), before)

    def test_pending_without_debt_and_definitive_success_without_debt_are_visible(self):
        for status in ('pending', 'succeeded'):
            rental = self.make_completed_rental()
            self.attempt('no-debt-' + status, status, rental)
            row = self.client.get(reverse('customer-rental-detail', kwargs={'pk': rental.pk})).data
            self.assertEqual(row['payments'][0]['status'], status)
            self.assertIsNone(row['debt'])

    def test_read_only_methods_and_head_options(self):
        for url in (self.list_url, self.detail_url):
            for method in ('post', 'put', 'patch', 'delete'):
                self.assertEqual(getattr(self.client, method)(url, {}, format='json').status_code, 405)
            self.assertEqual(self.client.head(url).status_code, 200)
            self.assertEqual(self.client.options(url).status_code, 200)

    def test_financial_read_is_one_sql_statement(self):
        self.open_debt()
        with self.assertNumQueries(1):
            rows = list(customer_rentals().filter(pk=self.rental.pk))
            self.assertEqual(rows[0].debt_row['status'], 'open')
            self.assertEqual(rows[0].payment_rows[0]['status'], 'failed')


class CustomerRentalSnapshotTests(DebtFixtures, TransactionTestCase):
    def test_read_during_settlement_sees_pending_open_then_succeeded_paid(self):
        debt = self.open_debt()
        entered, release = Event(), Event()
        adapter = Mock()
        def charge(**kwargs):
            entered.set()
            if not release.wait(timeout=10):
                raise AssertionError('Settlement barrier was not released')
            return PaymentResult('succeeded', 'customer-read-concurrent')
        adapter.charge.side_effect = charge
        def pay():
            close_old_connections()
            try:
                return self.settle(debt)
            finally:
                connection.close()
        with patch('apps.payments.services.get_payment_adapter', return_value=adapter):
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(pay)
                try:
                    self.assertTrue(entered.wait(timeout=5))
                    row = customer_rentals().get(pk=self.rental.pk)
                    self.assertEqual(row.debt_row['status'], 'open')
                    self.assertEqual(row.debt_row['payment_status'], 'pending')
                    self.assertEqual(row.payment_rows[-1]['status'], 'pending')
                finally:
                    release.set()
                future.result(timeout=15)
        row = customer_rentals().get(pk=self.rental.pk)
        self.assertEqual(row.debt_row['status'], 'paid')
        self.assertEqual(row.debt_row['payment_status'], 'succeeded')
        self.assertEqual(row.payment_rows[-1]['status'], 'succeeded')
