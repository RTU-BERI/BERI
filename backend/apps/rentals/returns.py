"""Confirm a physical return and preserve the inspection and pricing history."""

from functools import partial
from apps.payments.services import initial_payment

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.permissions import require_physical_access
from apps.accounts.models import Account
from apps.inventory.models import ProductItem
from apps.inventory.services import current_location
from apps.reservations.models import Reservation, ReservationItemAssignment
from apps.reservations.services import ReservationConflict, _set_item_status
from .models import Inspection, Rental
from .pricing import calculate_rental_cost
from apps.notifications.models import Notification
from apps.notifications.services import create_notification
from .services import (
    INSPECT_PERMISSIONS,
    _normalize_observation,
    _save_observation,
    _validate_missing_components,
)


RETURN_PERMISSIONS = INSPECT_PERMISSIONS + ("rentals.change_rental", "inventory.change_productitem")
RETURN_PROBLEM_PERMISSION = "rentals.add_inspectionproblem"


def returned_item_status(inspection):
    """Derive the historical post-return status even if the item is rented again."""
    if inspection.condition_ok and inspection.completeness_ok:
        return ProductItem.Status.AVAILABLE
    return ProductItem.Status.UNAVAILABLE


def _replay(rental, employee, observation, problems):
    inspection = Inspection.objects.filter(
        rental=rental, inspection_type=Inspection.Type.RETURN,
    ).first()
    if (
        inspection is None
        or rental.ended_by_employee_id != employee.pk
        or inspection.employee_id != employee.pk
        or inspection.product_item_id != rental.product_item_id
        or inspection.inspected_at != rental.ended_at
        or any(getattr(inspection, field) != value for field, value in observation.items())
        or list(inspection.problems.order_by("pk").values(
            "problem_type", "description", "product_component_id", "missing_quantity",
        )) != problems
    ):
        raise ReservationConflict("Аренда уже завершена с другими данными возврата.")
    return rental, inspection, False


def _validate_active_return(rental, reservation, item):
    if (
        rental.status != Rental.Status.ACTIVE
        or reservation.status != Reservation.Status.FULFILLED
        or reservation.assigned_product_item_id != item.pk
        or reservation.pickup_point_id != item.pickup_point_id
        or item.status != ProductItem.Status.RENTED
        or ReservationItemAssignment.objects.filter(
            product_item=item, released_at__isnull=True,
        ).exists()
        or Inspection.objects.filter(rental=rental, inspection_type=Inspection.Type.RETURN).exists()
    ):
        raise ReservationConflict("Аренда или экземпляр находятся в недопустимом для возврата состоянии.")
    try:
        # Location writers hold this same item lock before changing its history.
        current_location(item)
    except ValidationError as error:
        raise ReservationConflict("Местоположение экземпляра не согласовано с историей.") from error


@transaction.atomic
def complete_return(*, actor_account_id, rental_id, condition_ok, completeness_ok, comment=None, problems=None):
    rental = Rental.objects.select_for_update().get(pk=rental_id)
    reservation = rental.reservation
    actor = Account.objects.get(pk=actor_account_id)
    permissions = RETURN_PERMISSIONS + ((RETURN_PROBLEM_PERMISSION,) if problems else ())
    employee = require_physical_access(actor, reservation.pickup_point_id, permissions)
    observation = dict(condition_ok=condition_ok, completeness_ok=completeness_ok, comment=comment)
    normalized, missing = _normalize_observation(**observation, problems=problems or [])
    if rental.status == "completed":
        return _replay(rental, employee, observation, normalized)

    item = ProductItem.objects.select_for_update().get(pk=rental.product_item_id)
    ended_at = timezone.now()
    _validate_active_return(rental, reservation, item)
    _validate_missing_components(item.product_id, missing)
    try:
        final_amount = calculate_rental_cost(
            rental.started_at, ended_at, rental.hourly_rate_applied,
        )
    except ValueError as error:
        raise ReservationConflict("Не удалось рассчитать итоговую стоимость аренды.") from error

    inspection = _save_observation(Inspection(
        rental=rental, product_item=item, employee=employee,
        inspection_type=Inspection.Type.RETURN, inspected_at=ended_at, **observation,
    ), normalized)
    rental.ended_at = ended_at
    rental.ended_by_employee = employee
    rental.final_amount = final_amount
    rental.status = Rental.Status.COMPLETED
    rental.save(update_fields=("ended_at", "ended_by_employee", "final_amount", "status"))
    item_status = returned_item_status(inspection)
    reason = "return_inspection_failed" if item_status == ProductItem.Status.UNAVAILABLE else None
    _set_item_status(item, item_status, ended_at, reason=reason)
    create_notification(
        account_id=reservation.customer_account_id,
        notification_type=Notification.Type.RENTAL_RETURNED,
        title="Rental returned",
        message="Your rental has been successfully returned.",
        event_key=f"rental:{rental.pk}:returned",
        related_object_type="rental",
        related_object_id=rental.pk,
    )
    transaction.on_commit(partial(initial_payment, rental.pk))
    return rental, inspection, True
