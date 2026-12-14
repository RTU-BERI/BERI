from django.contrib import admin

from apps.accounts.admin import SuperuserOnly
from .models import ProductItem
from .services import create_item


@admin.register(ProductItem)
class ProductItemAdmin(SuperuserOnly, admin.ModelAdmin):
    fields = ("product", "pickup_point", "inventory_code", "status", "status_changed_at")
    list_display = ("inventory_code", "product", "pickup_point", "status")
    readonly_fields = ("status", "status_changed_at")

    def has_change_permission(self, request, obj=None):
        return False

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "pickup_point":
            kwargs["required"] = True
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        item = create_item(product=obj.product, pickup_point=obj.pickup_point,
                           inventory_code=obj.inventory_code, status=ProductItem.Status.AVAILABLE)
        obj.pk = item.pk
        obj.refresh_from_db()
