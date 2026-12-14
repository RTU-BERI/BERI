from django.db import models

from apps.periods import period_constraints
from .validators import validate_inventory_code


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
        "pickup_points.PickupPoint", on_delete=models.PROTECT, null=True, blank=True,
        related_name="product_items")
    inventory_code = models.CharField(
        max_length=100, unique=True, validators=[validate_inventory_code]
    )
    status = models.CharField(max_length=20, choices=Status.choices)
    status_reason = models.TextField(null=True, blank=True)
    status_changed_at = models.DateTimeField(editable=False, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "product_item"
        base_manager_name = "objects"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                                   status__in=[ "available", "reserved", "rented", "unavailable", "retired", ]),
                name="product_item_status_valid",
            ),
        ]


class ProductItemLocationHistory(models.Model):
    id = models.BigAutoField(primary_key=True)
    product_item = models.ForeignKey(
        ProductItem, on_delete=models.PROTECT, related_name="location_history")
    pickup_point = models.ForeignKey(
        "pickup_points.PickupPoint", on_delete=models.PROTECT, related_name="item_location_history")
    valid_from = models.DateTimeField()
    valid_to = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "product_item_location_history"
        base_manager_name = "objects"
        constraints = period_constraints("product_item", "product_item_location")
