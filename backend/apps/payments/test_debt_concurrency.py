"""Real PostgreSQL connections and in-flight adapter barriers for S3-P4."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest.mock import Mock, patch
from uuid import uuid4

from django.db import close_old_connections, connection
from django.test import TransactionTestCase, override_settings

from apps.rentals.issuance import start_rental
from apps.rentals.services import record_pre_issue
from apps.rentals.test_return import ReturnFixtures
from apps.reservations.services import ReservationConflict, create_reservation
from .adapters import PaymentResult
from .models import Debt, Payment
from .services import PaymentServiceError, create_payment_attempt, record_payment_result, settle_debt
from .test_debts import DebtFixtures


def worker(action):
    close_old_connections()
    try:
        connection.ensure_connection()
        with connection.cursor() as cursor:
            cursor.execute("SET lock_timeout='5s'")
            cursor.execute("SET statement_timeout='10s'")
        return action()
    except (PaymentServiceError, ReservationConflict):
        return 'conflict'
    finally:
        connection.close()


def race(actions):
    barrier = Barrier(len(actions))
    def action(fn):
        barrier.wait(timeout=10)
        return worker(fn)
    with ThreadPoolExecutor(max_workers=len(actions)) as pool:
        futures = [pool.submit(action, fn) for fn in actions]
        return [future.result(timeout=20) for future in futures]


class DebtConcurrencyTests(DebtFixtures, TransactionTestCase):
    def test_same_key_parallel_requests_dispatch_only_once(self):
        debt = self.open_debt()
        adapter = Mock()
        def charge(**args):
            self.assertFalse(connection.in_atomic_block)
            return PaymentResult('succeeded', 'same-operation')
        adapter.charge.side_effect = charge
        with patch('apps.payments.services.get_payment_adapter', return_value=adapter):
            results = race([lambda: self.settle(debt).pk] * 2)
        self.assertEqual(results[0], results[1])
        adapter.charge.assert_called_once()
        self.assertEqual(Payment.objects.filter(rental=self.rental).count(), 2)
        self.assertEqual(Debt.objects.get(pk=debt.pk).status, 'paid')

    def test_replay_returns_pending_while_original_adapter_still_running(self):
        debt = self.open_debt()
        entered, release = Event(), Event()
        adapter = Mock()
        def charge(**args):
            self.assertFalse(connection.in_atomic_block)
            entered.set()
            if not release.wait(timeout=8):
                raise AssertionError('Adapter barrier was not released')
            return PaymentResult('succeeded', 'in-flight-operation')
        adapter.charge.side_effect = charge
        with patch('apps.payments.services.get_payment_adapter', return_value=adapter):
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(worker, lambda: self.settle(debt))
                try:
                    self.assertTrue(entered.wait(timeout=5))
                    second = pool.submit(worker, lambda: self.settle(debt))
                    pending = second.result(timeout=3)
                    self.assertEqual(pending.status, 'pending')
                    self.assertFalse(first.done())
                    self.assertEqual(Debt.objects.get(pk=debt.pk).status, 'open')
                finally:
                    release.set()
                self.assertEqual(first.result(timeout=10).pk, pending.pk)
        adapter.charge.assert_called_once()

    def test_different_key_cannot_dispatch_while_first_is_in_flight(self):
        debt = self.open_debt()
        entered, release = Event(), Event()
        adapter = Mock()
        def charge(**args):
            entered.set()
            self.assertTrue(release.wait(timeout=8))
            return PaymentResult('pending', 'held-operation')
        adapter.charge.side_effect = charge
        with patch('apps.payments.services.get_payment_adapter', return_value=adapter):
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(worker, lambda: self.settle(debt))
                try:
                    self.assertTrue(entered.wait(timeout=5))
                    second = pool.submit(worker, lambda: self.settle(debt, key='other-key'))
                    self.assertEqual(second.result(timeout=3), 'conflict')
                finally:
                    release.set()
                first.result(timeout=10)
        adapter.charge.assert_called_once()
        self.assertEqual(Debt.objects.get(pk=debt.pk).status, 'open')

    def test_parallel_failed_result_creates_one_debt(self):
        payment = self.attempt(status='pending')
        result = PaymentResult('failed', payment.external_id, failure_code='declined')
        replies = race([lambda: record_payment_result(payment_id=payment.pk, result=result).pk] * 2)
        self.assertEqual(replies, [payment.pk, payment.pk])
        self.assertEqual(Debt.objects.filter(rental=self.rental).count(), 1)
        self.assertEqual(Debt.objects.get(rental=self.rental).status, 'open')

    def test_parallel_success_settles_once_with_one_timestamp(self):
        debt = self.open_debt()
        payment = self.settle(debt, status='pending')
        result = PaymentResult('succeeded', payment.external_id)
        replies = race([lambda: record_payment_result(payment_id=payment.pk, result=result).resolved_at] * 2)
        self.assertEqual(replies[0], replies[1])
        debt.refresh_from_db()
        self.assertEqual(debt.status, 'paid')
        self.assertEqual(debt.settled_at, replies[0])

    def test_contradictory_final_results_cannot_overwrite_terminal_state(self):
        debt = self.open_debt()
        payment = self.settle(debt, status='pending')
        results = [PaymentResult('failed', payment.external_id, failure_code='declined'),
                   PaymentResult('succeeded', payment.external_id)]
        outcomes = race([lambda: record_payment_result(payment_id=payment.pk, result=results[0]).status,
                         lambda: record_payment_result(payment_id=payment.pk, result=results[1]).status])
        self.assertEqual(outcomes.count('conflict'), 1)
        payment.refresh_from_db()
        debt.refresh_from_db()
        self.assertEqual(debt.status, 'paid' if payment.status == 'succeeded' else 'open')
        self.assertIn(payment.status, ('succeeded', 'failed'))

    def test_delayed_success_and_new_settlement_request_do_not_dispatch(self):
        debt = self.open_debt()
        payment = self.settle(debt, status='pending')
        final = PaymentResult('succeeded', payment.external_id)
        with patch('apps.payments.services.get_payment_adapter') as factory:
            outcomes = race([
                lambda: record_payment_result(payment_id=payment.pk, result=final).pk,
                lambda: self.settle(debt, key='new-after-unknown').pk,
            ])
        factory.assert_not_called()
        self.assertIn(outcomes[1], ('conflict', payment.pk))
        self.assertEqual(Debt.objects.get(pk=debt.pk).status, 'paid')


class DebtIssuanceConcurrencyTests(ReturnFixtures, TransactionTestCase):
    def test_full_settlement_racing_issue_uses_existing_customer_gate(self):
        with patch('apps.rentals.returns.initial_payment'):
            prior, _, _ = self.finish()
        booking = create_reservation(customer_account_id=self.customer.pk,
            product_id=self.product.pk, pickup_point_id=self.point.pk, request_id=uuid4())
        with override_settings(DEBUG=True, PAYMENT_ADAPTER='test', PAYMENT_TEST_SCENARIO='failed'):
            create_payment_attempt(rental_id=prior.pk, idempotency_key='initial-decline')
        debt = Debt.objects.get(rental=prior)
        assignment = booking.assignments.get()
        record_pre_issue(actor_account_id=self.actor.pk, reservation_id=booking.pk,
            expected_assignment_id=assignment.pk, condition_ok=True, completeness_ok=True)
        adapter = Mock()
        adapter.charge.return_value = PaymentResult('succeeded', 'settlement-operation')
        with patch('apps.payments.services.get_payment_adapter', return_value=adapter):
            outcomes = race([
                lambda: settle_debt(customer_account_id=self.customer.pk, debt_id=debt.pk,
                                    idempotency_key='settle-gate').status,
                lambda: start_rental(actor_account_id=self.actor.pk, reservation_id=booking.pk,
                                     expected_assignment_id=assignment.pk)[1],
            ])
        self.assertEqual(outcomes[0], 'succeeded')
        self.assertIn(outcomes[1], ('conflict', True))
        adapter.charge.assert_called_once()
        self.assertEqual(Debt.objects.get(pk=debt.pk).status, 'paid')
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.is_active)
