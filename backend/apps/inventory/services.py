"""Atomic placement; SQL/private writes can bypass synchronization."""

from django.core.exceptions import ValidationError
from django.db import models, router, transaction
from django.utils import timezone

from apps.catalog.models import Product
from apps.pickup_points.models import PickupPoint

from apps.model_writes import _full_clean_using
from .models import ProductItem, ProductItemLocationHistory, _location_state


def _insert_location_history(item, point, now, *, using):
    row = ProductItemLocationHistory(product_item=item, pickup_point=point, valid_from=now)
    _full_clean_using(row, using)
    models.Model.save(row, using=using, force_insert=True)


def _write_current_location(item, point, *, using):
    item.pickup_point = point
    models.Model.save(item, using=using, update_fields=["pickup_point", "updated_at"])


def _database(using, instance=None):
    return (
        using
        or getattr(getattr(instance, "_state", None), "db", None)
        or router.db_for_write(ProductItem)
    )


def _existing(model, value, using, field_name, *, lock=False):
    pk = value.pk if isinstance(value, model) else value
    try:
        rows = model.objects.using(using)
        return (rows.select_for_update() if lock else rows).get(pk=pk)
    except (model.DoesNotExist, ValidationError, ValueError, TypeError):
        raise ValidationError({field_name: "Choose an existing related object."}) from None


def create_item(
    *, product, inventory_code, status, pickup_point=None,
    status_reason=None, using=None
):
    using = _database(using, product)
    with transaction.atomic(using=using):
        product = _existing(Product, product, using, "product")
        item = ProductItem.objects.using(using).create(
            product=product,
            inventory_code=inventory_code,
            status=status,
            status_reason=status_reason,
        )
        if pickup_point is not None:
            return set_location(item, pickup_point, using=using)
        return item


def set_location(item, pickup_point, *, using=None):
    using = _database(using, item)
    with transaction.atomic(using=using):
        current = _existing(ProductItem, item, using, "product_item", lock=True)
        histories = current.location_history.using(using).select_for_update().order_by("valid_from", "pk")
        destination = (
            None if pickup_point is None
            else _existing(PickupPoint, pickup_point, using, "pickup_point")
        )
        histories = list(histories)
        now = timezone.now()
        opened = _location_state(current, histories, now)
        destination_id = None if destination is None else destination.pk
        if current.pickup_point_id == destination_id:
            return current
        # Записи бронирования и выдачи сначала блокируют этот же экземпляр.
        if (current.status in {ProductItem.Status.RESERVED, ProductItem.Status.RENTED}
                or current.reservation_assignments.using(using).filter(released_at__isnull=True).exists()
                or current.rentals.using(using).filter(status="active").exists()):
            raise ValidationError({"pickup_point": "An assigned or reserved item cannot move."})
        if opened is not None:
            if now <= opened.valid_from:
                raise ValidationError({"valid_to": "The new event must be later than placement."})
            opened.valid_to = now
            _full_clean_using(opened, using)
            models.Model.save(opened, using=using, update_fields=["valid_to"])
        if destination is not None:
            _insert_location_history(current, destination, now, using=using)
        _write_current_location(current, destination, using=using)
        current.refresh_from_db(using=using)
        _location_state(current, current.location_history.using(using), timezone.now())
        return current


def clear_location(item, *, using=None):
    return set_location(item, None, using=using)
