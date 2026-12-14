from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import ProductItem, ProductItemLocationHistory


def current_location(item):
    opened = item.location_history.filter(valid_to=None).first()
    if (opened.pickup_point_id if opened else None) != item.pickup_point_id:
        raise ValidationError("Текущий пункт не совпадает с историей.")
    return opened


@transaction.atomic
def create_item(*, product, inventory_code, status, pickup_point=None, status_reason=None):
    if status not in ("available", "unavailable", "retired"):
        raise ValidationError("Недопустимый начальный статус.")
    item = ProductItem(product=product, inventory_code=inventory_code, status=status,
                       status_changed_at=timezone.now(), status_reason=status_reason)
    item.full_clean()
    item.save()
    return set_location(item, pickup_point) if pickup_point else item


@transaction.atomic
def set_location(item, pickup_point):
    item = ProductItem.objects.select_for_update().get(pk=item.pk)
    opened = current_location(item)
    if item.pickup_point == pickup_point:
        return item
    if (item.status in ("reserved", "rented") or item.reservation_assignments.filter(released_at=None).exists()
            or item.rentals.filter(status="active").exists()):
        raise ValidationError("Занятый экземпляр перемещать нельзя.")
    now = timezone.now()
    if opened:
        opened.valid_to = now
        opened.save(update_fields=["valid_to"])
    if pickup_point:
        ProductItemLocationHistory.objects.create(product_item=item, pickup_point=pickup_point, valid_from=now)
    item.pickup_point = pickup_point
    item.save(update_fields=["pickup_point", "updated_at"])
    return item
