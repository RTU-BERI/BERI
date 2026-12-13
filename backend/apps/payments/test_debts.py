"""S3-P4: full debt settlement through the existing sandbox payment service."""

from decimal import Decimal
from unittest.mock import Mock, patch
from uuid import uuid4

from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import Account
from apps.rentals.models import Rental
from apps.rentals.issuance import start_rental
from apps.rentals.services import record_pre_issue
from apps.rentals.test_return import ReturnFixtures
from apps.rentals.test_support import FixtureMixin as RentalHistoryFixtures
from apps.reservations.services import ReservationConflict, create_reservation
from .adapters import PaymentAdapterError, PaymentResult
from .financial_test_support import FinancialFixtureMixin
from .models import Debt, Payment
from .services import (
    PaymentServiceError, create_payment_attempt, record_payment_result, settle_debt,
)


class DebtFixtures(FinancialFixtureMixin):
    def attempt(self, key='attempt', status='failed', rental=None):
        rental = self.rental if rental is None else rental
        with override_settings(DEBUG=True, PAYMENT_ADAPTER='test', PAYMENT_TEST_SCENARIO=status):
            return create_payment_attempt(rental_id=rental.pk, idempotency_key=key)

    def open_debt(self):
        self.attempt('initial-decline')
        return Debt.objects.get(rental=self.rental)

    def settle(self, debt, key='repayment', status='succeeded', customer=None):
        with override_settings(DEBUG=True, PAYMENT_ADAPTER='test', PAYMENT_TEST_SCENARIO=status):
            return settle_debt(customer_account_id=self.customer.pk if customer is None else customer.pk,
                               debt_id=debt.pk, idempotency_key=key)


class DebtServiceTests(DebtFixtures, TestCase):
    def test_final_failed_attempt_opens_one_exact_full_debt(self):
        payment = self.attempt()
        debt = Debt.objects.get(rental=self.rental)
        self.assertEqual(debt.amount, self.rental.final_amount)
        self.assertEqual(debt.status, 'open')
        self.assertIsNone(debt.settled_at)
        self.assertEqual(debt.created_at, payment.resolved_at)

    def test_failed_result_and_key_replay_do_not_duplicate_debt(self):
        payment = self.attempt()
        before = self.snapshot()
        replay = self.attempt()
        self.assertEqual(replay.pk, payment.pk)
        record_payment_result(payment_id=payment.pk, result=PaymentResult(
            status='failed', external_id=payment.external_id,
            failure_code=payment.failure_code, failure_message=payment.failure_message))
        self.assertEqual(self.snapshot(), before)

    def test_second_final_decline_keeps_original_debt_and_creation_time(self):
        debt = self.open_debt()
        self.attempt('declined-again')
        same = Debt.objects.get(rental=self.rental)
        self.assertEqual(same.pk, debt.pk)
        self.assertEqual(same.created_at, debt.created_at)
        self.assertEqual(same.amount, debt.amount)
        self.assertEqual(same.status, 'open')

    def test_initial_pending_and_success_do_not_create_debt(self):
        for status in ('pending', 'succeeded'):
            rental = self.make_completed_rental()
            payment = self.attempt('first-' + status, status, rental)
            self.assertEqual(payment.status, status)
            self.assertFalse(Debt.objects.filter(rental=rental).exists())

    def test_disabled_adapter_does_not_reserve_an_attempt_or_open_debt(self):
        with override_settings(PAYMENT_ADAPTER='disabled'), self.assertRaises(PaymentServiceError):
            create_payment_attempt(rental_id=self.rental.pk, idempotency_key='disabled')
        self.assertFalse(Payment.objects.exists())
        self.assertFalse(Debt.objects.exists())

    def test_pending_replay_never_calls_adapter_even_if_configuration_disabled(self):
        payment = self.attempt('pending', 'pending')
        with patch('apps.payments.services.get_payment_adapter') as factory:
            replay = create_payment_attempt(rental_id=self.rental.pk, idempotency_key='pending')
        factory.assert_not_called()
        self.assertEqual(replay.pk, payment.pk)
        self.assertEqual(replay.status, 'pending')
        self.assertFalse(Debt.objects.exists())

    def test_different_key_is_blocked_while_existing_attempt_pending(self):
        self.attempt('pending', 'pending')
        with patch('apps.payments.services.get_payment_adapter') as factory:
            with self.assertRaises(PaymentServiceError):
                create_payment_attempt(rental_id=self.rental.pk, idempotency_key='new')
        factory.assert_not_called()
        self.assertEqual(Payment.objects.count(), 1)

    def test_unknown_adapter_error_keeps_pending_and_no_debt(self):
        adapter = Mock()
        adapter.charge.side_effect = TimeoutError('Synthetic unknown result')
        with patch('apps.payments.services.get_payment_adapter', return_value=adapter):
            with self.assertRaises(TimeoutError):
                create_payment_attempt(rental_id=self.rental.pk, idempotency_key='timeout')
        self.assertEqual(Payment.objects.get().status, 'pending')
        self.assertFalse(Debt.objects.exists())

    def test_trusted_delayed_failed_result_creates_debt_without_charge(self):
        payment = self.attempt('pending', 'pending')
        with patch('apps.payments.services.get_payment_adapter') as factory:
            record_payment_result(payment_id=payment.pk, result=PaymentResult(
                status='failed', external_id=payment.external_id, failure_code='declined'))
        factory.assert_not_called()
        self.assertEqual(Debt.objects.get(rental=self.rental).status, 'open')

    def test_full_successful_repayment_sets_paid_once(self):
        debt = self.open_debt()
        payment = self.settle(debt)
        debt.refresh_from_db()
        self.assertEqual(payment.status, 'succeeded')
        self.assertEqual(payment.amount, debt.amount)
        self.assertEqual(debt.status, 'paid')
        self.assertEqual(debt.settled_at, payment.resolved_at)
        before = self.snapshot()
        with patch('apps.payments.services.get_payment_adapter') as factory:
            self.assertEqual(self.settle(debt).pk, payment.pk)
            self.assertEqual(self.settle(debt, 'fresh-unused-key').pk, payment.pk)
        factory.assert_not_called()
        self.assertEqual(self.snapshot(), before)

    def test_failed_repayment_keeps_debt_open_without_new_debt(self):
        debt = self.open_debt()
        payment = self.settle(debt, status='failed')
        debt.refresh_from_db()
        self.assertEqual(payment.status, 'failed')
        self.assertEqual(debt.status, 'open')
        self.assertIsNone(debt.settled_at)
        self.assertEqual(Debt.objects.count(), 1)

    def test_pending_repayment_keeps_debt_open_then_trusted_success_settles(self):
        debt = self.open_debt()
        payment = self.settle(debt, status='pending')
        debt.refresh_from_db()
        self.assertEqual(debt.status, 'open')
        before = self.snapshot()
        self.assertEqual(self.settle(debt).status, 'pending')
        self.assertEqual(self.snapshot(), before)
        record_payment_result(payment_id=payment.pk, result=PaymentResult(
            status='succeeded', external_id=payment.external_id))
        debt.refresh_from_db()
        self.assertEqual(debt.status, 'paid')
        self.assertIsNotNone(debt.settled_at)

    def test_historical_failed_replay_never_reopens_paid_debt(self):
        debt = self.open_debt()
        self.settle(debt)
        before = self.snapshot()
        self.attempt('initial-decline')
        self.assertEqual(self.snapshot(), before)

    def test_terminal_result_is_immutable_and_wrong_operation_is_rejected(self):
        payment = self.attempt(status='succeeded')
        before = self.snapshot()
        for result in [PaymentResult('pending', payment.external_id),
                       PaymentResult('failed', payment.external_id),
                       PaymentResult('succeeded', 'different-operation')]:
            with self.subTest(result=result), self.assertRaises(PaymentServiceError):
                record_payment_result(payment_id=payment.pk, result=result)
        self.assertEqual(self.snapshot(), before)

    def test_invalid_result_leaves_pending_without_creating_debt(self):
        payment = self.attempt(status='pending')
        for result in [None, PaymentResult('unknown', 'x'), PaymentResult('failed', ''),
                       PaymentResult('succeeded', payment.external_id, failure_code='forged')]:
            before = self.snapshot()
            with self.assertRaises(PaymentServiceError):
                record_payment_result(payment_id=payment.pk, result=result)
            self.assertEqual(self.snapshot(), before)

    def test_failure_in_debt_write_rolls_back_payment_resolution(self):
        payment = self.attempt(status='pending')
        before = self.snapshot()
        with patch('apps.payments.services.Debt.full_clean', side_effect=RuntimeError('Synthetic rollback')):
            with self.assertRaises(RuntimeError):
                record_payment_result(payment_id=payment.pk, result=PaymentResult(
                    status='failed', external_id=payment.external_id))
        self.assertEqual(self.snapshot(), before)

    def test_failure_in_settlement_write_keeps_payment_pending_and_debt_open(self):
        debt = self.open_debt()
        payment = self.settle(debt, status='pending')
        before = self.snapshot()
        with patch('apps.payments.services.Debt.full_clean', side_effect=RuntimeError('Synthetic rollback')):
            with self.assertRaises(RuntimeError):
                record_payment_result(payment_id=payment.pk, result=PaymentResult(
                    status='succeeded', external_id=payment.external_id))
        self.assertEqual(self.snapshot(), before)

    def test_foreign_inactive_or_employee_account_cannot_initiate_payment(self):
        debt = self.open_debt()
        for customer in (self.other_customer, self.actor):
            with self.assertRaises(PermissionDenied):
                self.settle(debt, customer=customer)
        self.customer.is_active = False
        self.customer.save()
        with self.assertRaises(PermissionDenied):
            self.settle(debt)
        self.assertEqual(Payment.objects.count(), 1)

    def test_result_is_still_recorded_after_account_deactivation(self):
        debt = self.open_debt()
        payment = self.settle(debt, status='pending')
        self.customer.is_active = False
        self.customer.save()
        record_payment_result(payment_id=payment.pk, result=PaymentResult(
            status='succeeded', external_id=payment.external_id))
        debt.refresh_from_db()
        self.assertEqual(debt.status, 'paid')
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.is_active)

    def test_debt_amount_mismatch_refuses_before_dispatch(self):
        debt = self.open_debt()
        self.raw_update(Debt, debt.pk, amount=Decimal('1.00'))
        before = self.snapshot()
        with patch('apps.payments.services.get_payment_adapter') as factory:
            with self.assertRaises(PaymentServiceError):
                self.settle(debt)
        factory.assert_not_called()
        self.assertEqual(self.snapshot(), before)

    def test_same_key_for_another_rental_cannot_charge(self):
        debt = self.open_debt()
        other = self.make_completed_rental()
        self.attempt('occupied-key', 'failed', other)
        with patch('apps.payments.services.get_payment_adapter') as factory:
            with self.assertRaises(PaymentServiceError):
                self.settle(debt, key='occupied-key')
        factory.assert_not_called()

    def test_zero_rental_has_no_positive_payment_or_debt(self):
        rental = self.make_completed_rental(amount='0.00')
        with self.assertRaises(PaymentServiceError):
            self.attempt('zero', rental=rental)
        self.assertFalse(Payment.objects.filter(rental=rental).exists())
        self.assertFalse(Debt.objects.filter(rental=rental).exists())

    def test_provider_details_and_idempotency_key_are_not_in_django_sql_debug(self):
        from .test_financial_security import forced_debug
        secret = 'Synthetic-Private-Operation-And-Key-Only-For-Test'
        adapter = Mock()
        adapter.charge.return_value = PaymentResult(
            status='failed', external_id=secret, failure_code=secret, failure_message=secret)
        with forced_debug() as records, patch(
            'apps.payments.services.get_payment_adapter', return_value=adapter,
        ):
            create_payment_attempt(rental_id=self.rental.pk, idempotency_key=secret)
        payload = str([(r.getMessage(), r.args) for r in records]) + str(list(connection.queries_log))
        self.assertNotIn(secret, payload)

    def test_settlement_does_not_change_account_role_status_or_active_flag(self):
        debt = self.open_debt()
        before = list(Account.objects.filter(pk=self.customer.pk).values())
        self.settle(debt)
        self.assertEqual(list(Account.objects.filter(pk=self.customer.pk).values()), before)


class DebtAPITests(DebtFixtures, TestCase):
    def setUp(self):
        super().setUp()
        self.debt = self.open_debt()
        self.api = APIClient()
        self.api.force_authenticate(self.customer)
        self.url = reverse('debt-settle', args=[self.debt.pk])

    def post(self, key='settle', status='succeeded', **extra):
        with override_settings(DEBUG=True, PAYMENT_ADAPTER='test', PAYMENT_TEST_SCENARIO=status):
            return self.api.post(self.url, {'idempotency_key':key, **extra}, format='json')

    def test_owned_list_detail_and_full_successful_payment(self):
        listing = self.api.get(reverse('debt-list'))
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(len(listing.data), 1)
        self.assertEqual(listing.data[0]['amount'], '12.00')
        self.assertEqual(listing.data[0]['payment_status'], 'failed')
        self.assertEqual(self.api.get(reverse('debt-detail', args=[self.debt.pk])).status_code, 200)
        result = self.post()
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data['debt']['status'], 'paid')
        self.assertEqual(result.data['payment']['amount'], '12.00')
        self.assertNotIn('external_id', str(result.data))
        self.assertNotIn(self.payment_method.external_id, str(result.data))
        self.assertNotIn('failure_message', str(result.data))
        self.assertNotIn('idempotency_key', str(result.data))

    def test_foreign_debt_is_hidden_and_list_is_empty(self):
        self.api.force_authenticate(self.other_customer)
        self.assertEqual(self.api.get(reverse('debt-list')).data, [])
        self.assertEqual(self.api.get(reverse('debt-detail', args=[self.debt.pk])).status_code, 404)
        self.assertEqual(self.post().status_code, 404)
        self.assertEqual(Payment.objects.count(), 1)

    def test_anonymous_employee_and_staff_cannot_pay_as_owner(self):
        self.actor.is_staff = self.actor.is_superuser = True
        self.actor.save()
        for account in (None, self.actor):
            self.api.force_authenticate(account)
            self.assertEqual(self.post().status_code, 403)

    def test_fresh_inactive_account_is_denied(self):
        Account.objects.filter(pk=self.customer.pk).update(is_active=False)
        self.assertEqual(self.post().status_code, 403)

    def test_partial_amount_status_and_payment_method_injection_are_rejected(self):
        for extra in ({'amount':'1.00'}, {'amount':'12.00'}, {'status':'paid'},
                      {'customer_id':str(self.customer.pk)}, {'payment_method_id':str(self.payment_method.pk)},
                      {'result':'succeeded'}, {'settled_at':'2026-12-01'}):
            with self.subTest(extra=extra):
                response = self.api.post(
                    self.url, {'idempotency_key': 'settle', **extra}, format='json',
                )
                self.assertEqual(response.status_code, 400)
        self.assertEqual(Payment.objects.count(), 1)

    def test_bad_idempotency_key_is_400_without_attempt(self):
        for key in ('', '  ', 'x'*256):
            self.assertEqual(self.post(key).status_code, 400)
        self.assertEqual(Payment.objects.count(), 1)

    def test_pending_is_202_and_repeat_does_not_retry_charge(self):
        result = self.post(status='pending')
        self.assertEqual(result.status_code, 202)
        self.assertEqual(result.data['debt']['status'], 'open')
        with patch('apps.payments.services.get_payment_adapter') as factory:
            self.assertEqual(self.post().status_code, 202)
        factory.assert_not_called()
        self.assertEqual(self.post('other-key').status_code, 409)

    def test_failed_payment_returns_open_debt_and_can_retry_new_key(self):
        self.assertEqual(self.post(status='failed').data['debt']['status'], 'open')
        self.assertEqual(self.post('retry').data['debt']['status'], 'paid')

    def test_unknown_adapter_result_503_has_no_internal_details(self):
        adapter = Mock()
        adapter.charge.side_effect = TimeoutError('Synthetic private adapter detail')
        with patch('apps.payments.services.get_payment_adapter', return_value=adapter):
            result = self.post()
        self.assertEqual(result.status_code, 503)
        self.assertNotIn('private', str(result.data))
        self.assertEqual(self.api.get(reverse('debt-detail', args=[self.debt.pk])).data['payment_status'], 'pending')
        self.debt.refresh_from_db()
        self.assertEqual(self.debt.status, 'open')

    def test_real_session_csrf_is_required_and_valid_csrf_can_settle(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.customer)
        self.assertEqual(client.post(self.url, {'idempotency_key':'csrf'}, format='json').status_code, 403)
        csrf = client.get('/api/auth/csrf/')
        token = client.cookies['csrftoken'].value
        with override_settings(DEBUG=True, PAYMENT_ADAPTER='test'):
            response = client.post(self.url, {'idempotency_key':'csrf'}, format='json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200, response.data)

    def test_response_reloads_stale_pending_attempt_with_same_debt_snapshot(self):
        pending = self.settle(self.debt, key='late-result', status='pending')
        def finalized(**kwargs):
            record_payment_result(payment_id=pending.pk, result=PaymentResult(
                status='succeeded', external_id=pending.external_id))
            return pending
        with patch('apps.payments.views.settle_debt', side_effect=finalized):
            response = self.post('late-result')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['payment']['status'], 'succeeded')
        self.assertEqual(response.data['debt']['status'], 'paid')
        self.assertEqual(response.data['debt']['payment_status'], 'succeeded')

    def test_no_public_result_or_debt_update_endpoint(self):
        for method in ('put', 'patch', 'delete'):
            self.assertEqual(getattr(self.api, method)(reverse('debt-detail', args=[self.debt.pk]), {'status':'paid'}, format='json').status_code, 405)
        self.assertEqual(self.api.post(reverse('debt-list'), {}, format='json').status_code, 405)
        self.assertEqual(self.api.post('/api/payments/results/', {}, format='json').status_code, 404)

    def test_get_is_read_only_and_missing_uuid_is_404(self):
        before = self.snapshot()
        self.api.get(reverse('debt-list'))
        self.api.get(reverse('debt-detail', args=[self.debt.pk]))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.api.get(reverse('debt-detail', args=[uuid4()])).status_code, 404)


class DebtRentalIntegrationTests(ReturnFixtures, TestCase):
    def create_failed_debt(self, rental, key):
        with override_settings(DEBUG=True, PAYMENT_ADAPTER='test', PAYMENT_TEST_SCENARIO='failed'):
            create_payment_attempt(rental_id=rental.pk, idempotency_key=key)
        return Debt.objects.get(rental=rental)

    def test_open_debt_blocks_new_issue_and_full_settlement_removes_gate(self):
        returned, _, _ = self.finish()
        booking = create_reservation(customer_account_id=self.customer.pk,
            product_id=self.product.pk, pickup_point_id=self.point.pk, request_id=uuid4())
        debt = self.create_failed_debt(returned, 'return-failed')
        assignment = booking.assignments.get()
        record_pre_issue(actor_account_id=self.actor.pk, reservation_id=booking.pk,
            expected_assignment_id=assignment.pk, condition_ok=True, completeness_ok=True)
        args = dict(actor_account_id=self.actor.pk, reservation_id=booking.pk, expected_assignment_id=assignment.pk)
        with self.assertRaises(ReservationConflict):
            start_rental(**args)
        with override_settings(DEBUG=True, PAYMENT_ADAPTER='test', PAYMENT_TEST_SCENARIO='succeeded'):
            settle_debt(customer_account_id=self.customer.pk, debt_id=debt.pk, idempotency_key='pay-debt')
        rental, created = start_rental(**args)
        self.assertTrue(created)
        self.assertEqual(rental.status, 'active')
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.is_active)

    def test_open_debt_blocks_new_booking_until_settled_and_preserves_retry(self):
        returned, _, _ = self.finish()
        client = APIClient()
        client.force_authenticate(user=self.customer)
        payload = {
            "product_id": self.product.pk,
            "pickup_point_id": self.point.pk,
            "request_id": str(self.booking.pk),
        }
        debt = self.create_failed_debt(returned, "failed-before-booking")

        replay = client.post("/api/reservations/", payload, format="json")
        self.assertEqual(replay.status_code, 201, replay.data)
        self.assertEqual(replay.data["id"], str(self.booking.pk))
        self.assertEqual(replay.data["status"], "fulfilled")

        payload["request_id"] = str(uuid4())
        before = self.snapshot()
        blocked = client.post("/api/reservations/", payload, format="json")
        self.assertEqual(blocked.status_code, 409, blocked.data)
        self.assertEqual(blocked.data["error"]["code"], "open_debt")
        self.assertEqual(self.snapshot(), before)

        with override_settings(DEBUG=True, PAYMENT_ADAPTER="test", PAYMENT_TEST_SCENARIO="succeeded"):
            settle_debt(customer_account_id=self.customer.pk, debt_id=debt.pk, idempotency_key="settle-before-booking")

        created = client.post("/api/reservations/", payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data["id"], payload["request_id"])

    def test_prior_open_debt_does_not_block_return_of_already_active_rental(self):
        item = self.make_item()
        booking = self.make_reservation(item=item)
        prior = RentalHistoryFixtures.make_rental(
            self, reservation=booking, method=self.method, status='completed', final_amount=Decimal('5.00'))
        debt = self.create_failed_debt(prior, 'prior-failed')
        returned, _, created = self.finish()
        self.assertTrue(created)
        self.assertEqual(returned.status, 'completed')
        debt.refresh_from_db()
        self.assertEqual(debt.status, 'open')
