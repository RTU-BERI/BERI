"""Real P1/P2/P3 over loopback HTTP, with a lost-response fault and fake Telegram."""

import asyncio
from datetime import datetime, UTC, timedelta
from decimal import Decimal
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace as DTO
from unittest.mock import AsyncMock, patch
from uuid import uuid4
import httpx

from django.core.cache import cache
from django.core.management import call_command
from django.db import connection, models
from django.test import LiveServerTestCase, override_settings
from apps.contracts import services as contracts
from apps.contracts.test_lifecycle import ContractFixtures, DEMO_LESSOR
from apps.contract_payments import services as payments
from apps.documents.models import RentalDocument
from apps.payments.adapters import TestPaymentAdapter
from apps.rentals.issuance import start_rental
from apps.rentals.services import record_pre_issue
from . import services, notifications
from .models import RentalNotification
from .test_services import CONFIG, SERVICE_TOKEN

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from bot.backend import BackendClient, BackendError
from bot.config import Settings
from bot.ui import Controller
from bot.scheduler import tick


class LoseFirstExtensionResponse(httpx.AsyncBaseTransport):
    """Deliver a real request and lose its committed response on the client side."""

    def __init__(self):
        self.inner = httpx.AsyncHTTPTransport()
        self.lost = False

    async def handle_async_request(self, request):
        response = await self.inner.handle_async_request(request)
        if request.url.path.endswith("/extend/") and not self.lost:
            self.lost = True
            await response.aread()
            await response.aclose()
            raise httpx.ReadTimeout("synthetic lost response", request=request)
        return response

    async def aclose(self):
        await self.inner.aclose()


@override_settings(**CONFIG, **DEMO_LESSOR)
class TelegramActualIntegrationTests(ContractFixtures, LiveServerTestCase):
    def setUp(self):
        clock = patch(
            "django.utils.timezone.now",
            return_value=datetime(2026, 12, 2, 10, tzinfo=UTC),
        )
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        super().setUp()
        cache.clear()
        files = TemporaryDirectory(prefix="ac-p4-pdfs-")
        self.files = Path(files.name)
        self.addCleanup(files.cleanup)
        config = override_settings(AC_PRIVATE_DOCUMENT_ROOT=self.files)
        config.enable()
        self.addCleanup(config.disable)
        self.tariff.hourly_rate = Decimal("5.00")
        models.Model.save(self.tariff, update_fields=["hourly_rate"])
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE payment_method SET is_default=TRUE,verification_status='confirmed' WHERE id=%s",
                [self.method.pk],
            )
        self.contract, _ = contracts.create_contract(
            **{
                **self.request,
                "duration_days": 30,
                "expected_initial_amount": Decimal("3600.00"),
            }
        )
        payments.pay_contract(
            customer_id=self.customer.pk,
            contract_id=self.contract.pk,
            idempotency_key=uuid4(),
        )
        self.grant_employee(self.actor)
        self.clock.return_value += timedelta(seconds=1)
        args = self.issue_args(self.contract)
        record_pre_issue(**args, condition_ok=True, completeness_ok=True)
        start_rental(**args)
        self.clock.return_value = datetime(2026, 12, 22, 10, tzinfo=UTC)
        self.raw = services.issue_link(customer_id=self.customer.pk)["link"].split(
            "start="
        )[1]

    def backend_client(self, *, transport=None):
        return BackendClient(
            Settings(
                "123456:synthetic_token_not_a_telegram_secret",
                SERVICE_TOKEN,
                self.live_server_url,
            ),
            transport=transport,
        )

    def test_bot_http_link_notification_confirm_documents_replay_and_new_notice(self):
        def generate():
            try:
                call_command("generate_contract_documents", verbosity=0)
            finally:
                connection.close()

        async def flow():
            client = self.backend_client(transport=LoseFirstExtensionResponse())
            bot = DTO(
                send_message=AsyncMock(return_value=DTO(message_id=15)),
                send_document=AsyncMock(),
            )

            async def delay(seconds):
                self.assertEqual(seconds, 30)
                await asyncio.to_thread(generate)

            ui = Controller(bot, client, sleep=delay)
            try:
                await client.user("link/consume/", 7, 7, token=self.raw)
                rows = await client.user("contracts/", 7, 7)
                self.assertEqual(rows[0]["id"], str(self.contract.pk))
                self.assertNotIn("party_snapshot", rows[0])
                await tick(bot, client, sleep=AsyncMock())
                await tick(bot, client, sleep=AsyncMock())
                quote = await client.user(
                    "extension-quote/", 7, 7, contract_id=str(self.contract.pk)
                )
                self.assertEqual(quote["amount"], "3600.00")
                callback = DTO(
                    from_user=DTO(id=7, is_bot=False),
                    message=DTO(chat=DTO(id=7, type="private")),
                    data="ext:" + quote["action_id"].replace("-", ""),
                    answer=AsyncMock(),
                )
                await ui.callback(callback)
                # The server committed the real payment, but the client saw a
                # timeout. Its button must retain exactly the same action UUID.
                self.assertEqual(bot.send_document.call_count, 0)
                retry = (
                    bot.send_message.call_args.kwargs["reply_markup"]
                    .inline_keyboard[0][0]
                    .callback_data
                )
                self.assertEqual(retry, callback.data)
                await ui.callback(callback)
                self.clock.return_value += timedelta(minutes=20)
                await ui.callback(callback)
                self.assertEqual(bot.send_document.call_count, 4)
                for call in bot.send_document.call_args_list:
                    self.assertTrue(call.args[1].data.startswith(b"%PDF-"))
                    self.assertEqual(call.args[0], 7)
            finally:
                await client.close()

        charge = TestPaymentAdapter.charge
        with patch.object(
            TestPaymentAdapter, "charge", autospec=True, side_effect=charge
        ) as adapter:
            asyncio.run(flow())
        adapter.assert_called_once()
        self.contract.refresh_from_db()
        self.assertEqual(
            self.contract.current_end_at, datetime(2027, 1, 31, 10, tzinfo=UTC)
        )
        self.assertEqual(self.contract.total_paid_amount, Decimal("7200.00"))
        self.assertEqual(RentalDocument.objects.count(), 4)
        self.assertEqual(RentalNotification.objects.get().status, "sent")
        self.clock.return_value = datetime(2027, 1, 21, 10, tzinfo=UTC)
        self.assertEqual(len(notifications.claim()["notifications"]), 1)
        self.assertEqual(RentalNotification.objects.count(), 2)

    def test_real_pdf_foreign_access_and_unlink_block_over_http(self):
        call_command("generate_contract_documents", verbosity=0)
        document = RentalDocument.objects.get(type="contract")
        other = services.issue_link(customer_id=self.other_customer.pk)["link"].split(
            "start="
        )[1]

        async def flow():
            client = self.backend_client()
            try:
                await client.user("link/consume/", 7, 7, token=self.raw)
                await client.user("link/consume/", 8, 8, token=other)
                content = await client.user(
                    "documents/download/", 7, 7, document_id=str(document.pk)
                )
                self.assertTrue(content.startswith(b"%PDF-"))
                with self.assertRaises(BackendError) as error:
                    await client.user(
                        "documents/download/", 8, 8, document_id=str(document.pk)
                    )
                self.assertEqual(error.exception.code, "not_found")
            finally:
                await client.close()

        asyncio.run(flow())
        services.unlink(customer_id=self.customer.pk)

        async def after_unlink():
            client = self.backend_client()
            try:
                with self.assertRaises(BackendError) as error:
                    await client.user(
                        "documents/download/", 7, 7, document_id=str(document.pk)
                    )
                self.assertEqual(error.exception.code, "permission_denied")
            finally:
                await client.close()

        asyncio.run(after_unlink())
