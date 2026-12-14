"""Transactional creation and expiry of reservations on PostgreSQL."""

from datetime import datetime, timedelta
from uuid import UUID

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, models, transaction
from django.utils import timezone

from apps.accounts.models import Account
from apps.catalog.models import Product
from apps.inventory.models import ProductItem
from apps.payments.services import has_open_debt, lock_default_payment_method
from apps.pickup_points.models import PickupPoint
from apps.rentals.models import Rental
from apps.notifications.models import Notification
from apps.notifications.services import create_notification

from .models import Reservation, ReservationItemAssignment

RESERVATION_DURATION = timedelta(minutes=60)
MAX_BIGINT_ID = (1 << 63) - 1


class ReservationConflict(Exception):
    """The reservation request conflicts with persisted state."""


class ReservationEligibilityError(ReservationConflict):
    """The customer's financial state prevents a new booking."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _check_booking_eligibility(customer_id: UUID):
    if has_open_debt(customer_id):
        raise ReservationEligibilityError("open_debt", "Чтобы забронировать товар, погасите задолженность.")
    try:
        method = lock_default_payment_method(customer_id)
    except ValidationError:
        method = None
    if method is None:
        raise ReservationEligibilityError(
            "payment_method_required",
            "Для бронирования требуется активное подтверждённое платёжное средство по умолчанию.",
        )


def available_items(product_id, pickup_point_id):
    """Одинаковое правило выбора для новой брони и замены."""
    assigned = ReservationItemAssignment.objects.filter(released_at__isnull=True)
    rented = Rental.objects.filter(status=Rental.Status.ACTIVE)
    return ProductItem.objects.filter(
        product_id=product_id, pickup_point_id=pickup_point_id, status=ProductItem.Status.AVAILABLE,
    ).exclude(pk__in=assigned.values("product_item_id")).exclude(
        pk__in=rented.values("product_item_id")
    ).order_by("pk")


def _validate_target(model, pk, field):
    if type(pk) is not int or not 1 <= pk <= MAX_BIGINT_ID or not model.objects.filter(pk=pk).exists():
        raise ValidationError({field: "Укажите существующий объект."})


def _set_item_status(item, status, now, *, reason=None):
    # Сервис уже заблокировал экземпляр. Место и история не меняются.
    item.status = status
    item.status_reason = reason
    item.status_changed_at = now
    models.Model.save(item, update_fields=("status", "status_reason", "status_changed_at", "updated_at"))


@transaction.atomic
def create_reservation(*, customer_account_id: UUID, product_id: int,
                       pickup_point_id: int, request_id: UUID) -> Reservation:
    if not isinstance(customer_account_id, UUID):
        raise PermissionDenied("Для бронирования нужен активный аккаунт клиента.")
    if not isinstance(request_id, UUID):
        raise ValidationError({"request_id": "Укажите UUID запроса."})

    account = Account.objects.select_for_update(no_key=True).filter(
        pk=customer_account_id, is_active=True, account_type=Account.AccountType.CUSTOMER,
    ).first()
    if not account:
        raise PermissionDenied("Для бронирования нужен активный аккаунт клиента.")
    _validate_target(Product, product_id, "product_id")
    _validate_target(PickupPoint, pickup_point_id, "pickup_point_id")

    # Точный повтор не зависит от нового остатка, долга или состояния брони.
    existing = Reservation.objects.select_related("initial_product_item").filter(pk=request_id).first()
    if existing:
        if (existing.customer_account_id == account.pk and existing.pickup_point_id == pickup_point_id
                and existing.initial_product_item.product_id == product_id):
            return existing
        raise ReservationConflict("UUID запроса уже использован.")

    _check_booking_eligibility(account.pk)
    item = available_items(product_id, pickup_point_id).select_for_update().first()
    if item is None:
        raise ReservationConflict("В этом пункте выдачи нет свободных экземпляров.")

    now = timezone.now()
    reservation = Reservation(
        id=request_id, customer_account=account, pickup_point_id=pickup_point_id,
        initial_product_item=item, assigned_product_item=item, status=Reservation.Status.ACTIVE,
        created_at=now, expires_at=now + RESERVATION_DURATION,
    )
    assignment = ReservationItemAssignment(
        reservation=reservation, product_item=item, sequence_no=1, assigned_at=now,
    )
    try:
        models.Model.save(reservation, force_insert=True)
        models.Model.save(assignment, force_insert=True)
    except IntegrityError as error:
        constraint = getattr(getattr(error.__cause__, "diag", None), "constraint_name", None)
        if constraint == "product_item_one_open_assignment":
            raise ReservationConflict("Экземпляр уже закреплён за другой бронью.") from error
        if constraint == "reservation_pkey":
            raise ReservationConflict("UUID запроса уже использован.") from error
        raise
    _set_item_status(item, ProductItem.Status.RESERVED, now)
    create_notification(
        account_id=account.pk, notification_type=Notification.Type.RESERVATION_CONFIRMED,
        title="Reservation confirmed", message="Your reservation has been successfully created.",
        event_key=f"reservation:{reservation.pk}:confirmed",
        related_object_type="reservation", related_object_id=reservation.pk,
    )
    return reservation


def is_reservation_active(
    reservation: Reservation, *, at: datetime | None = None
) -> bool:
    """Check the status and deadline on a fresh record, under the caller's write locks."""
    at = timezone.now() if at is None else at
    return (
        reservation.status == Reservation.Status.ACTIVE and at < reservation.expires_at
    )


def expire_reservation(reservation_id: UUID) -> bool:
    """Close a due reservation and its open assignment once."""
    return _close_reservation(reservation_id, expired=True)


def cancel_reservation(reservation_id: UUID) -> bool:
    """Cancel an active reservation before its deadline."""
    return _close_reservation(reservation_id, expired=False)


@transaction.atomic
def _close_reservation(reservation_id, *, expired):
    candidates = Reservation.objects.filter(pk=reservation_id, status=Reservation.Status.ACTIVE)
    if expired:
        candidates = candidates.filter(expires_at__lte=timezone.now())
    candidate = candidates.values("assigned_product_item_id").first()
    if candidate is None:
        return False
    item_id = candidate["assigned_product_item_id"]

    # Other assignment writers acquire their locks in the same order.
    item = ProductItem.objects.select_for_update().filter(pk=item_id).first()
    reservation = Reservation.objects.select_for_update().get(pk=reservation_id)
    now = timezone.now()
    if reservation.status != Reservation.Status.ACTIVE:
        return False
    if expired and reservation.expires_at > now:
        return False
    if not expired and reservation.expires_at <= now:
        raise ReservationConflict("Срок бронирования истёк.")

    if item is None or reservation.assigned_product_item_id != item.pk:
        raise ValidationError("Не удалось подтвердить назначенный экземпляр.")

    assignment = ReservationItemAssignment.objects.select_for_update().filter(
        reservation=reservation, product_item=item, released_at__isnull=True,
    ).first()
    if (not assignment or assignment.assigned_at > now
            or item.pickup_point_id != reservation.pickup_point_id
            or item.status not in {ProductItem.Status.RESERVED, ProductItem.Status.UNAVAILABLE}
            or Rental.objects.filter(product_item=item, status=Rental.Status.ACTIVE).exists()):
        raise ValidationError("Состояние экземпляра или назначения расходится с бронью.")

    assignment.released_at = now
    models.Model.save(assignment, update_fields=("released_at",))
    reservation.completed_at = now
    if expired:
        reservation.status = Reservation.Status.EXPIRED
        models.Model.save(reservation, update_fields=("status", "completed_at"))
        create_notification(
            account_id=reservation.customer_account_id,
            notification_type=Notification.Type.RESERVATION_EXPIRED,
            title="Reservation expired",
            message="Your reservation period has expired.",
            event_key=f"reservation:{reservation.pk}:expired",
            related_object_type="reservation",
            related_object_id=reservation.pk,
        )
    else:
        reservation.status = Reservation.Status.CANCELLED
        reservation.cancelled_at = now
        models.Model.save(reservation, update_fields=("status", "cancelled_at", "completed_at"))

    # Closing an assignment does not make a damaged item available.
    if item.status == ProductItem.Status.RESERVED:
        _set_item_status(item, ProductItem.Status.AVAILABLE, now)
    return True
