"""State predicates, advisory lock and private persistence shared by P1 writers."""

from datetime import timedelta

from django.db import connection, models
from django.db.transaction import TransactionManagementError
from django.utils import timezone

from apps.academic_support import MAX_AMOUNT
from apps.payments.privacy import private_queries
from apps.rentals.models import Rental
from apps.reservations.models import Reservation

from .models import RentalContract, RentalContractTransition


class ContractError(Exception):
    def __init__(self, code, message):
        self.code = code
        self.message = message
        super().__init__(message)


def academic_mutation_lock():
    """Take the shared lock first in the caller's outer PostgreSQL transaction."""
    if connection.vendor != "postgresql" or not connection.in_atomic_block:
        raise TransactionManagementError("Academic mutations require PostgreSQL atomic().")
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(42612026, 1)")


def reservation_contract(reservation_id):
    return RentalContract.objects.select_for_update().filter(reservation_id=reservation_id).first()


def can_start_payment(contract, reservation, now):
    return (contract.status == RentalContract.Status.AWAITING_PAYMENT
            and reservation.status == Reservation.Status.ACTIVE and now < reservation.expires_at)


def can_issue(contract, now):
    return (contract.status == RentalContract.Status.PAID and now < contract.current_end_at
            and not contract.requires_attention)


def can_extend(contract, now):
    return (contract.status == RentalContract.Status.ACTIVE and not contract.requires_attention
            and contract.pending_operation_ref is None and now < contract.current_end_at
            and contract.total_paid_amount + contract.initial_amount <= MAX_AMOUNT)


def save_contract(contract, *, event=None, status=None, operation_ref=None, resolved_at=None, **changes):
    """Write state and its audit row in the same transaction via a trusted P1 caller."""
    old_status = "" if contract._state.adding else contract.status
    now = timezone.now()
    if not contract._state.adding:
        # Keep audit order deterministic even when consecutive events share the clock tick.
        now = max(now, contract.updated_at + timedelta(microseconds=1))
    if status is not None:
        changes["status"] = status
    for field, value in changes.items():
        setattr(contract, field, value)
    contract.updated_at = now
    if contract._state.adding:
        # The INSERT carries personal snapshots that must stay out of Django SQL tracing.
        with private_queries("default"):
            models.Model.save(contract, force_insert=True)
    else:
        models.Model.save(contract, update_fields=("updated_at", *changes))
    if event:
        entry = RentalContractTransition(
            contract=contract, event=event, from_status=old_status, to_status=contract.status,
            occurred_at=now, operation_ref=operation_ref, resolved_at=resolved_at,
        )
        models.Model.save(entry, force_insert=True)
    return contract


def cancel_unpaid(contract, *, at, event):
    if contract is not None:
        save_contract(contract, status=RentalContract.Status.CANCELLED, cancelled_at=at, event=event)


def mark_attention(contract, reason):
    if not contract.requires_attention:
        save_contract(contract, event="attention_required", requires_attention=True, attention_reason=reason)


def activate_contract(*, contract_id, rental_id):
    academic_mutation_lock()
    rental = Rental.objects.get(pk=rental_id)
    contract = reservation_contract(rental.reservation_id)
    if (contract is None or contract.pk != contract_id or not can_issue(contract, rental.started_at)
            or rental.status != Rental.Status.ACTIVE or rental.started_at < contract.paid_at
            or rental.tariff_id != contract.tariff_id or rental.hourly_rate_applied != contract.hourly_rate_applied
            or rental.payment_method_id != contract.payment_method_id
            or rental.reservation.status != Reservation.Status.FULFILLED
            or rental.product_item_id != rental.reservation.assigned_product_item_id
            or rental.started_by_employee.pickup_point_id != rental.reservation.pickup_point_id):
        raise ContractError("invalid_state", "Договор и выдача не согласованы.")
    return save_contract(contract, status=RentalContract.Status.ACTIVE, event="issued",
                         rental_id=rental.pk, activated_at=rental.started_at)


def complete_contract(*, contract_id, rental_id):
    academic_mutation_lock()
    rental = Rental.objects.get(pk=rental_id)
    contract = reservation_contract(rental.reservation_id)
    if (contract is None or contract.pk != contract_id or contract.rental_id != rental.pk
            or contract.status != RentalContract.Status.ACTIVE or contract.pending_operation_ref is not None
            or rental.status != Rental.Status.COMPLETED or rental.final_amount != contract.total_paid_amount
            or rental.ended_at < contract.activated_at
            or rental.ended_by_employee.pickup_point_id != rental.reservation.pickup_point_id):
        raise ContractError("invalid_state", "Договор и возврат не согласованы.")
    return save_contract(contract, status=RentalContract.Status.COMPLETED, event="returned",
                         completed_at=rental.ended_at)
