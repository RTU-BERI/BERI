"""Durable claim/result delivery ledger. Actual Telegram IO lives in bot worker."""

from datetime import timedelta
from django.utils import timezone
from apps.contracts.models import RentalContract
from .domain import TelegramError, insert, mutation, update, utc, uuid
from .models import RentalNotification, TelegramBinding

FAILED_CODES = {"forbidden", "bad_request", "not_found", "rate_limited", "unauthorized"}
UNKNOWN_CODES = {
    "network_unknown",
    "server_unknown",
    "unexpected_error",
    "send_timeout",
}


def claim(*, limit=20):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise TelegramError("invalid_input")
    result = []
    with mutation():
        now = timezone.now()
        for notice in RentalNotification.objects.filter(
            status="sending", attempted_at__lte=now - timedelta(minutes=5)
        ):
            update(notice, status="unknown", error_code="send_timeout")
        contracts = RentalContract.objects.filter(
            status="active",
            requires_attention=False,
            current_end_at__gt=now,
            current_end_at__lte=now + timedelta(days=10),
            customer__is_active=True,
            customer__account_type="customer",
            customer__telegram_bindings__isnull=False,
            customer__telegram_bindings__revoked_at__isnull=True,
        ).order_by("current_end_at", "id")
        for contract in contracts.iterator(chunk_size=100):
            binding = TelegramBinding.objects.filter(
                account_id=contract.customer_id,
                revoked_at__isnull=True,
                account__is_active=True,
                account__account_type="customer",
            ).first()
            if binding is None:
                continue
            notice = RentalNotification.objects.filter(
                contract=contract,
                deadline_at=contract.current_end_at,
                type="reminder_10d",
            ).first()
            if notice is None:
                notice = insert(
                    RentalNotification(
                        contract=contract,
                        binding=binding,
                        deadline_at=contract.current_end_at,
                        type="reminder_10d",
                        status="pending",
                        created_at=now,
                    )
                )
            if notice.status not in {"pending", "failed"} or notice.attempts >= 3:
                continue
            if notice.status == "failed" and (
                notice.error_code not in FAILED_CODES
                or notice.attempted_at > now - timedelta(seconds=60)
            ):
                continue
            update(
                notice,
                binding=binding,
                status="sending",
                attempted_at=now,
                attempts=notice.attempts + 1,
                error_code="",
            )
            result.append(
                dict(
                    id=str(notice.pk),
                    telegram_user_id=binding.telegram_user_id,
                    chat_id=binding.chat_id,
                    contract_id=str(contract.pk),
                    deadline_at=utc(notice.deadline_at),
                    number=contract.number,
                    product_name=contract.item_snapshot["product_name"],
                )
            )
            if len(result) == limit:
                break
    return {"notifications": result}


def record_result(*, notification_id, status, telegram_message_id=None, error_code=""):
    if status == "sent":
        if (
            type(telegram_message_id) is not int
            or telegram_message_id <= 0
            or error_code
        ):
            raise TelegramError("invalid_input")
    elif status in {"failed", "unknown"}:
        allowed = FAILED_CODES if status == "failed" else UNKNOWN_CODES
        if telegram_message_id is not None or error_code not in allowed:
            raise TelegramError("invalid_input")
    else:
        raise TelegramError("invalid_input")
    with mutation():
        notice = (
            RentalNotification.objects.select_for_update()
            .filter(pk=uuid(notification_id))
            .first()
        )
        if notice is None:
            raise TelegramError("not_found")
        if notice.status != "sending":
            if (notice.status, notice.telegram_message_id, notice.error_code) == (
                status,
                telegram_message_id,
                error_code,
            ):
                return {"status": notice.status}
            raise TelegramError("conflict")
        update(
            notice,
            status=status,
            telegram_message_id=telegram_message_id,
            error_code=error_code,
            sent_at=timezone.now() if status == "sent" else None,
        )
    return {"status": status}
