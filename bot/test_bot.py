"""No Telegram credentials/network: real aiogram DTOs + deterministic IO fakes."""

from datetime import datetime, UTC
from io import StringIO
import json
import logging
from types import SimpleNamespace as DTO
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock
from uuid import uuid4
import httpx
from aiogram.exceptions import (
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramServerError,
    TelegramRetryAfter,
)
from aiogram.methods import SendMessage
from .backend import BackendClient, BackendError
from .config import Settings
from .privacy import SafeFormatter
from .scheduler import tick
from .ui import Controller

TOKEN = "123456:synthetic_telegram_token_abcdefghijklmnopqrstuvwxyz"
SECRET = "synthetic-internal-service-" + "x" * 48


def event(text="", data=None, *, private=True):
    message = DTO(
        text=text,
        chat=DTO(type="private" if private else "group", id=7 if private else -7),
        from_user=DTO(id=7, is_bot=False),
    )
    if data is None:
        return message
    return DTO(
        data=data, message=message, from_user=message.from_user, answer=AsyncMock()
    )


class ConfigTests(TestCase):
    def test_https_or_loopback_only_and_no_credentials_in_repr(self):
        settings = Settings(TOKEN, SECRET, "http://127.0.0.1:8000")
        self.assertNotIn(TOKEN, repr(settings))
        self.assertNotIn(SECRET, repr(settings))
        for value in (
            "http://example.com",
            "https://user:pass@example.com",
            "https://example.com/other",
            "https://example.com/?token=x",
            "file:///tmp",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Settings(TOKEN, SECRET, value)
        with self.assertRaises(ValueError):
            Settings(TOKEN, TOKEN, "https://backend.example")

    def test_logging_never_formats_updates_headers_exceptions_or_token(self):
        output = StringIO()
        handler = logging.StreamHandler(output)
        handler.setFormatter(SafeFormatter())
        for name, value in (
            ("aiogram.dispatcher", "/start " + SECRET),
            ("httpx", "https://api.telegram.org/bot" + TOKEN),
            ("bot.test", "a" * 43),
            ("bot.test", "handler_failed"),
        ):
            record = logging.LogRecord(
                name,
                logging.ERROR,
                "",
                1,
                value,
                (),
                (ValueError, ValueError(SECRET), None),
            )
            handler.handle(record)
        self.assertNotIn(SECRET, output.getvalue())
        self.assertNotIn(TOKEN, output.getvalue())
        self.assertNotIn("a" * 43, output.getvalue())
        self.assertIn("handler_failed", output.getvalue())


class ClientTests(IsolatedAsyncioTestCase):
    async def test_real_json_payload_header_private_identity_and_no_follow_redirect(
        self,
    ):
        requests = []

        def responder(request):
            requests.append(request)
            return httpx.Response(200, json={"linked": True})

        client = BackendClient(
            Settings(TOKEN, SECRET, "http://127.0.0.1:8000"),
            transport=httpx.MockTransport(responder),
        )
        try:
            self.assertEqual(
                await client.user("link/consume/", 7, 7, token="x" * 43),
                {"linked": True},
            )
            self.assertEqual(json.loads(requests[0].content)["telegram_user_id"], 7)
            self.assertEqual(requests[0].headers["Authorization"], "Bearer " + SECRET)
            self.assertEqual(
                str(requests[0].url),
                "http://127.0.0.1:8000/api/internal/telegram/link/consume/",
            )
            with self.assertRaises(BackendError):
                await client.user("contracts/", 7, -7)
            self.assertEqual(len(requests), 1)
        finally:
            await client.close()

    async def test_errors_redirect_invalid_json_and_pdf_fail_safely(self):
        for response in (
            httpx.Response(302, headers={"Location": "https://evil.example"}),
            httpx.Response(500, text=SECRET),
            httpx.Response(200, text="not json"),
            httpx.Response(200, json=None),
        ):
            client = BackendClient(
                Settings(TOKEN, SECRET, "https://backend.example"),
                transport=httpx.MockTransport(lambda r: response),
            )
            try:
                with self.assertRaises(BackendError) as error:
                    await client.user("contracts/", 7, 7)
                self.assertNotIn(SECRET, str(error.exception))
            finally:
                await client.close()
        client = BackendClient(
            Settings(TOKEN, SECRET, "https://backend.example"),
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    200, content=b"partial", headers={"Content-Type": "application/pdf"}
                )
            ),
        )
        try:
            with self.assertRaises(BackendError):
                await client.user("documents/download/", 7, 7, document_id=str(uuid4()))
        finally:
            await client.close()

    async def test_pdf_download_and_size_limit(self):
        pdf = b"%PDF-1.4\n" + b"x" * 200 + b"\n%%EOF"
        client = BackendClient(
            Settings(TOKEN, SECRET, "https://backend.example"),
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    200, content=pdf, headers={"Content-Type": "application/pdf"}
                )
            ),
        )
        try:
            self.assertEqual(
                await client.user(
                    "documents/download/", 7, 7, document_id=str(uuid4())
                ),
                pdf,
            )
        finally:
            await client.close()
        client = BackendClient(
            Settings(TOKEN, SECRET, "https://backend.example"),
            transport=httpx.MockTransport(
                lambda r: httpx.Response(200, content=b"x" * (2 * 1024 * 1024 + 1))
            ),
        )
        try:
            with self.assertRaises(BackendError):
                await client.user("contracts/", 7, 7)
        finally:
            await client.close()


class ControllerTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.bot = DTO(send_message=AsyncMock(), send_document=AsyncMock())
        self.backend = DTO(user=AsyncMock())
        self.sleep = AsyncMock()
        self.ui = Controller(self.bot, self.backend, sleep=self.sleep)
        self.contract = str(uuid4())
        self.action = str(uuid4())

    async def test_start_links_and_groups_never_call_backend_or_send(self):
        self.backend.user.return_value = {"linked": True}
        await self.ui.message(event("/start " + "x" * 43))
        self.backend.user.assert_awaited_once_with(
            "link/consume/", 7, 7, token="x" * 43
        )
        self.backend.user.reset_mock()
        self.bot.send_message.reset_mock()
        await self.ui.message(event("/start " + "x" * 43, private=False))
        await self.ui.callback(event(data="ext:" + uuid4().hex, private=False))
        self.backend.user.assert_not_called()
        self.bot.send_message.assert_not_called()
        self.bot.send_document.assert_not_called()

    async def test_quote_has_explicit_confirmation_opaque_uuid_and_moscow(self):
        self.backend.user.return_value = dict(
            action_id=self.action,
            expected_current_end_at="2027-01-01T10:00:00Z",
            new_end_at="2027-01-31T10:00:00Z",
            duration_days=30,
            amount="3600.00",
            currency="RUB",
        )
        await self.ui.callback(event(data="quote:" + uuid4().hex))
        text = self.bot.send_message.call_args.args[1]
        self.assertIn("31.01.2027 13:00", text)
        self.assertIn("3600.00 RUB", text)
        keyboard = self.bot.send_message.call_args.kwargs["reply_markup"]
        callback = keyboard.inline_keyboard[0][0].callback_data
        self.assertEqual(callback, "ext:" + self.action.replace("-", ""))
        self.assertEqual(len(callback.encode("ascii")), 36)
        self.assertEqual(self.backend.user.call_count, 1)

    async def test_cancel_never_calls_payment(self):
        await self.ui.callback(event(data="cancel"))
        self.backend.user.assert_not_called()

    async def test_lost_confirmation_response_keeps_same_action(self):
        self.backend.user.side_effect = BackendError()
        callback = "ext:" + self.action.replace("-", "")
        await self.ui.callback(event(data=callback))
        self.assertEqual(
            self.bot.send_message.call_args.kwargs["reply_markup"]
            .inline_keyboard[0][0]
            .callback_data,
            callback,
        )
        self.backend.user.assert_awaited_once_with(
            "extend/", 7, 7, action_id=self.action
        )

    async def test_pending_failed_and_document_error_do_not_start_new_payment(self):
        base = dict(
            id=str(uuid4()),
            contract_id=self.contract,
            current_end_at="2027-01-31T10:00:00Z",
        )
        for status in ("pending", "failed"):
            await self.ui.payment(7, 7, {**base, "status": status})
        self.backend.user.assert_not_called()
        self.backend.user.side_effect = BackendError()
        await self.ui.payment(7, 7, {**base, "status": "succeeded"})
        self.assertIn("Продление подтверждено", self.bot.send_message.call_args.args[1])
        self.assertTrue(
            self.bot.send_message.call_args.kwargs["reply_markup"]
            .inline_keyboard[0][0]
            .callback_data.startswith("docs:")
        )
        self.assertTrue(
            all(
                call.args[0] == "documents/"
                for call in self.backend.user.call_args_list
            )
        )

    async def test_bounded_document_poll_then_send_pdf(self):
        payment = str(uuid4())
        document = str(uuid4())
        self.backend.user.side_effect = [
            {"documents": [], "pending_types": ["extension_receipt"]},
            {
                "documents": [{"id": document, "payment_id": payment}],
                "pending_types": [],
            },
            b"%PDF-test",
        ]
        await self.ui.show_documents(7, 7, self.contract, payment_id=payment, poll=True)
        self.sleep.assert_awaited_once_with(30)
        self.bot.send_document.assert_awaited_once()
        self.assertEqual(self.bot.send_document.call_args.args[0], 7)


class SchedulerTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.notice = dict(
            id=str(uuid4()),
            chat_id=7,
            telegram_user_id=7,
            contract_id=str(uuid4()),
            number="AC-" + "A" * 32,
            product_name="Учебный товар",
            deadline_at="2027-01-01T10:00:00Z",
        )
        self.backend = DTO(
            claim=AsyncMock(return_value={"notifications": [self.notice]}),
            result=AsyncMock(),
        )
        self.bot = DTO(send_message=AsyncMock(return_value=DTO(message_id=55)))

    async def test_confirmed_send_and_lost_ack_never_resend(self):
        self.backend.result.side_effect = [BackendError(), {"status": "sent"}]
        await tick(self.bot, self.backend, sleep=AsyncMock())
        self.assertEqual(self.bot.send_message.call_count, 1)
        self.assertEqual(self.backend.result.call_count, 2)
        self.assertTrue(
            all(
                call.kwargs == {"status": "sent", "telegram_message_id": 55}
                for call in self.backend.result.call_args_list
            )
        )

    async def test_failure_vs_network_server_unknown_and_rate_limit(self):
        method = SendMessage(chat_id=7, text="synthetic")
        cases = [
            (
                TelegramForbiddenError(method=method, message="blocked"),
                "failed",
                "forbidden",
            ),
            (
                TelegramNetworkError(method=method, message="timeout"),
                "unknown",
                "network_unknown",
            ),
            (
                TelegramServerError(method=method, message="server"),
                "unknown",
                "server_unknown",
            ),
            (
                TelegramRetryAfter(method=method, message="wait", retry_after=60),
                "failed",
                "rate_limited",
            ),
        ]
        for exc, status, code in cases:
            self.bot.send_message.side_effect = exc
            self.backend.result.reset_mock()
            await tick(self.bot, self.backend, sleep=AsyncMock())
            self.backend.result.assert_awaited_once_with(
                self.notice["id"], status=status, error_code=code
            )

    async def test_group_task_never_sends(self):
        self.notice["chat_id"] = -7
        await tick(self.bot, self.backend)
        self.bot.send_message.assert_not_called()
        self.backend.result.assert_not_called()


class PollingLockTests(TestCase):
    def test_same_token_cannot_be_polled_twice_and_lock_file_is_not_unlinked(self):
        import tempfile
        from pathlib import Path
        from .polling_lock import polling_lock, PollingAlreadyRunning
        with tempfile.TemporaryDirectory() as directory:
            with polling_lock('synthetic-polling-lock-unit-token', directory=directory):
                with self.assertRaises(PollingAlreadyRunning):
                    with polling_lock('synthetic-polling-lock-unit-token', directory=directory):
                        self.fail('A second owner acquired the polling lock')
                with polling_lock('another-synthetic-unit-token', directory=directory):
                    pass
            files=list(Path(directory).glob('*.lock'))
            self.assertEqual(len(files),2)
            with polling_lock('synthetic-polling-lock-unit-token', directory=directory):
                pass

    def test_other_process_cannot_acquire_same_token_lock(self):
        import subprocess
        import sys
        import tempfile
        from pathlib import Path
        from .polling_lock import polling_lock
        code = (
            'from bot.polling_lock import polling_lock,PollingAlreadyRunning;import sys\n'
            'try:\n'
            ' with polling_lock("synthetic-polling-lock-unit-token",directory=sys.argv[1]):\n'
            '  raise SystemExit(3)\n'
            'except PollingAlreadyRunning:\n'
            ' print("blocked")\n'
        )
        with tempfile.TemporaryDirectory() as directory:
            with polling_lock('synthetic-polling-lock-unit-token', directory=directory):
                result=subprocess.run([sys.executable,'-c',code,directory],cwd=Path(__file__).resolve().parent.parent,
                    capture_output=True,text=True,timeout=10)
                self.assertEqual(result.returncode,0)
                self.assertEqual(result.stdout.strip(),'blocked')

    def test_kernel_releases_lock_after_unexpected_poller_exit(self):
        import subprocess
        import sys
        import tempfile
        from pathlib import Path
        from .polling_lock import polling_lock
        code = (
            'from bot.polling_lock import polling_lock;import sys,time\n'
            'with polling_lock("synthetic-polling-lock-unit-token",directory=sys.argv[1]):\n'
            ' print("ready",flush=True);time.sleep(60)\n'
        )
        with tempfile.TemporaryDirectory() as directory:
            child=subprocess.Popen([sys.executable,'-c',code,directory],cwd=Path(__file__).resolve().parent.parent,
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            try:
                self.assertEqual(child.stdout.readline().strip(),'ready')
                child.terminate();child.wait(timeout=10)
                with polling_lock('synthetic-polling-lock-unit-token', directory=directory):
                    pass
            finally:
                if child.poll() is None:child.kill();child.wait(timeout=5)
                child.stdout.close();child.stderr.close()
