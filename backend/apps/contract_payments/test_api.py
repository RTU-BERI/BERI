"""HTTP contract/security tests using real P1 transitions and disposable PostgreSQL."""

from datetime import timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

from django.db import connection
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from apps.academic_test_support import AcademicFixtures
from apps.payments.adapters import TestPaymentAdapter

from .models import ContractPayment, RentalExtension
from . import services


PAYMENT_FIELDS = {
    "id", "contract_id", "extension_id", "purpose", "amount", "currency",
    "status", "created_at", "resolved_at", "extension", "contract_status", "current_end_at",
}
EXTENSION_FIELDS = {
    "id", "contract_id", "old_end_at", "new_end_at", "duration_days", "amount",
    "currency", "status", "created_at", "resolved_at", "applied_at",
}


@override_settings(DEBUG=True, PAYMENT_ADAPTER="test", PAYMENT_TEST_SCENARIO="succeeded")
class ContractPaymentAPITests(AcademicFixtures, TransactionTestCase):
    def setUp(self):
        super().setUp()
        with connection.cursor() as cursor:
            cursor.execute("UPDATE payment_method SET verification_status='confirmed', is_default=TRUE WHERE id=%s",
                           [self.method.pk])
        self.api = APIClient()
        self.api.force_login(self.customer)

    def path(self, operation, contract=None):
        return f"/api/contracts/{(contract or self.contract).pk}/{operation}/"

    def pay(self, **overrides):
        return self.api.post(self.path("pay"), {"idempotency_key": str(uuid4()), **overrides}, format="json")

    def active_contract(self):
        self.contract = self.make_contract(status="active", reservation=self.make_reservation(item=self.make_item()))
        return self.contract

    def extend(self, **overrides):
        return self.api.post(self.path("extensions"), {
            "idempotency_key": str(uuid4()),
            "expected_current_end_at": self.contract.current_end_at.isoformat(),
            **overrides,
        }, format="json")

    def assert_payment_dto(self, value, *, extension=False):
        self.assertEqual(set(value), PAYMENT_FIELDS)
        self.assertEqual(str(UUID(value["id"])), value["id"])
        self.assertEqual(value["amount"], format(self.contract.initial_amount, ".2f"))
        self.assertEqual(value["currency"], "RUB")
        for field in ("created_at", "current_end_at"):
            self.assertTrue(value[field].endswith("Z"))
        if value["status"] == "pending":
            self.assertIsNone(value["resolved_at"])
        else:
            self.assertTrue(value["resolved_at"].endswith("Z"))
        if extension:
            self.assertEqual(set(value["extension"]), EXTENSION_FIELDS)
            self.assertEqual(value["extension"]["id"], value["extension_id"])
        else:
            self.assertIsNone(value["extension_id"])
            self.assertIsNone(value["extension"])

    def test_initial_success_and_replay_return_safe_dto_without_another_charge(self):
        key = str(uuid4())
        adapter = TestPaymentAdapter("succeeded")
        with patch("apps.contract_payments.services.get_payment_adapter", return_value=adapter), \
                patch.object(adapter, "charge", wraps=adapter.charge) as charge:
            first = self.pay(idempotency_key=key)
            replay = self.pay(idempotency_key=key)
        self.assertEqual((first.status_code, replay.status_code), (200, 200))
        self.assertEqual(first.json()["id"], replay.json()["id"])
        self.assertEqual(charge.call_count, 1)
        self.assert_payment_dto(first.json())
        self.assertEqual(first.json()["contract_status"], "paid")
        self.assertEqual(first["Cache-Control"], "private, no-store")
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.total_paid_amount, self.contract.initial_amount)

    @override_settings(PAYMENT_TEST_SCENARIO="failed")
    def test_failed_initial_is_http_200_and_does_not_authorize_issuance(self):
        result = self.pay()
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["status"], "failed")
        self.assertEqual(result.json()["contract_status"], "awaiting_payment")
        self.assert_payment_dto(result.json())

    @override_settings(PAYMENT_TEST_SCENARIO="pending")
    def test_pending_recoverable_from_history_and_new_key_conflicts(self):
        result = self.pay()
        self.assertEqual(result.status_code, 202)
        self.assertEqual(result.json()["status"], "pending")
        self.assertEqual(result.json()["contract_status"], "payment_pending")
        self.assert_payment_dto(result.json())
        history = self.api.get(self.path("payments"))
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.json(), [result.json()])
        blocked = self.pay()
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()["code"], "payment_pending")

    def test_quote_has_exact_shape_and_creates_no_financial_records(self):
        self.active_contract()
        result = self.api.get(self.path("extension-quote"))
        self.assertEqual(result.status_code, 200)
        quote = result.json()
        self.assertEqual(set(quote), {"contract_id", "expected_current_end_at", "new_end_at",
                                     "duration_days", "amount", "currency"})
        self.assertEqual(quote["duration_days"], self.contract.original_duration_days)
        self.assertEqual(quote["amount"], format(self.contract.initial_amount, ".2f"))
        self.assertTrue(quote["expected_current_end_at"].endswith("Z"))
        self.assertTrue(quote["new_end_at"].endswith("Z"))
        self.assertEqual(ContractPayment.objects.count(), 0)
        self.assertEqual(RentalExtension.objects.count(), 0)

    def test_extension_success_returns_nested_dto_and_history(self):
        self.active_contract()
        old_end = self.contract.current_end_at
        result = self.extend()
        self.assertEqual(result.status_code, 200)
        self.assert_payment_dto(result.json(), extension=True)
        self.assertEqual(result.json()["status"], "succeeded")
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.current_end_at, old_end + timedelta(days=self.contract.original_duration_days))
        extensions = self.api.get(self.path("extensions"))
        self.assertEqual(extensions.status_code, 200)
        self.assertEqual(extensions.json(), [result.json()["extension"]])
        self.assertEqual(self.api.get(self.path("payments")).json(), [result.json()])

    @override_settings(PAYMENT_TEST_SCENARIO="pending")
    def test_pending_extension_retains_current_end_and_nullable_dates(self):
        self.active_contract()
        old_end = self.contract.current_end_at
        result = self.extend()
        self.assertEqual(result.status_code, 202)
        self.assertEqual(result.json()["contract_status"], "active")
        self.assertIsNone(result.json()["extension"]["resolved_at"])
        self.assertIsNone(result.json()["extension"]["applied_at"])
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.current_end_at, old_end)

    def test_stale_quote_and_incompatible_replay_are_http_409(self):
        self.active_contract()
        stale = self.extend(expected_current_end_at=(self.contract.current_end_at-timedelta(seconds=1)).isoformat())
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["code"], "stale_quote")
        key = str(uuid4())
        self.assertEqual(self.extend(idempotency_key=key).status_code, 200)
        self.contract.refresh_from_db()
        conflict = self.extend(idempotency_key=key)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["code"], "idempotency_conflict")

    def test_malformed_and_missing_input_are_http_400_without_records(self):
        for body in ({}, {"idempotency_key": "invalid"}, {"idempotency_key": None}):
            with self.subTest(body=body):
                result = self.api.post(self.path("pay"), body, format="json")
                self.assertEqual(result.status_code, 400)
                self.assertEqual(result.json()["code"], "invalid_input")
        self.active_contract()
        for value in ("invalid", None, "2027-01-01"):
            with self.subTest(value=value):
                result = self.extend(expected_current_end_at=value)
                self.assertEqual(result.status_code, 400)
        self.assertFalse(ContractPayment.objects.exists())

    def test_client_cannot_inject_financial_or_ownership_fields(self):
        for field, value in {
            "amount": "1.00", "status": "succeeded", "external_id": "test-forged",
            "failure_code": "forged", "customer_id": str(self.other_customer.pk),
            "payment_method_id": str(self.method.pk), "new_end_at": self.contract.current_end_at.isoformat(),
        }.items():
            with self.subTest(field=field):
                response = self.pay(**{field: value})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["code"], "invalid_input")
        self.active_contract()
        self.assertEqual(self.extend(amount="1.00").status_code, 400)
        self.assertFalse(ContractPayment.objects.exists())

    def test_anonymous_employee_and_inactive_customer_have_no_access(self):
        cases = [(None, False), (self.actor, False), (self.customer, True)]
        for account, deactivate in cases:
            with self.subTest(account=account, deactivate=deactivate):
                client = APIClient()
                if account is not None:
                    client.force_login(account)
                if deactivate:
                    account.is_active = False
                    account.save(update_fields=("is_active",))
                for verb, operation in (("get", "extension-quote"), ("get", "extensions"),
                                        ("get", "payments"), ("post", "pay"), ("post", "extensions")):
                    request = getattr(client, verb)
                    response = request(self.path(operation), {"idempotency_key": str(uuid4())}, format="json")
                    self.assertEqual(response.status_code, 403)
        self.assertFalse(ContractPayment.objects.exists())

    def test_foreign_and_missing_contract_are_404_for_all_five_operations(self):
        self.active_contract()
        foreign = self.make_contract(customer=self.other_customer,
            reservation=self.make_reservation(customer=self.other_customer, item=self.make_item()))
        for contract_id in (foreign.pk, uuid4()):
            for verb, operation in (("get", "extension-quote"), ("get", "extensions"),
                                    ("get", "payments"), ("post", "pay"), ("post", "extensions")):
                with self.subTest(contract_id=contract_id, operation=operation, verb=verb):
                    response = getattr(self.api, verb)(f"/api/contracts/{contract_id}/{operation}/", {
                        "idempotency_key": str(uuid4()),
                        "expected_current_end_at": self.contract.current_end_at.isoformat(),
                    } if operation == "extensions" and verb == "post" else
                        ({"idempotency_key": str(uuid4())} if verb == "post" else {}), format="json")
                    self.assertEqual(response.status_code, 404)
                    self.assertEqual(response.json()["code"], "not_found")

    def test_csrf_required_for_both_mutations_and_real_session_can_pay(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.customer)
        self.assertEqual(client.post(self.path("pay"), {"idempotency_key": str(uuid4())}, format="json").status_code, 403)
        self.assertEqual(client.post(self.path("extensions"), {
            "idempotency_key": str(uuid4()), "expected_current_end_at": self.contract.current_end_at.isoformat(),
        }, format="json").status_code, 403)
        client.get("/api/auth/csrf/")
        response = client.post(self.path("pay"), {"idempotency_key": str(uuid4())}, format="json",
                               HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "succeeded")

    @override_settings(PAYMENT_TEST_SCENARIO="failed")
    def test_history_includes_failed_attempts_and_has_deterministic_order(self):
        first = self.pay().json()
        second = self.pay().json()
        rows = self.api.get(self.path("payments")).json()
        self.assertEqual([row["id"] for row in rows], [second["id"], first["id"]])
        self.active_contract()
        self.extend()
        self.extend()
        expected = list(RentalExtension.objects.filter(contract=self.contract).order_by("-created_at", "id")
                        .values_list("id", flat=True))
        rows = self.api.get(self.path("extensions")).json()
        self.assertEqual([row["id"] for row in rows], [str(pk) for pk in expected])
        self.assertEqual({row["status"] for row in rows}, {"failed"})

    def test_no_public_finalize_or_financial_edit_endpoint(self):
        payment = self.pay().json()
        for url in (f"/api/contract-payments/{payment['id']}/resolve/",
                    self.path("payments") + payment["id"] + "/"):
            response = self.api.post(url, {"status": "succeeded"}, format="json")
            self.assertEqual(response.status_code, 404)
        self.assertEqual(self.api.patch(self.path("payments"), {"amount": "1.00"}, format="json").status_code, 405)
