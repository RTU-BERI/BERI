from django.contrib import admin

from .models import (
    AttributeDefinition, CategoryAttribute, Product, ProductAttributeValue,
    ProductCategory, ProductComponent, ProductTariff,
)


class CatalogAdmin(admin.ModelAdmin):
    """Каталог готовит один администратор. Связи после создания фиксированы."""
    fixed = ()

    def get_readonly_fields(self, request, obj=None):
        return self.fixed if obj else ()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ProductCategory)
class CategoryAdmin(CatalogAdmin):
    list_display = ("id", "name")


@admin.register(Product)
class ProductAdmin(CatalogAdmin):
    list_display = ("name", "category", "status")
    search_fields = ("name", "brand")
    fixed = ("category",)


@admin.register(AttributeDefinition)
class DefinitionAdmin(CatalogAdmin):
    list_display = ("name", "code", "data_type")
    fixed = ("code", "data_type")


@admin.register(CategoryAttribute)
class AttributeAdmin(CatalogAdmin):
    list_display = ("category", "attribute_definition", "unit")
    fixed = ("category", "attribute_definition", "unit")


@admin.register(ProductAttributeValue)
class ValueAdmin(CatalogAdmin):
    list_display = ("product", "category_attribute", "value_text", "value_number", "value_boolean")
    fixed = ("product", "category_attribute")


@admin.register(ProductComponent)
class ComponentAdmin(CatalogAdmin):
    list_display = ("product", "name", "quantity")
    fixed = ("product",)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        kwargs["queryset"] = Product.objects.filter(items__isnull=True)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and (not obj or not obj.product.items.exists())


@admin.register(ProductTariff)
class TariffAdmin(CatalogAdmin):
    list_display = ("product", "hourly_rate", "valid_from", "valid_to")
    fixed = ("product", "hourly_rate", "valid_from")

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and (not obj or obj.valid_to is None)
