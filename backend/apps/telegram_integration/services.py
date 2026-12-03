"""P4 orchestration using real owner-scoped P1/P2/P3; no financial writers."""

from datetime import timedelta
from uuid import uuid4

from django.db import connection
from django.utils import timezone
from apps.contracts import services as contracts
from apps.contracts.serializers import ContractSerializer
from apps.contract_payments import services as payments
from apps.contract_payments.serializers import (
    ExtensionQuoteSerializer,
    PaymentSerializer,
)
from apps.documents import services as documents
from .domain import (
    TelegramError,
    binding_for,
    consume_link,
    insert,
    issue_link,
    mutation,
    binding_status,
    unlink,
    update,
    utc,
    uuid,
)
from .models import TelegramAction


def list_contracts(*, telegram_user_id, chat_id):
    binding = binding_for(telegram_user_id=telegram_user_id, chat_id=chat_id)
    rows = contracts.list_contracts(customer_id=binding.account_id)
    # Explicit safe subset: no parties, phone/address, payment refs or raw snapshots.
    allowed = {
        "id",
        "number",
        "status",
        "original_duration_days",
        "planned_start_at",
        "planned_end_at",
        "current_end_at",
        "hourly_rate_applied",
        "initial_amount",
        "total_paid_amount",
        "currency",
        "requires_attention",
        "pending_kind",
        "can_extend",
        "is_overdue",
        "created_at",
    }
    result = []
    for row in rows:
        dto = ContractSerializer(row, context={"now": timezone.now()}).data
        item = {key: value for key, value in dto.items() if key in allowed}
        item["product_name"] = row.item_snapshot["product_name"]
        result.append(item)
    return result


def quote_extension(*, telegram_user_id, chat_id, contract_id):
    binding = binding_for(telegram_user_id=telegram_user_id, chat_id=chat_id)
    with mutation():
        binding = binding_for(
            telegram_user_id=telegram_user_id, chat_id=chat_id, rate=False, lock=True
        )
        quote = payments.quote_extension(
            customer_id=binding.account_id, contract_id=uuid(contract_id)
        )
        now = timezone.now()
        action = insert(
            TelegramAction(
                binding=binding,
                contract_id=uuid(contract_id),
                expected_current_end_at=quote["expected_current_end_at"],
                amount=quote["amount"],
                payment_key=uuid4(),
                created_at=now,
                expires_at=now + timedelta(minutes=10),
                status="quoted",
            )
        )
    dto = dict(ExtensionQuoteSerializer(quote).data)
    dto.update(action_id=str(action.pk), expires_at=utc(action.expires_at))
    return dto


def extend(*, telegram_user_id, chat_id, action_id):
    if connection.in_atomic_block or not connection.get_autocommit():
        raise TelegramError("invalid_state")
    binding_for(telegram_user_id=telegram_user_id, chat_id=chat_id)
    with mutation():
        binding = binding_for(
            telegram_user_id=telegram_user_id, chat_id=chat_id, rate=False, lock=True
        )
        action = (
            TelegramAction.objects.select_for_update()
            .filter(
                pk=uuid(action_id),
                binding=binding,
                contract__customer_id=binding.account_id,
            )
            .first()
        )
        if action is None:
            raise TelegramError("not_found")
        if action.status == "quoted":
            now = timezone.now()
            if not action.created_at <= now < action.expires_at:
                raise TelegramError("invalid_state")
            quote = payments.quote_extension(
                customer_id=binding.account_id, contract_id=action.contract_id
            )
            if (
                quote["expected_current_end_at"] != action.expected_current_end_at
                or quote["amount"] != action.amount
            ):
                raise TelegramError("stale_quote")
            update(action, status="accepted", used_at=now)
    # Accepted consent is committed before P2. No P4 transaction/row locks during
    # charge. In-flight accepted requests may complete after unlink; later API
    # requests fail binding validation. Replay always uses this same persisted key.
    payment = payments.extend_contract(
        customer_id=binding.account_id,
        contract_id=action.contract_id,
        expected_current_end_at=action.expected_current_end_at,
        idempotency_key=action.payment_key,
    )
    return dict(PaymentSerializer(payment).data)


def list_payments(*, telegram_user_id, chat_id, contract_id):
    binding = binding_for(telegram_user_id=telegram_user_id, chat_id=chat_id)
    rows = payments.list_contract_payments(
        customer_id=binding.account_id, contract_id=uuid(contract_id)
    )
    return list(PaymentSerializer(rows, many=True).data)


def list_documents(*, telegram_user_id, chat_id, contract_id):
    binding = binding_for(telegram_user_id=telegram_user_id, chat_id=chat_id)
    return documents.list_contract_documents(
        customer_id=binding.account_id, contract_id=uuid(contract_id)
    )


def download_document(*, telegram_user_id, chat_id, document_id):
    binding = binding_for(telegram_user_id=telegram_user_id, chat_id=chat_id)
    return documents.get_document_for_download(
        customer_id=binding.account_id, document_id=uuid(document_id)
    )
