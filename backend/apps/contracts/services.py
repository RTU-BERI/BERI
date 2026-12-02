"""P1 public internal interface. The payment caller owns the outer transaction."""

from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

from apps.academic_support import MAX_AMOUNT
from apps.accounts.models import Account
from apps.catalog.models import ProductTariff
from apps.inventory.models import ProductItem, ProductItemLocationHistory
from apps.payments.models import Debt, PaymentMethod
from apps.rentals.models import Rental
from apps.reservations.models import Reservation, ReservationItemAssignment
from apps.reservations.services import ReservationConflict, cancel_reservation, expire_locked_reservation

from .creation import _targets, active_customer, create_contract, quote_contract
from .domain import (
    ContractError, academic_mutation_lock, activate_contract, can_extend, can_start_payment,
    complete_contract, mark_attention, save_contract,
)
from .models import RentalContract

__all__ = [
    "ContractError", "academic_mutation_lock", "activate_contract", "apply_extension", "cancel_contract",
    "complete_contract", "confirm_initial_payment", "create_contract", "get_contract", "get_extension_terms",
    "list_contracts", "lock_contract_for_payment", "mark_payment_pending", "quote_contract",
    "reject_initial_payment", "release_extension", "reserve_extension",
]

Status = RentalContract.Status
Pending = RentalContract.PendingKind
CLEAR_PENDING = dict(pending_kind=None, pending_operation_ref=None, pending_old_end_at=None, pending_new_end_at=None)


def _owned_contracts(customer_id):
    return RentalContract.objects.filter(customer_id=customer_id)


def list_contracts(*, customer_id):
    active_customer(customer_id)
    return _owned_contracts(customer_id).select_related("reservation").order_by("-created_at", "id")


def get_contract(*, customer_id, contract_id):
    active_customer(customer_id)
    return _get(_owned_contracts(customer_id).select_related("reservation"), contract_id)


def _get(queryset, contract_id):
    contract = queryset.filter(pk=contract_id).first() if isinstance(contract_id, UUID) else None
    if contract is None:
        raise ContractError("not_found", "Договор не найден.")
    return contract


@transaction.atomic
def cancel_contract(*, customer_id, contract_id):
    academic_mutation_lock()
    active_customer(customer_id, lock=True)
    contract = _get(_owned_contracts(customer_id), contract_id)
    if contract.status == Status.CANCELLED:
        return contract
    if contract.status == Status.PAYMENT_PENDING:
        raise ContractError("payment_pending", "Дождитесь результата оплаты.")
    if contract.status != Status.AWAITING_PAYMENT:
        raise ContractError("invalid_state", "Договор нельзя отменить в текущем состоянии.")
    try:
        if not cancel_reservation(contract.reservation_id):
            raise ContractError("invalid_state", "Бронь уже закрыта.")
    except (ReservationConflict, ValidationError) as error:
        raise ContractError("invalid_state", "Бронь нельзя отменить в текущем состоянии.") from error
    return get_contract(customer_id=customer_id, contract_id=contract_id)


def lock_contract_for_payment(*, customer_id, contract_id):
    """Lock original rows before Contract, then let P2 lock its own financial rows."""
    academic_mutation_lock()
    if not isinstance(customer_id, UUID):
        raise ContractError("not_found", "Договор не найден.")
    snapshot = _get(_owned_contracts(customer_id).select_related("reservation"), contract_id)
    reservation = snapshot.reservation
    item_id = reservation.assigned_product_item_id
    product_id = reservation.assigned_product_item.product_id
    _targets(product_id, reservation.pickup_point_id, lock=True)
    # A trusted pending result remains resolvable after account deactivation.
    Account.objects.select_for_update(no_key=True).get(pk=customer_id)
    ProductItem.objects.select_for_update().get(pk=item_id)
    if snapshot.rental_id is not None:
        Rental.objects.select_for_update().get(pk=snapshot.rental_id)
    Reservation.objects.select_for_update().get(pk=reservation.pk)
    list(ReservationItemAssignment.objects.select_for_update().filter(reservation=reservation).order_by("sequence_no"))
    list(ProductItemLocationHistory.objects.select_for_update().filter(product_item_id=item_id).order_by("valid_from", "pk"))
    methods = PaymentMethod.objects.select_for_update(no_key=True).filter(customer_account_id=customer_id)
    list(methods.filter(models.Q(is_default=True) | models.Q(pk=snapshot.payment_method_id)).order_by("pk"))
    ProductTariff.objects.select_for_update(no_key=True).get(pk=snapshot.tariff_id)
    return _get(_owned_contracts(customer_id).select_for_update(), contract_id)


def _locked(contract_id):
    # Original rows must already be locked by lock_contract_for_payment.
    academic_mutation_lock()
    return _get(RentalContract.objects.select_for_update(), contract_id)


def _operation_ref(operation_id):
    if not isinstance(operation_id, UUID):
        raise ContractError("invalid_input", "Нужен идентификатор операции.")


def _same_amount(contract, amount):
    if not isinstance(amount, Decimal) or not amount.is_finite() or amount != contract.initial_amount:
        raise ContractError("conflict", "Сумма операции не соответствует договору.")


def _same_pending(contract, kind, operation_id):
    _operation_ref(operation_id)
    if contract.pending_kind != kind or contract.pending_operation_ref != operation_id:
        raise ContractError("conflict", "Ожидает другая операция.")


def _resolution_time(contract, resolved_at):
    if (not isinstance(resolved_at, datetime) or timezone.is_naive(resolved_at)
            or not contract.created_at <= resolved_at <= timezone.now()):
        raise ContractError("invalid_input", "Время результата операции недопустимо.")


def mark_payment_pending(*, contract_id, operation_id, payment_method_id, amount):
    _operation_ref(operation_id)
    contract = _locked(contract_id)
    _same_amount(contract, amount)
    if contract.status == Status.PAYMENT_PENDING:
        _same_pending(contract, Pending.INITIAL, operation_id)
        if contract.payment_method_id != payment_method_id:
            raise ContractError("conflict", "Способ оплаты операции изменился.")
        return contract
    active_customer(contract.customer_id)
    if not can_start_payment(contract, contract.reservation, timezone.now()):
        raise ContractError("invalid_state", "Срок оплаты брони истёк или оплата недоступна.")
    method = PaymentMethod.objects.filter(
        pk=payment_method_id, customer_account_id=contract.customer_id, is_default=True,
        status=PaymentMethod.Status.ACTIVE, verification_status=PaymentMethod.VerificationStatus.CONFIRMED,
    ).first() if isinstance(payment_method_id, UUID) else None
    if method is None:
        raise ContractError("invalid_state", "Нужен подтверждённый способ оплаты по умолчанию.")
    try:
        method.full_clean()
    except ValidationError as error:
        raise ContractError("invalid_state", "Способ оплаты недоступен.") from error
    if Debt.objects.filter(rental__reservation__customer_account_id=contract.customer_id, status=Debt.Status.OPEN).exists():
        raise ContractError("invalid_state", "У клиента есть открытая задолженность.")
    return save_contract(contract, status=Status.PAYMENT_PENDING, event="initial_pending", operation_ref=operation_id,
                         pending_kind=Pending.INITIAL, pending_operation_ref=operation_id, payment_method_id=method.pk)


def confirm_initial_payment(*, contract_id, operation_id, amount, resolved_at):
    _operation_ref(operation_id)
    contract = _locked(contract_id)
    _same_amount(contract, amount)
    _resolution_time(contract, resolved_at)
    if contract.initial_paid_operation_ref == operation_id and contract.paid_at == resolved_at:
        return contract
    _same_pending(contract, Pending.INITIAL, operation_id)
    save_contract(contract, status=Status.PAID, event="initial_confirmed", operation_ref=operation_id,
                  resolved_at=resolved_at, initial_paid_operation_ref=operation_id, paid_at=resolved_at,
                  total_paid_amount=amount, **CLEAR_PENDING)
    if timezone.now() >= contract.current_end_at:
        mark_attention(contract, "paid_no_show")
    return contract


def reject_initial_payment(*, contract_id, operation_id, resolved_at):
    contract = _locked(contract_id)
    _same_pending(contract, Pending.INITIAL, operation_id)
    _resolution_time(contract, resolved_at)
    reservation = contract.reservation
    if reservation.status != Reservation.Status.ACTIVE:
        raise ContractError("conflict", "Исходная бронь уже закрыта.")
    save_contract(contract, status=Status.AWAITING_PAYMENT, event="initial_rejected", operation_ref=operation_id,
                  resolved_at=resolved_at, payment_method_id=None, **CLEAR_PENDING)
    now = timezone.now()
    if now >= reservation.expires_at:
        item = reservation.assigned_product_item
        assignment = reservation.assignments.filter(product_item=item, released_at__isnull=True).first()
        try:
            expire_locked_reservation(reservation, item, assignment, contract, now=now)
        except ValidationError as error:
            raise ContractError("conflict", "Состояние брони не позволяет освободить экземпляр.") from error
    return contract


def _extension_terms(contract):
    if contract.pending_operation_ref is not None:
        raise ContractError("payment_pending", "Дождитесь результата текущей оплаты.")
    if not can_extend(contract, timezone.now()):
        raise ContractError("invalid_state", "Продление договора сейчас недоступно.")
    return dict(old_end_at=contract.current_end_at,
                new_end_at=contract.current_end_at + timedelta(days=contract.original_duration_days),
                duration_days=contract.original_duration_days, amount=contract.initial_amount, currency=contract.currency)


def get_extension_terms(*, customer_id, contract_id):
    return _extension_terms(get_contract(customer_id=customer_id, contract_id=contract_id))


def reserve_extension(*, contract_id, operation_id, expected_current_end_at, new_end_at, amount):
    _operation_ref(operation_id)
    contract = _locked(contract_id)
    _same_amount(contract, amount)
    if (contract.pending_kind == Pending.EXTENSION and contract.pending_operation_ref == operation_id
            and contract.pending_old_end_at == expected_current_end_at and contract.pending_new_end_at == new_end_at):
        return contract
    active_customer(contract.customer_id)
    terms = _extension_terms(contract)
    if terms["old_end_at"] != expected_current_end_at or terms["new_end_at"] != new_end_at:
        raise ContractError("conflict", "Расчёт продления изменился.")
    return save_contract(contract, event="extension_reserved", operation_ref=operation_id, pending_kind=Pending.EXTENSION,
                         pending_operation_ref=operation_id, pending_old_end_at=expected_current_end_at,
                         pending_new_end_at=new_end_at)


def release_extension(*, contract_id, operation_id):
    contract = _locked(contract_id)
    _same_pending(contract, Pending.EXTENSION, operation_id)
    return save_contract(contract, event="extension_released", operation_ref=operation_id, **CLEAR_PENDING)


def apply_extension(*, contract_id, operation_id, extension_id, expected_current_end_at, new_end_at, amount, resolved_at):
    _operation_ref(operation_id)
    _operation_ref(extension_id)
    contract = _locked(contract_id)
    _same_amount(contract, amount)
    _resolution_time(contract, resolved_at)
    if contract.last_applied_extension_ref == extension_id:
        last_application = contract.transitions.filter(event="extension_applied").order_by("-occurred_at", "-pk").first()
        if (contract.current_end_at == new_end_at
                and contract.current_end_at - timedelta(days=contract.original_duration_days) == expected_current_end_at
                and last_application is not None and last_application.operation_ref == operation_id
                and last_application.resolved_at == resolved_at):
            return contract
        raise ContractError("conflict", "Параметры уже применённого продления отличаются.")
    _same_pending(contract, Pending.EXTENSION, operation_id)
    if (contract.current_end_at != expected_current_end_at or contract.pending_old_end_at != expected_current_end_at
            or contract.pending_new_end_at != new_end_at or contract.total_paid_amount + amount > MAX_AMOUNT):
        raise ContractError("conflict", "Параметры продления не соответствуют резерву.")
    return save_contract(contract, event="extension_applied", operation_ref=operation_id, resolved_at=resolved_at,
                         current_end_at=new_end_at, total_paid_amount=contract.total_paid_amount + amount,
                         last_applied_extension_ref=extension_id, **CLEAR_PENDING)
