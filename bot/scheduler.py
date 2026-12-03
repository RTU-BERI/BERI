"""Notification worker: confirmed failure may retry; ambiguous delivery never retries."""

import asyncio
import logging
import time
from uuid import UUID
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNotFound,
    TelegramUnauthorizedError,
    TelegramRetryAfter,
    TelegramNetworkError,
    TelegramServerError,
)
from .backend import BackendError
from .ui import buttons, date

logger = logging.getLogger(__name__)


async def tick(bot, backend, *, sleep=asyncio.sleep):
    result = await backend.claim()
    for notice in result["notifications"]:
        if (
            type(notice["chat_id"]) is not int
            or not 0 < notice["chat_id"] == notice["telegram_user_id"]
        ):
            logger.warning("invalid_notification_identity")
            continue
        status, error, mid = "unknown", "unexpected_error", None
        try:
            message = await bot.send_message(
                notice["chat_id"],
                f"Срок аренды товара {str(notice['product_name'])[:500]} по договору {notice['number']} "
                f"заканчивается {date(notice['deadline_at'])}. Можно продлить на первоначальный срок договора.",
                parse_mode=None,
                reply_markup=buttons(
                    (
                        "Посмотреть условия продления",
                        "quote:" + UUID(notice["contract_id"]).hex,
                    )
                ),
            )
            status, error, mid = "sent", "", message.message_id
        except (
            TelegramForbiddenError,
            TelegramBadRequest,
            TelegramNotFound,
            TelegramUnauthorizedError,
            TelegramRetryAfter,
        ) as exc:
            status = "failed"
            error = next(
                code
                for kind, code in (
                    (TelegramForbiddenError, "forbidden"),
                    (TelegramBadRequest, "bad_request"),
                    (TelegramNotFound, "not_found"),
                    (TelegramUnauthorizedError, "unauthorized"),
                    (TelegramRetryAfter, "rate_limited"),
                )
                if isinstance(exc, kind)
            )
        except (TelegramNetworkError, asyncio.TimeoutError):
            error = "network_unknown"
        except TelegramServerError:
            error = "server_unknown"
        except Exception:
            error = "unexpected_error"
        payload = {"status": status}
        if mid is not None:
            payload["telegram_message_id"] = mid
        else:
            payload["error_code"] = error
        # Retry ONLY acknowledgement, bounded below the 60s failed-send retry gap.
        # Never repeat send_message after a lost response/result acknowledgement.
        for attempt in range(2):
            try:
                await backend.result(notice["id"], **payload)
                break
            except BackendError:
                logger.warning("notification_ack_unconfirmed")
                if attempt == 0:
                    await sleep(1)


async def run(bot, backend, *, once=False):
    while True:
        started = time.monotonic()
        try:
            await tick(bot, backend)
        except BackendError:
            logger.warning("notification_claim_failed")
        if once:
            return
        await asyncio.sleep(max(0, 60 - (time.monotonic() - started)))
