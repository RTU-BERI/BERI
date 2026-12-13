"""S4 integration: real transactions, owner API and existing sandbox adapter."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Barrier
from unittest.mock import Mock, patch

from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.db import connection, close_old_connections, transaction
from django.test import TransactionTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.rentals.test_return import ReturnFixtures
from apps.rentals.test_rental_start import RentalStartFixtures
from apps.rentals.models import Rental
from .adapters import PaymentResult
from .financial_test_support import FinancialFixtureMixin
from .models import Payment, PaymentMethod, Debt
from .services import initial_payment, manage_payment_method, PaymentServiceError
from .test_support import FixtureMixin


def race(actions):
    barrier = Barrier(len(actions))
    def worker(action):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            return action()
        finally:
            connection.close()
    with ThreadPoolExecutor(max_workers=len(actions)) as pool:
        futures = [pool.submit(worker, action) for action in actions]
        return [future.result(timeout=20) for future in futures]


@override_settings(DEBUG=True, PAYMENT_ADAPTER="test", PAYMENT_TEST_SCENARIO="succeeded")
class AutoPaymentTests(FinancialFixtureMixin, TransactionTestCase):
    def test_succeeded_and_recovery_repeat(self):
        call_command('process_initial_payments', stdout=StringIO())
        call_command('process_initial_payments', stdout=StringIO())
        payment = Payment.objects.get(rental=self.rental)
        self.assertEqual(payment.status, 'succeeded')
        self.assertEqual(payment.amount, self.rental.final_amount)
        self.assertEqual(payment.idempotency_key, f'rental:{self.rental.pk}:initial')
        self.assertFalse(Debt.objects.exists())

    @override_settings(PAYMENT_TEST_SCENARIO="failed")
    def test_failed_creates_one_debt_without_recovery_recharge(self):
        initial_payment(self.rental.pk)
        initial_payment(self.rental.pk)
        self.assertEqual(Payment.objects.count(), 1)
        debt = Debt.objects.get(rental=self.rental)
        self.assertEqual((debt.status, debt.amount), ('open', self.rental.final_amount))

    @override_settings(PAYMENT_TEST_SCENARIO="pending")
    def test_pending_never_dispatches_again_or_creates_debt(self):
        initial_payment(self.rental.pk)
        with patch('apps.payments.services.get_payment_adapter') as adapter:
            call_command('process_initial_payments', stdout=StringIO())
            initial_payment(self.rental.pk)
        adapter.assert_not_called()
        self.assertEqual(Payment.objects.get().status, 'pending')
        self.assertFalse(Debt.objects.exists())

    def test_unknown_adapter_result_is_left_pending_without_retry(self):
        adapter = Mock()
        adapter.charge.side_effect = TimeoutError('private provider payload')
        with patch('apps.payments.services.get_payment_adapter', return_value=adapter):
            with self.assertLogs('apps.payments.services', level='WARNING') as logs:
                initial_payment(self.rental.pk)
            initial_payment(self.rental.pk)
        self.assertNotIn('private provider payload', str(logs.output))
        self.assertEqual(Payment.objects.get().status, 'pending')
        self.assertFalse(Debt.objects.exists())
        adapter.charge.assert_called_once()

    def test_parallel_initial_payment_dispatches_once_outside_atomic(self):
        adapter = Mock()
        def charge(**kwargs):
            self.assertFalse(connection.in_atomic_block)
            return PaymentResult('succeeded', 'test-one-operation')
        adapter.charge.side_effect = charge
        with patch('apps.payments.services.get_payment_adapter', return_value=adapter):
            race([lambda: initial_payment(self.rental.pk)] * 2)
        adapter.charge.assert_called_once()
        self.assertEqual(Payment.objects.count(), 1)

    def test_zero_amount_skipped(self):
        self.raw_update(Rental, self.rental.pk, final_amount=0)
        with patch('apps.payments.services.get_payment_adapter') as adapter:
            initial_payment(self.rental.pk)
        adapter.assert_not_called()
        self.assertFalse(Payment.objects.exists())

    def test_disabled_configuration_can_be_recovered_before_attempt_exists(self):
        with override_settings(PAYMENT_ADAPTER='disabled'):
            initial_payment(self.rental.pk)
        self.assertFalse(Payment.objects.exists())
        call_command('process_initial_payments', stdout=StringIO())
        self.assertEqual(Payment.objects.get().status, 'succeeded')


@override_settings(DEBUG=True, PAYMENT_ADAPTER='test', PAYMENT_TEST_SCENARIO='succeeded')
class ReturnPaymentTests(ReturnFixtures, TransactionTestCase):
    def setUp(self):
        past = timezone.now() - timedelta(hours=1)
        with patch('django.utils.timezone.now', return_value=past):
            super().setUp()

    def test_return_then_replay_charges_once(self):
        result = self.finish()
        self.assertTrue(result[2])
        self.assertEqual(Payment.objects.get(rental=self.rental).status, 'succeeded')
        self.assertFalse(self.finish()[2])
        self.assertEqual(Payment.objects.count(), 1)

    @override_settings(PAYMENT_TEST_SCENARIO='failed')
    def test_declined_return_creates_debt(self):
        self.finish()
        self.assertEqual(Debt.objects.get(rental=self.rental).status, 'open')
        self.assertEqual(Payment.objects.get().status, 'failed')

    @override_settings(PAYMENT_TEST_SCENARIO='pending')
    def test_pending_return_leaves_no_debt(self):
        self.finish()
        self.assertFalse(Debt.objects.exists())
        self.assertEqual(Payment.objects.get().status, 'pending')

    def test_failed_callback_does_not_rollback_return(self):
        adapter = Mock()
        def charge(**kwargs):
            self.assertFalse(connection.in_atomic_block)
            self.assertEqual(Rental.objects.get(pk=self.rental.pk).status, 'completed')
            raise TimeoutError('unknown')
        adapter.charge.side_effect = charge
        with patch('apps.payments.services.get_payment_adapter', return_value=adapter):
            self.assertTrue(self.finish()[2])
        self.assertEqual(Rental.objects.get(pk=self.rental.pk).status, 'completed')
        self.assertEqual(Payment.objects.get().status, 'pending')

    def test_lost_postcommit_callback_recovered_by_command(self):
        with patch('apps.rentals.returns.transaction.on_commit'):
            self.finish()
        self.assertFalse(Payment.objects.exists())
        call_command('process_initial_payments', stdout=StringIO())
        self.assertEqual(Payment.objects.get().status, 'succeeded')

    def test_rollback_drops_callback(self):
        with self.assertRaises(RuntimeError), transaction.atomic():
            self.finish()
            raise RuntimeError('outer rollback')
        self.assertEqual(Rental.objects.get(pk=self.rental.pk).status, 'active')
        self.assertFalse(Payment.objects.exists())

    def test_parallel_returns_charge_once(self):
        results = race([self.finish, self.finish])
        self.assertEqual(sum(result[2] for result in results), 1)
        self.assertEqual(Payment.objects.count(), 1)


@override_settings(DEBUG=True, PAYMENT_ADAPTER='test', BERI_LOCAL_BIND_CONFIRMED=True)
class MethodAPITests(FixtureMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(self.customer)

    def create(self):
        response = self.client.post('/api/payment-methods/', {}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def test_create_list_default_and_deactivate(self):
        data = self.create()
        self.assertNotIn('external_id', data)
        self.assertEqual(data['verification_status'], 'confirmed')
        self.assertFalse(data['is_default'])
        path = '/api/payment-methods/'+data['id']
        self.assertEqual(self.client.post(path+'/default/', {}, format='json').status_code, 200)
        self.assertEqual(PaymentMethod.objects.get(pk=data['id']).is_default, True)
        self.assertEqual(self.client.post(path+'/deactivate/', {}, format='json').status_code, 200)
        original = PaymentMethod.objects.get(pk=data['id']).deactivated_at
        self.client.post(path+'/deactivate/', {}, format='json')
        self.assertEqual(PaymentMethod.objects.get(pk=data['id']).deactivated_at, original)
        self.assertEqual(self.client.post(path+'/default/', {}, format='json').status_code, 409)

    def test_foreign_method_not_listed_or_mutable(self):
        foreign = self.make_confirmed_method(customer=self.other_customer)
        rows = self.client.get('/api/payment-methods/').data
        self.assertNotIn(str(foreign.pk), str(rows))
        for action in ['default', 'deactivate']:
            self.assertEqual(self.client.post(f'/api/payment-methods/{foreign.pk}/{action}/', {}, format='json').status_code, 404)

    def test_reject_untrusted_fields_and_card_data(self):
        for data in [{'external_id': 'client-token'}, {'verification_status': 'confirmed'}, {'pan': '4111111111111111'}, {'cvv': '123'}]:
            self.assertEqual(self.client.post('/api/payment-methods/', data, format='json').status_code, 400)

    def test_creation_fails_closed_outside_local_sandbox(self):
        for settings in [dict(DEBUG=False), dict(PAYMENT_ADAPTER='disabled'), dict(BERI_LOCAL_BIND_CONFIRMED=False)]:
            with override_settings(**settings):
                self.assertEqual(self.client.post('/api/payment-methods/', {}, format='json').status_code, 403)

    def test_create_and_default_pass_existing_booking_gate(self):
        from apps.reservations.services import _check_booking_eligibility, ReservationEligibilityError
        with transaction.atomic(), self.assertRaises(ReservationEligibilityError):
            _check_booking_eligibility(self.customer.pk)
        data = self.create()
        self.client.post(f"/api/payment-methods/{data['id']}/default/", {}, format='json')
        with transaction.atomic():
            _check_booking_eligibility(self.customer.pk)

    def test_inactive_stale_account_employee_and_anonymous_rejected(self):
        self.customer.is_active = False
        self.customer.save()
        self.assertEqual(self.client.get('/api/payment-methods/').status_code, 403)
        self.client.force_authenticate(self.employee_account)
        self.assertEqual(self.client.get('/api/payment-methods/').status_code, 403)
        self.client.force_authenticate(None)
        self.assertIn(self.client.get('/api/payment-methods/').status_code, [401, 403])

    def test_real_session_requires_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.customer)
        self.assertEqual(client.post('/api/payment-methods/', {}, format='json').status_code, 403)


class MethodObligationTests(FinancialFixtureMixin, TestCase):
    def deactivate(self):
        return manage_payment_method(customer_account_id=self.customer.pk, action='deactivate', method_id=self.payment_method.pk)

    def test_completed_unpaid_without_debt_blocks_deactivation(self):
        with self.assertRaises(PaymentServiceError): self.deactivate()

    def test_open_debt_and_pending_block_deactivation(self):
        self.make_debt()
        self.make_payment()
        with self.assertRaises(PaymentServiceError): self.deactivate()

    def test_active_rental_blocks_deactivation_even_with_old_paid_history(self):
        self.make_paid_history()
        self.make_rental(reservation=self.make_reservation(item=self.make_item()), method=self.payment_method)
        with self.assertRaises(PaymentServiceError): self.deactivate()

    def test_paid_history_retained_after_deactivation(self):
        self.make_paid_history()
        before = list(Payment.objects.values())
        self.deactivate()
        self.assertEqual(list(Payment.objects.values()), before)
        self.assertTrue(Rental.objects.filter(payment_method=self.payment_method).exists())


@override_settings(DEBUG=True, PAYMENT_ADAPTER='test', BERI_LOCAL_BIND_CONFIRMED=True)
class MethodRaceTests(FixtureMixin, TransactionTestCase):
    def test_concurrent_defaults_leave_one_default(self):
        methods = [self.make_confirmed_method(), self.make_confirmed_method()]
        race([lambda m=m: manage_payment_method(customer_account_id=self.customer.pk,
              action='default', method_id=m.pk) for m in methods])
        self.assertEqual(PaymentMethod.objects.filter(customer_account=self.customer, is_default=True).count(), 1)

    def test_default_and_deactivate_are_serialized(self):
        method = self.make_confirmed_method()
        def default():
            try:
                manage_payment_method(customer_account_id=self.customer.pk, action='default', method_id=method.pk)
            except PaymentServiceError:
                pass
        race([default, lambda: manage_payment_method(customer_account_id=self.customer.pk,
              action='deactivate', method_id=method.pk)])
        method.refresh_from_db()
        self.assertEqual((method.status, method.is_default), ('inactive', False))


@override_settings(DEBUG=True, PAYMENT_ADAPTER='test', BERI_LOCAL_BIND_CONFIRMED=True)
class MethodIssuanceTests(RentalStartFixtures, TestCase):
    def test_new_default_is_used_by_existing_issuance_service(self):
        method = manage_payment_method(customer_account_id=self.customer.pk, action='create')
        manage_payment_method(customer_account_id=self.customer.pk, action='default', method_id=method.pk)
        rental, created = self.start()
        self.assertTrue(created)
        self.assertEqual(rental.payment_method_id, method.pk)
