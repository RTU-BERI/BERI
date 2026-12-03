"""Telegram-only history writers and fresh authorization. No financial writes."""

from contextlib import contextmanager
from datetime import UTC
import hashlib
import re
import secrets
from threading import RLock
import time
from uuid import UUID

from django.conf import settings
from django.core.cache import cache
from django.db import models, transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables
from apps.accounts.models import Account
from apps.contracts.services import academic_mutation_lock
from apps.payments.privacy import private_queries
from .models import TelegramBinding, TelegramLinkToken


class TelegramError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def utc(value):
    return (
        value.astimezone(UTC).isoformat().replace("+00:00", "Z")
        if value is not None
        else None
    )


def uuid(value):
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise TelegramError("not_found") from None


def private_chat(telegram_user_id, chat_id):
    if (
        type(telegram_user_id) is not int
        or type(chat_id) is not int
        or not 0 < telegram_user_id <= 2**63 - 1
        or chat_id != telegram_user_id
    ):
        raise TelegramError("permission_denied")


_RATE_LOCK = RLock()


def budget(scope, subject, limit, seconds):
    """Sliding local demo limiter; not a distributed production guarantee."""
    key = f"ac_p4:{scope}:{subject}"
    now = time.time()
    with _RATE_LOCK:
        history = [t for t in cache.get(key, []) if t > now - seconds]
        if len(history) >= limit:
            raise TelegramError("rate_limited")
        cache.set(key, history + [now], timeout=seconds)


@contextmanager
def mutation():
    # First lock is the published P1 academic lock; no row locks acquired before it.
    with transaction.atomic(), private_queries("default"):
        academic_mutation_lock()
        yield


def insert(record):
    record.full_clean()
    models.Model.save(record, force_insert=True)
    return record


def update(record, **changes):
    for key, value in changes.items():
        setattr(record, key, value)
    record.full_clean()
    models.Model.save(record, update_fields=tuple(changes))
    return record


def customer(customer_id, *, lock=False):
    query = Account.objects
    if lock:
        query = query.select_for_update(no_key=True)
    account = query.filter(
        pk=uuid(customer_id), is_active=True, account_type="customer"
    ).first()
    if account is None:
        raise TelegramError("permission_denied")
    return account


def binding_for(*, telegram_user_id, chat_id, rate=True, lock=False):
    private_chat(telegram_user_id, chat_id)
    query = TelegramBinding.objects.select_related("account")
    if lock:
        query = query.select_for_update(of=("self",))
    # Telegram IDs are personal identifiers too: keep them out of Django's SQL
    # debug cursor/log, including when a deployment enables database DEBUG logs.
    with private_queries("default"):
        binding = query.filter(
            telegram_user_id=telegram_user_id,
            chat_id=chat_id,
            revoked_at__isnull=True,
            account__is_active=True,
            account__account_type="customer",
        ).first()
    if binding is None:
        raise TelegramError("permission_denied")
    if rate:
        budget("binding", binding.pk, 30, 60)
    return binding


def binding_dto(binding):
    return dict(
        linked=binding is not None,
        telegram_user_id=binding.telegram_user_id if binding else None,
        linked_at=utc(binding.created_at) if binding else None,
    )


def binding_status(*, customer_id):
    account = customer(customer_id)
    return binding_dto(
        TelegramBinding.objects.filter(account=account, revoked_at__isnull=True).first()
    )


@sensitive_variables("raw", "record")
def issue_link(*, customer_id):
    from datetime import timedelta

    username = settings.AC_BOT_USERNAME
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", username):
        raise TelegramError("upstream_unavailable")
    account = customer(customer_id)
    budget("issue", account.pk, 5, 60)
    with mutation():
        customer(account.pk, lock=True)
        if TelegramBinding.objects.filter(
            account=account, revoked_at__isnull=True
        ).exists():
            raise TelegramError("conflict")
        now = timezone.now()
        for token in TelegramLinkToken.objects.filter(
            account=account, used_at__isnull=True, revoked_at__isnull=True
        ):
            update(token, revoked_at=now)
        raw = secrets.token_urlsafe(32)
        record = insert(
            TelegramLinkToken(
                account=account,
                token_hash=hashlib.sha256(raw.encode()).hexdigest(),
                created_at=now,
                expires_at=now + timedelta(minutes=10),
            )
        )
        return dict(
            link=f"https://t.me/{username}?start={raw}",
            expires_at=utc(record.expires_at),
        )


@sensitive_variables("token", "token_hash")
def consume_link(*, telegram_user_id, chat_id, token):
    private_chat(telegram_user_id, chat_id)
    budget("consume", telegram_user_id, 10, 600)
    if not isinstance(token, str) or re.fullmatch(r"[A-Za-z0-9_-]{43}", token) is None:
        raise TelegramError("invalid_input")
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with mutation():
        record = (
            TelegramLinkToken.objects.select_for_update()
            .filter(token_hash=token_hash)
            .first()
        )
        now = timezone.now()
        if (
            record is None
            or record.used_at
            or record.revoked_at
            or not record.created_at <= now < record.expires_at
        ):
            raise TelegramError("invalid_state")
        customer(record.account_id, lock=True)
        if (
            TelegramBinding.objects.filter(revoked_at__isnull=True)
            .filter(
                models.Q(account_id=record.account_id)
                | models.Q(telegram_user_id=telegram_user_id)
            )
            .exists()
        ):
            raise TelegramError("conflict")
        insert(
            TelegramBinding(
                account_id=record.account_id,
                telegram_user_id=telegram_user_id,
                chat_id=chat_id,
                created_at=now,
            )
        )
        update(record, used_at=now)
    return {"linked": True}


def unlink(*, customer_id):
    with mutation():
        account = customer(customer_id, lock=True)
        now = timezone.now()
        for binding in TelegramBinding.objects.filter(
            account=account, revoked_at__isnull=True
        ):
            update(binding, revoked_at=now)
        for token in TelegramLinkToken.objects.filter(
            account=account, used_at__isnull=True, revoked_at__isnull=True
        ):
            update(token, revoked_at=now)
    return binding_dto(None)
