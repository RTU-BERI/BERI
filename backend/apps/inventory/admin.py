"""Read-only business inspection; mutations remain in approved services."""
from django.contrib import admin

from apps.demo_admin import HistoryReadOnlyAdmin
from .models import ProductItem, ProductItemLocationHistory


@admin.register(ProductItem)
class ProductItemAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'product_id', 'pickup_point_id', 'inventory_code', 'status', 'status_reason', 'status_changed_at', 'created_at', 'updated_at')
    list_display = ('id', 'inventory_code', 'product_id', 'pickup_point_id', 'status')
    search_fields = ('inventory_code',)
    ordering = ("-pk",)


@admin.register(ProductItemLocationHistory)
class ProductItemLocationHistoryAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'product_item_id', 'pickup_point_id', 'valid_from', 'valid_to')
    list_display = ('id', 'product_item_id', 'pickup_point_id', 'valid_from', 'valid_to')
    ordering = ("-pk",)
