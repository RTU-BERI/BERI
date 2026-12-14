from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

from apps.model_writes import (
    ServiceRecord, ValidatedQuerySet, period_constraints, validate_period,
    _full_clean_using,
    _save_options,
    _stored_instance,
    _validation_database,
)

from .validators import validate_inventory_code


def _location_state(item, histories, now):
    """Check existing state; never infer or repair missing location data."""
    for name in ("created_at", "updated_at", "status_changed_at"):
        value = getattr(item, name)
        if value is None or timezone.is_naive(value) or value > now:
            raise ValidationError({"pickup_point": "The item has invalid source timestamps."})
    previous = None
    for row in sorted(histories, key=lambda entry: (entry.valid_from, entry.pk)):
        start, end = row.valid_from, row.valid_to
        if timezone.is_naive(start) or not item.created_at <= start <= now:
            raise ValidationError({"pickup_point": "Location history has invalid source times."})
        if end is not None and (timezone.is_naive(end) or not start < end <= now):
            raise ValidationError({"pickup_point": "Location history has invalid source times."})
        if previous and (previous.valid_to is None or previous.valid_to > start):
            raise ValidationError({"pickup_point": "The source location periods overlap."})
        previous = row
    # После проверки непересечения только последний период может оставаться открытым.
    opened = previous if previous and previous.valid_to is None else None
    if item.pickup_point_id != (opened.pickup_point_id if opened else None):
        raise ValidationError({"pickup_point": "The current point and open history disagree."})
    return opened


class ProductItem(models.Model):
    class Status(models.TextChoices):
        AVAILABLE = "available", "Available"
        RESERVED = "reserved", "Reserved"
        RENTED = "rented", "Rented"
        UNAVAILABLE = "unavailable", "Unavailable"
        RETIRED = "retired", "Retired"

    id = models.BigAutoField(primary_key=True)
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="items")
    pickup_point = models.ForeignKey(
        "pickup_points.PickupPoint",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="product_items",
    )
    inventory_code = models.CharField(
        max_length=100, unique=True, validators=[validate_inventory_code]
    )
    status = models.CharField(max_length=20, choices=Status.choices)
    status_reason = models.TextField(null=True, blank=True)
    status_changed_at = models.DateTimeField(editable=False, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ValidatedQuerySet.as_manager()

    class Meta:
        db_table = "product_item"
        base_manager_name = "objects"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    status__in=[
                        "available", "reserved", "rented",
                        "unavailable", "retired",
                    ]
                ),
                name="product_item_status_valid",
            ),
        ]

    def clean(self):
        super().clean()
        using = _validation_database(self)
        stored = _stored_instance(self, using)
        errors = {}
        if stored is None:
            if not self._state.adding:
                raise ValidationError("The saved item no longer exists.")
            if self.pickup_point_id is not None:
                errors["pickup_point"] = "Use create_item for placement."
            if self.status not in {
                self.Status.AVAILABLE,
                self.Status.UNAVAILABLE,
                self.Status.RETIRED,
            }:
                errors["status"] = "Choose an explicit initial status."
            if self.status_changed_at is not None:
                errors["status_changed_at"] = "Creation time is server-only."
        else:
            for name in (
                "inventory_code", "status", "status_changed_at", "created_at"
            ):
                if getattr(self, name) != getattr(stored, name):
                    errors[name] = "This saved inventory field is immutable."
            if self.pickup_point_id != stored.pickup_point_id:
                errors["pickup_point"] = "Use set_location for placement."
            if self.product_id != stored.product_id and (
                stored.reservation_assignments.using(using).exists()
                or stored.rentals.using(using).exists() or stored.inspections.using(using).exists()
            ):
                errors["product"] = "An item with operational history cannot change product."
            _location_state(stored, stored.location_history.using(using), timezone.now())
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        using, options = _save_options(self, args, kwargs)
        if options.get("update_fields") == frozenset():
            return
        with transaction.atomic(using=using):
            creating = _stored_instance(self, using, lock=True) is None
            _full_clean_using(self, using)
            if creating:
                self.status_changed_at = timezone.now()
            try:
                return super().save(**options)
            except Exception:
                if creating:
                    self.status_changed_at = None
                raise


class ProductItemLocationHistory(ServiceRecord):
    id = models.BigAutoField(primary_key=True)
    product_item = models.ForeignKey(
        ProductItem,
        on_delete=models.PROTECT,
        related_name="location_history",
    )
    pickup_point = models.ForeignKey(
        "pickup_points.PickupPoint",
        on_delete=models.PROTECT,
        related_name="item_location_history",
    )
    valid_from = models.DateTimeField()
    valid_to = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "product_item_location_history"
        base_manager_name = "objects"
        constraints = period_constraints("product_item", "product_item_location")

    def clean(self):
        validate_period(self, ("product_item", "pickup_point"))
