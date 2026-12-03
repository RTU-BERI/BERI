"""P4 on disposable PostgreSQL: real history writers, permission and race checks."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.db import close_old_connections, connection
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient
from apps.academic_test_support import AcademicFixtures
from apps.contract_payments.models import ContractPayment
from apps.payments.adapters import TestPaymentAdapter
from . import domain, notifications, services
from .domain import TelegramError
from .models import (
    TelegramAction,
    TelegramBinding,
    TelegramLinkToken,
    RentalNotification,
)

SERVICE_TOKEN = "synthetic-service-secret-" + "x" * 48
CONFIG = dict(
    AC_BOT_SERVICE_TOKEN=SERVICE_TOKEN,
    AC_BOT_USERNAME="beri_academic_demo_bot",
    DEBUG=True,
    PAYMENT_ADAPTER="test",
    PAYMENT_TEST_SCENARIO="succeeded",
)


class P4Fixtures(AcademicFixtures):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.api = APIClient()
        self.api.credentials(HTTP_AUTHORIZATION="Bearer " + SERVICE_TOKEN)
        self.user_id = 100000001
        self.identity = dict(telegram_user_id=self.user_id, chat_id=self.user_id)

    def link(self, customer=None, tg=None):
        raw = services.issue_link(customer_id=(customer or self.customer).pk)[
            "link"
        ].split("start=")[1]
        identifier = tg or self.user_id
        services.consume_link(
            telegram_user_id=identifier, chat_id=identifier, token=raw
        )
        return raw

    def post(self, route, **payload):
        return self.api.post("/api/internal/telegram/" + route, payload, format="json")

    def active(self, **overrides):
        return self.make_contract(
            status="active",
            reservation=self.make_reservation(item=self.make_item()),
            **overrides,
        )


@override_settings(**CONFIG)
class LinkTests(P4Fixtures, TransactionTestCase):
    def test_telegram_identity_not_retained_in_django_sql_debug_log(self):
        self.link()
        with CaptureQueriesContext(connection) as queries:
            services.list_contracts(**self.identity)
        self.assertNotIn(str(self.user_id), str(list(queries)))

    def test_hash_only_single_use_binding_and_status(self):
        raw = self.link()
        self.assertEqual(len(raw), 43)
        self.assertEqual(
            TelegramLinkToken.objects.get().token_hash,
            hashlib.sha256(raw.encode()).hexdigest(),
        )
        self.assertEqual(
            services.binding_status(customer_id=self.customer.pk)["linked"], True
        )
        with self.assertRaises(TelegramError):
            services.consume_link(**self.identity, token=raw)
        self.assertEqual(TelegramBinding.objects.count(), 1)

    def test_new_token_revokes_previous_and_boundary_expiry(self):
        first = services.issue_link(customer_id=self.customer.pk)["link"].split(
            "start="
        )[1]
        second = services.issue_link(customer_id=self.customer.pk)["link"].split(
            "start="
        )[1]
        with self.assertRaises(TelegramError):
            services.consume_link(**self.identity, token=first)
        token = TelegramLinkToken.objects.get(
            token_hash=hashlib.sha256(second.encode()).hexdigest()
        )
        with (
            patch("django.utils.timezone.now", return_value=token.expires_at),
            self.assertRaises(TelegramError),
        ):
            services.consume_link(**self.identity, token=second)
        self.assertFalse(TelegramBinding.objects.exists())

    def test_conflicting_binding_rejected_without_consuming_other_token(self):
        self.link()
        raw = services.issue_link(customer_id=self.other_customer.pk)["link"].split(
            "start="
        )[1]
        with self.assertRaises(TelegramError):
            services.consume_link(**self.identity, token=raw)
        self.assertIsNone(
            TelegramLinkToken.objects.get(
                token_hash=hashlib.sha256(raw.encode()).hexdigest()
            ).used_at
        )

    def test_unlink_revokes_binding_tokens_and_old_access(self):
        self.link()
        services.unlink(customer_id=self.customer.pk)
        self.assertEqual(
            services.binding_status(customer_id=self.customer.pk),
            {"linked": False, "telegram_user_id": None, "linked_at": None},
        )
        with self.assertRaises(TelegramError):
            services.list_contracts(**self.identity)
        self.link(tg=100000002)
        self.assertEqual(
            TelegramBinding.objects.filter(revoked_at__isnull=True).count(), 1
        )

    def test_inactive_employee_and_group_are_forbidden(self):
        for actor in (self.actor,):
            with self.assertRaises(TelegramError):
                services.issue_link(customer_id=actor.pk)
        self.customer.is_active = False
        self.customer.save(update_fields=["is_active"])
        with self.assertRaises(TelegramError):
            services.issue_link(customer_id=self.customer.pk)
        for values in ((1, -1), (True, True), (1, 2), (0, 0)):
            with self.assertRaises(TelegramError):
                domain.private_chat(*values)

    def test_local_sliding_budgets(self):
        for _ in range(5):
            services.issue_link(customer_id=self.customer.pk)
        with self.assertRaises(TelegramError) as error:
            services.issue_link(customer_id=self.customer.pk)
        self.assertEqual(error.exception.code, "rate_limited")
        for _ in range(10):
            with self.assertRaises(TelegramError):
                services.consume_link(**self.identity, token="x" * 43)
        with self.assertRaises(TelegramError) as error:
            services.consume_link(**self.identity, token="x" * 43)
        self.assertEqual(error.exception.code, "rate_limited")
        cache.clear()
        with patch(
            "apps.telegram_integration.domain.time.time", return_value=1000
        ) as clock:
            for _ in range(30):
                domain.budget("test", "subject", 30, 60)
            with self.assertRaises(TelegramError):
                domain.budget("test", "subject", 30, 60)
            clock.return_value = 1060
            domain.budget("test", "subject", 30, 60)

    def test_concurrent_consume_creates_one_binding(self):
        raw = services.issue_link(customer_id=self.customer.pk)["link"].split("start=")[
            1
        ]
        barrier = Barrier(2)

        def worker():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    services.consume_link(**self.identity, token=raw)
                    return "linked"
                except TelegramError:
                    return "rejected"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(
                sorted(pool.map(lambda _: worker(), range(2))), ["linked", "rejected"]
            )
        self.assertEqual(TelegramBinding.objects.count(), 1)


@override_settings(**CONFIG)
class ApiTests(P4Fixtures, TransactionTestCase):
    def test_service_token_transport_scope_and_strict_inputs(self):
        route = "/api/internal/telegram/contracts/"
        for auth in ("", "Bearer wrong", "Basic wrong"):
            client = APIClient()
            self.assertEqual(
                client.post(
                    route, self.identity, format="json", HTTP_AUTHORIZATION=auth
                ).status_code,
                401,
            )
        self.assertEqual(
            self.api.post(
                route, self.identity, format="json", REMOTE_ADDR="192.0.2.1"
            ).status_code,
            401,
        )
        self.assertEqual(
            self.api.post(
                route,
                self.identity,
                format="json",
                secure=True,
                REMOTE_ADDR="192.0.2.1",
            ).status_code,
            403,
        )
        self.link()
        self.assertEqual(self.post("contracts/", **self.identity).status_code, 200)
        self.assertEqual(
            self.post(
                "contracts/", **self.identity, account_id=str(self.other_customer.pk)
            ).status_code,
            400,
        )
        self.assertEqual(
            self.post("contracts/", telegram_user_id=True, chat_id=True).status_code,
            400,
        )
        self.assertEqual(self.api.get("/api/contracts/").status_code, 403)

    def test_customer_session_csrf_and_no_client_owner_field(self):
        browser = APIClient(enforce_csrf_checks=True)
        browser.force_login(self.customer)
        self.assertEqual(
            browser.post("/api/telegram/link-token/", {}, format="json").status_code,
            403,
        )
        browser.get("/api/auth/csrf/")
        csrf = browser.cookies["csrftoken"].value
        response = browser.post(
            "/api/telegram/link-token/", {}, format="json", HTTP_X_CSRFTOKEN=csrf
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(set(response.json()), {"link", "expires_at"})
        self.assertEqual(browser.get("/api/telegram/binding/").json()["linked"], False)
        self.assertEqual(
            browser.post(
                "/api/telegram/unlink/",
                {"account_id": str(self.other_customer.pk)},
                format="json",
                HTTP_X_CSRFTOKEN=csrf,
            ).status_code,
            400,
        )
        self.assertEqual(
            browser.post(
                "/api/telegram/unlink/", {}, format="json", HTTP_X_CSRFTOKEN=csrf
            ).status_code,
            200,
        )

    def test_anonymous_role_and_inactive_session(self):
        route = "/api/telegram/binding/"
        self.assertEqual(APIClient().get(route).status_code, 403)
        browser = APIClient()
        browser.force_login(self.actor)
        self.assertEqual(browser.get(route).status_code, 403)
        browser.force_login(self.customer)
        self.customer.is_active = False
        self.customer.save(update_fields=["is_active"])
        self.assertEqual(browser.get(route).status_code, 403)

    def test_safe_contract_dto_and_foreign_contract_document_and_action(self):
        self.link()
        rows = self.post("contracts/", **self.identity).json()
        self.assertEqual(len(rows), 1)
        serialized = str(rows)
        for field in (
            "party_snapshot",
            "lessor_snapshot",
            "phone",
            "pickup_point_address",
            "storage_path",
            "external_id",
        ):
            self.assertNotIn(field, serialized)
        for route, payload in (
            ("documents/", {"contract_id": str(uuid4())}),
            ("documents/download/", {"document_id": str(uuid4())}),
            ("extend/", {"action_id": str(uuid4())}),
        ):
            self.assertEqual(
                self.post(route, **self.identity, **payload).status_code, 404
            )
        services.unlink(customer_id=self.customer.pk)
        for route in ("contracts/", "payments/", "documents/"):
            payload = (
                {} if route == "contracts/" else {"contract_id": str(self.contract.pk)}
            )
            self.assertEqual(
                self.post(route, **self.identity, **payload).status_code, 403
            )


@override_settings(**CONFIG)
class ActionTests(P4Fixtures, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.link()
        self.active_contract = self.active()

    def quote(self):
        return services.quote_extension(
            **self.identity, contract_id=self.active_contract.pk
        )

    def test_quote_requires_explicit_confirmation_and_success_replay_after_ttl(self):
        quote = self.quote()
        self.assertEqual(ContractPayment.objects.count(), 0)
        self.assertEqual(quote["amount"], "8640.00")
        action = TelegramAction.objects.get(pk=quote["action_id"])
        result = services.extend(**self.identity, action_id=action.pk)
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(ContractPayment.objects.count(), 1)
        with (
            patch(
                "django.utils.timezone.now",
                return_value=action.expires_at + timedelta(days=1),
            ),
            patch.object(TestPaymentAdapter, "charge") as charge,
        ):
            replay = services.extend(**self.identity, action_id=action.pk)
        self.assertEqual(result["id"], replay["id"])
        charge.assert_not_called()

    def test_expired_unaccepted_and_foreign_action(self):
        quote = self.quote()
        action = TelegramAction.objects.get(pk=quote["action_id"])
        with (
            patch("django.utils.timezone.now", return_value=action.expires_at),
            self.assertRaises(TelegramError),
        ):
            services.extend(**self.identity, action_id=action.pk)
        self.link(self.other_customer, tg=100000002)
        with self.assertRaises(TelegramError):
            services.extend(
                telegram_user_id=100000002, chat_id=100000002, action_id=action.pk
            )
        self.assertEqual(ContractPayment.objects.count(), 0)

    def test_stale_second_quote_does_not_pay_and_unlink_revokes_action(self):
        one, two = self.quote(), self.quote()
        services.extend(**self.identity, action_id=one["action_id"])
        with self.assertRaises(TelegramError):
            services.extend(**self.identity, action_id=two["action_id"])
        services.unlink(customer_id=self.customer.pk)
        with self.assertRaises(TelegramError):
            services.extend(**self.identity, action_id=one["action_id"])
        self.assertEqual(ContractPayment.objects.count(), 1)

    @override_settings(PAYMENT_TEST_SCENARIO="pending")
    def test_pending_repeat_and_trusted_late_success(self):
        from apps.contract_payments.services import record_contract_payment_result
        from apps.contract_payments.test_services import synthetic_result

        quote = self.quote()
        result = services.extend(**self.identity, action_id=quote["action_id"])
        self.assertEqual(result["status"], "pending")
        old_end = self.active_contract.current_end_at
        with patch.object(TestPaymentAdapter, "charge") as charge:
            self.assertEqual(
                services.extend(**self.identity, action_id=quote["action_id"])["id"],
                result["id"],
            )
        charge.assert_not_called()
        self.active_contract.refresh_from_db()
        self.assertEqual(old_end, self.active_contract.current_end_at)
        payment = ContractPayment.objects.get(pk=result["id"])
        record_contract_payment_result(
            payment_id=payment.pk, result=synthetic_result(payment)
        )
        self.assertEqual(
            services.extend(**self.identity, action_id=quote["action_id"])["status"],
            "succeeded",
        )

    @override_settings(PAYMENT_TEST_SCENARIO="failed")
    def test_failed_needs_new_quote_for_new_attempt(self):
        quote = self.quote()
        result = services.extend(**self.identity, action_id=quote["action_id"])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(
            services.extend(**self.identity, action_id=quote["action_id"])["id"],
            result["id"],
        )
        other = self.quote()
        services.extend(**self.identity, action_id=other["action_id"])
        self.assertEqual(ContractPayment.objects.count(), 2)

    def test_concurrent_confirm_and_lost_p2_response_use_one_payment_key(self):
        quote = self.quote()
        barrier = Barrier(2)

        def worker():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return services.extend(**self.identity, action_id=quote["action_id"])[
                    "id"
                ]
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: worker(), range(2)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(ContractPayment.objects.count(), 1)


@override_settings(**CONFIG)
class NotificationTests(P4Fixtures, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.binding = self.make_binding()

    def due(self, days=10, **values):
        # Coherent immutable original period: current_end_at cannot precede original end.
        now = timezone.now()
        return self.active(
            planned_start_at=now - timedelta(days=30 - days),
            planned_end_at=now + timedelta(days=days),
            current_end_at=now + timedelta(days=days),
            **values,
        )

    def test_window_boundary_short_contract_and_exclusions(self):
        now = timezone.now()
        with patch("django.utils.timezone.now", return_value=now):
            due = self.due(10)
            short = self.due(1)
            self.due(11)
            self.due(0)
            self.due(-1)
            self.due(5, requires_attention=True, attention_reason="synthetic")
            result = notifications.claim()["notifications"]
        self.assertEqual(
            {row["contract_id"] for row in result}, {str(due.pk), str(short.pk)}
        )
        self.assertEqual(notifications.claim()["notifications"], [])

    def test_sent_exact_replay_conflict_and_no_duplicate(self):
        self.due(5)
        row = notifications.claim()["notifications"][0]
        values = dict(notification_id=row["id"], status="sent", telegram_message_id=123)
        self.assertEqual(notifications.record_result(**values), {"status": "sent"})
        notice = RentalNotification.objects.get()
        before = notice.sent_at
        notifications.record_result(**values)
        notice.refresh_from_db()
        self.assertEqual(notice.sent_at, before)
        with self.assertRaises(TelegramError):
            notifications.record_result(
                notification_id=row["id"], status="failed", error_code="forbidden"
            )
        self.assertEqual(notifications.claim()["notifications"], [])

    def test_failed_retry_gap_three_attempts_and_unknown_never_retry(self):
        self.due(5)
        now = timezone.now()
        for attempt in range(3):
            with patch(
                "django.utils.timezone.now",
                return_value=now + timedelta(seconds=61 * attempt),
            ):
                row = notifications.claim()["notifications"][0]
                notifications.record_result(
                    notification_id=row["id"], status="failed", error_code="forbidden"
                )
                self.assertEqual(notifications.claim()["notifications"], [])
        with patch(
            "django.utils.timezone.now", return_value=now + timedelta(minutes=10)
        ):
            self.assertEqual(notifications.claim()["notifications"], [])
        self.assertEqual(RentalNotification.objects.get().attempts, 3)

    def test_stuck_sending_becomes_unknown_and_no_resend(self):
        self.due(5)
        row = notifications.claim()["notifications"][0]
        notice = RentalNotification.objects.get()
        with patch(
            "django.utils.timezone.now",
            return_value=notice.attempted_at + timedelta(minutes=5),
        ):
            self.assertEqual(notifications.claim()["notifications"], [])
        notice.refresh_from_db()
        self.assertEqual(notice.status, "unknown")
        self.assertEqual(
            notifications.record_result(
                notification_id=row["id"], status="unknown", error_code="send_timeout"
            ),
            {"status": "unknown"},
        )

    def test_unlink_or_deadline_change_before_claim_excludes_old_task(self):
        contract = self.due(5)
        row = notifications.claim()["notifications"][0]
        notifications.record_result(
            notification_id=row["id"], status="sent", telegram_message_id=123
        )
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE rental_contract SET current_end_at=current_end_at+interval '1 day' WHERE id=%s",
                [contract.pk],
            )
        self.assertEqual(len(notifications.claim()["notifications"]), 1)
        services.unlink(customer_id=self.customer.pk)
        self.due(5)
        self.assertEqual(notifications.claim()["notifications"], [])

    def test_concurrent_claim_assigns_once_and_rejects_unproven_failed(self):
        self.due(5)
        barrier = Barrier(2)

        def worker():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return notifications.claim()["notifications"]
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            rows = list(pool.map(lambda _: worker(), range(2)))
        self.assertEqual(sum(map(len, rows)), 1)
        with self.assertRaises(TelegramError):
            notifications.record_result(
                notification_id=RentalNotification.objects.get().pk,
                status="failed",
                error_code="network_unknown",
            )
