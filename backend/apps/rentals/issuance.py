from django.db import models, transaction
from django.utils import timezone

from apps.accounts.models import Account
from apps.catalog.models import ProductTariff
from apps.inventory.models import ProductItem
from apps.notifications.models import Notification
from apps.notifications.services import create_notification
from apps.payments.services import has_open_debt, lock_default_payment_method
from apps.reservations.models import Reservation
from apps.reservations.services import ReservationConflict, _set_item_status, is_reservation_active
from .models import Rental
from .services import _active_item, _booking, _existing_inspection


ISSUE_PERMISSIONS = (
    "rentals.add_rental", "reservations.change_reservation",
    "reservations.change_reservationitemassignment", "inventory.change_productitem",
)


@transaction.atomic
def start_rental(*, actor_account_id, reservation_id, expected_assignment_id):
    customer = Account.objects.select_for_update(of=("self",)).get(reservations__pk=reservation_id)
    employee, reservation, assignment = _booking(
        actor_account_id, reservation_id, expected_assignment_id, ISSUE_PERMISSIONS)
    if reservation.status == "fulfilled":
        rental = reservation.rental
        if rental.started_by_employee != employee or rental.product_item_id != assignment.product_item_id:
            raise ReservationConflict("Выдача уже выполнена с другими данными.")
        return rental, False

    item = _active_item(reservation, assignment)
    inspection = _existing_inspection(reservation, item)
    if not inspection or not inspection.condition_ok or not inspection.completeness_ok or inspection.problems.exists():
        raise ReservationConflict("Нужен положительный осмотр текущего экземпляра.")
    if not customer.is_active or customer.account_type != "customer" or has_open_debt(customer.pk):
        raise ReservationConflict("Проверьте аккаунт и долг клиента.")
    method = lock_default_payment_method(customer.pk)
    if not method:
        raise ReservationConflict("Требуется основное средство оплаты.")
    now = timezone.now()
    if not is_reservation_active(reservation, at=now):
        raise ReservationConflict("Срок брони истёк.")
    tariff = ProductTariff.objects.filter(
        models.Q(valid_to__isnull=True) | models.Q(valid_to__gt=now),
        product_id=item.product_id, valid_from__lte=now,
    ).first()
    if not tariff:
        raise ReservationConflict("Нет действующего тарифа.")

    rental = Rental(reservation=reservation, product_item=item, payment_method=method,
        tariff=tariff, hourly_rate_applied=tariff.hourly_rate,
        started_by_employee=employee, started_at=now, status=Rental.Status.ACTIVE)
    rental.save(force_insert=True)
    reservation.status = Reservation.Status.FULFILLED
    reservation.completed_at = now
    reservation.save(update_fields=("status", "completed_at"))
    assignment.released_at = now
    assignment.save(update_fields=("released_at",))
    _set_item_status(item, ProductItem.Status.RENTED, now)
    create_notification(
        account_id=customer.pk,
        notification_type=Notification.Type.RENTAL_ISSUED,
        title="Rental issued",
        message="Your rental has been successfully issued.",
        event_key=f"rental:{rental.pk}:issued",
        related_object_type="rental",
        related_object_id=rental.pk,
    )
    return rental, True
