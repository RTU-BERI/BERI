"""Confirm a physical return and preserve the inspection and pricing history."""

from uuid import UUID
from functools import partial
from apps.payments.services import initial_payment

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, OperationalError, models, transaction
from django.utils import timezone

from apps.accounts.access import require_physical_access
from apps.catalog.models import Product
from apps.inventory.models import ProductItem, _location_state
from apps.reservations.models import Reservation, ReservationItemAssignment
from apps.reservations.services import ReservationConflict, _set_item_status
from .models import Inspection, Rental
from .pricing import calculate_rental_cost
from apps.notifications.models import Notification
from apps.notifications.services import create_notification
from .services import (
    INSPECT_PERMISSIONS,
    _database_conflict,
    _lock_employee,
    _normalize_observation,
    _save_observation,
    _validate_missing_components,
)


RETURN_PERMISSIONS = INSPECT_PERMISSIONS + (
    "rentals.change_rental",
    "inventory.change_productitem",
)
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


def _validate_active_return(rental, reservation, item, now):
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
        _location_state(item, list(item.location_history.all()), now)
    except ValidationError as error:
        raise ReservationConflict("Местоположение экземпляра не согласовано с историей.") from error


def complete_return(
    *, actor_account_id, rental_id, condition_ok, completeness_ok, comment=None, problems=None,
):
    """Record one inspection and close one rental, or return the exact replay."""
    if not isinstance(actor_account_id, UUID) or not isinstance(rental_id, UUID):
        raise PermissionDenied("Нужен удостоверенный сотрудник и UUID аренды.")
    problems = [] if problems is None else problems
    observation = dict(condition_ok=condition_ok, completeness_ok=completeness_ok, comment=comment)

    try:
        with transaction.atomic():
            employee = _lock_employee(actor_account_id)
            snapshot = Rental.objects.filter(pk=rental_id).values(
                "product_item_id", "product_item__product_id", "reservation__pickup_point_id",
            ).first()
            if snapshot is None:
                raise ReservationConflict("Аренда не найдена.")
            point_id = snapshot["reservation__pickup_point_id"]
            required_permissions = RETURN_PERMISSIONS
            if problems:
                required_permissions += (RETURN_PROBLEM_PERMISSION,)
            require_physical_access(employee.account, point_id, required_permissions)
            normalized, missing = _normalize_observation(**observation, problems=problems)

            # Catalogue writers lock Product before changing its components.
            product = Product.objects.select_for_update(no_key=True).get(
                pk=snapshot["product_item__product_id"],
            )
            item = ProductItem.objects.select_for_update().get(pk=snapshot["product_item_id"])
            # Inventory writers take Item first. Billing locks Rental with joins,
            # so don't acquire a Reservation lock before waiting for Rental.
            rental = Rental.objects.select_for_update().get(pk=rental_id)
            reservation = rental.reservation
            require_physical_access(employee.account, reservation.pickup_point_id, required_permissions)
            if rental.product_item_id != item.pk or item.product_id != product.pk:
                raise ReservationConflict("Экземпляр аренды изменился. Обновите данные.")
            if rental.status == Rental.Status.COMPLETED:
                return _replay(rental, employee, observation, normalized)

            ended_at = timezone.now()
            _validate_active_return(rental, reservation, item, ended_at)
            _validate_missing_components(product.pk, missing)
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
            models.Model.save(
                rental, update_fields=("ended_at", "ended_by_employee", "final_amount", "status"),
            )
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
    except (OperationalError, IntegrityError) as error:
        _database_conflict(error)
