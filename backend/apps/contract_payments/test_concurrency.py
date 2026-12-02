"""Independent PostgreSQL connections exercise the shared P1/P2 lock protocol."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier, Event, Lock
from unittest.mock import patch
from uuid import uuid4

from django.db import close_old_connections, connection
from django.db.utils import NotSupportedError
from django.test import TransactionTestCase, override_settings

from apps.contracts import services as contracts
from apps.contracts.test_lifecycle import ContractFixtures
from apps.payments.adapters import TestPaymentAdapter
from apps.reservations.services import ReservationConflict, expire_reservation
from apps.rentals.returns import complete_return

from . import services
from .models import ContractPayment, RentalExtension
from .test_services import PaymentFixtures, synthetic_result


@override_settings(DEBUG=True, PAYMENT_ADAPTER="test", PAYMENT_TEST_SCENARIO="pending")
class ContractPaymentConcurrencyTests(PaymentFixtures, TransactionTestCase):
    def race(self, *actions):
        barrier = Barrier(len(actions), timeout=15)

        def run(action):
            close_old_connections()
            try:
                barrier.wait()
                return action()
            except (services.ContractPaymentError, contracts.ContractError) as error:
                return error.code
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=len(actions)) as pool:
            futures = [pool.submit(run, action) for action in actions]
            return [future.result(timeout=30) for future in futures]

    def counted_adapter(self):
        calls, guard = [], Lock()
        original = TestPaymentAdapter.charge

        def charge(adapter, **arguments):
            self.assertFalse(connection.in_atomic_block)
            with guard:
                calls.append(arguments["operation_id"])
            return original(adapter, **arguments)

        return calls, charge

    def test_simultaneous_initial_same_key_dispatches_once(self):
        self.assertEqual(connection.vendor, "postgresql")
        key = uuid4()
        calls, charge = self.counted_adapter()
        with patch.object(TestPaymentAdapter, "charge", autospec=True, side_effect=charge):
            outcomes = self.race(lambda: self.pay(key=key).pk, lambda: self.pay(key=key).pk)
        self.assertEqual(outcomes[0], outcomes[1])
        self.assertEqual(len(calls), 1)
        self.assertEqual(ContractPayment.objects.count(), 1)
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.status, "payment_pending")

    def test_simultaneous_initial_different_keys_creates_one_pending(self):
        calls, charge = self.counted_adapter()
        with patch.object(TestPaymentAdapter, "charge", autospec=True, side_effect=charge):
            outcomes = self.race(lambda: self.pay().status, lambda: self.pay().status)
        self.assertCountEqual(outcomes, ["pending", "payment_pending"])
        self.assertEqual((len(calls), ContractPayment.objects.count()), (1, 1))

    def test_simultaneous_extension_same_key_reserves_and_dispatches_once(self):
        contract = self.active_contract()
        key = uuid4()
        calls, charge = self.counted_adapter()
        with patch.object(TestPaymentAdapter, "charge", autospec=True, side_effect=charge):
            outcomes = self.race(lambda: self.extend(contract, key=key).pk,
                                 lambda: self.extend(contract, key=key).pk)
        self.assertEqual(outcomes[0], outcomes[1])
        self.assertEqual((len(calls), ContractPayment.objects.count(), RentalExtension.objects.count()), (1, 1, 1))
        contract.refresh_from_db()
        self.assertEqual(contract.total_paid_amount, contract.initial_amount)

    def test_simultaneous_extension_different_keys_same_deadline_has_one_pending(self):
        contract = self.active_contract()
        old_end = contract.current_end_at
        calls, charge = self.counted_adapter()
        with patch.object(TestPaymentAdapter, "charge", autospec=True, side_effect=charge):
            outcomes = self.race(lambda: self.extend(contract).status, lambda: self.extend(contract).status)
        self.assertCountEqual(outcomes, ["pending", "payment_pending"])
        self.assertEqual((len(calls), ContractPayment.objects.count(), RentalExtension.objects.count()), (1, 1, 1))
        contract.refresh_from_db()
        self.assertEqual((contract.current_end_at, contract.total_paid_amount), (old_end, contract.initial_amount))

    def test_simultaneous_finalizers_apply_extension_and_total_exactly_once(self):
        contract = self.active_contract()
        payment = self.extend(contract)
        old_end = contract.current_end_at
        result = synthetic_result(payment)

        def finalize():
            return services.record_contract_payment_result(payment_id=payment.pk, result=result).status

        with patch.object(TestPaymentAdapter, "charge") as charge:
            outcomes = self.race(finalize, finalize)
        charge.assert_not_called()
        self.assertEqual(outcomes, ["succeeded", "succeeded"])
        contract.refresh_from_db()
        self.assertEqual(contract.current_end_at, old_end + timedelta(days=30))
        self.assertEqual(contract.total_paid_amount, 2 * contract.initial_amount)
        self.assertEqual(contract.transitions.filter(event="extension_applied").count(), 1)
        self.assertEqual(RentalExtension.objects.filter(status="succeeded").count(), 1)

    def test_finalization_racing_client_replay_never_dispatches_again(self):
        contract = self.active_contract()
        payment = self.extend(contract)
        result = synthetic_result(payment)
        with patch.object(TestPaymentAdapter, "charge") as charge:
            outcomes = self.race(
                lambda: services.record_contract_payment_result(payment_id=payment.pk, result=result).status,
                lambda: self.extend(contract, key=payment.idempotency_key).status,
            )
        charge.assert_not_called()
        self.assertEqual(outcomes[0], "succeeded")
        self.assertIn(outcomes[1], {"pending", "succeeded"})
        contract.refresh_from_db()
        self.assertEqual(contract.total_paid_amount, 2 * contract.initial_amount)
        self.assertEqual(ContractPayment.objects.count(), 1)

    def test_committed_initial_reservation_blocks_expiry_and_cancel_during_charge(self):
        entered, finish = Event(), Event()
        original = TestPaymentAdapter.charge

        def charge(adapter, **arguments):
            self.assertFalse(connection.in_atomic_block)
            entered.set()
            self.assertTrue(finish.wait(timeout=15), "test did not release adapter")
            return original(adapter, **arguments)

        def worker():
            close_old_connections()
            try:
                return self.pay().status
            finally:
                connection.close()

        with patch.object(TestPaymentAdapter, "charge", autospec=True, side_effect=charge), \
                ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(worker)
            try:
                self.assertTrue(entered.wait(timeout=15), "adapter did not receive committed operation")
                later = self.contract.reservation.expires_at + timedelta(seconds=1)
                with patch("django.utils.timezone.now", return_value=later):
                    self.assertFalse(expire_reservation(self.contract.reservation_id))
                    self.assert_code("payment_pending", lambda: contracts.cancel_contract(
                        customer_id=self.customer.pk, contract_id=self.contract.pk))
                self.item.refresh_from_db()
                self.assertEqual(self.item.status, "reserved")
            finally:
                finish.set()
            self.assertEqual(future.result(timeout=20), "pending")
        self.assertEqual(ContractPayment.objects.count(), 1)

    def test_extension_and_real_return_are_mutually_exclusive(self):
        contract = self.active_contract()
        ContractFixtures.grant_employee(self, self.actor)

        def extend():
            return self.extend(contract).status

        def finish():
            try:
                complete_return(actor_account_id=self.actor.pk, rental_id=contract.rental_id,
                                condition_ok=True, completeness_ok=True)
                return "returned"
            except ReservationConflict:
                return "return_blocked"

        extension, returned = self.race(extend, finish)
        contract.refresh_from_db()
        if extension == "pending":
            self.assertEqual((returned, contract.status), ("return_blocked", "active"))
            self.assertEqual(ContractPayment.objects.count(), 1)
        else:
            self.assertEqual((extension, returned, contract.status), ("invalid_state", "returned", "completed"))
            self.assertFalse(ContractPayment.objects.exists())
        self.assertEqual(contract.total_paid_amount, contract.initial_amount)

    def test_pinned_method_public_writer_cannot_deactivate_during_finalization(self):
        contract = self.active_contract()
        payment = self.extend(contract)

        def deactivate():
            method = contract.payment_method
            method.status = "inactive"
            try:
                method.save(update_fields=("status",))
            except NotSupportedError:
                return "writer_closed"
            return "unexpected_write"

        outcomes = self.race(lambda: services.record_contract_payment_result(
            payment_id=payment.pk, result=synthetic_result(payment)).status, deactivate)
        self.assertEqual(outcomes, ["succeeded", "writer_closed"])
        contract.refresh_from_db()
        self.assertEqual(contract.payment_method.status, "active")
        self.assertEqual(contract.total_paid_amount, 2 * contract.initial_amount)
