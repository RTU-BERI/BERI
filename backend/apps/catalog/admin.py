from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError, router, transaction
from django.http import HttpResponseRedirect
from django.urls import reverse

from .models import (
    AttributeDefinition,
    CategoryAttribute,
    Product,
    ProductAttributeValue,
    ProductCategory,
    ProductComponent,
    ProductTariff,
)


class CatalogAdmin(admin.ModelAdmin):
    """Render a failed POST as an invalid form after Django's atomic rollback.

    The second rendering pass deliberately cannot save: its form clean raises
    the recorded error. No raw SQL/driver diagnostics are returned to the user.
    """

    actions = None
    allow_delete = True

    def has_delete_permission(self, request, obj=None):
        return self.allow_delete and super().has_delete_permission(request, obj)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        field = super().formfield_for_foreignkey(db_field, request, **kwargs)
        if (
            field is not None
            and db_field.remote_field.model._meta.app_label == "catalog"
        ):
            if db_field.remote_field.model._meta.model_name == "categoryattribute":
                field.queryset = field.queryset.select_related(
                    "category", "attribute_definition"
                )
                field.label_from_instance = lambda obj: (
                    f"{obj.category.name}: {obj.attribute_definition.name} (#{obj.pk})"
                )
            else:
                field.label_from_instance = lambda obj: f"{obj.name} (#{obj.pk})"
        return field

    def get_form(self, request, obj=None, **kwargs):
        form_class = super().get_form(request, obj, **kwargs)
        error = getattr(request, "_catalog_write_error", None)
        if error is None:
            return form_class

        class FailedWriteForm(form_class):
            def clean(self):
                super().clean()
                raise ValidationError(error)

        return FailedWriteForm

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        try:
            return super().changeform_view(request, object_id, form_url, extra_context)
        except (ValidationError, IntegrityError) as error:
            if request.method != "POST":
                raise
            request._catalog_write_error = (
                error.messages
                if isinstance(error, ValidationError)
                else [
                    "Данные конфликтуют с другой записью. Обновите форму и повторите ввод."
                ]
            )
        try:
            return super().changeform_view(request, object_id, form_url, extra_context)
        finally:
            del request._catalog_write_error

    def delete_view(self, request, object_id, extra_context=None):
        try:
            return super().delete_view(request, object_id, extra_context)
        except (ValidationError, IntegrityError):
            if request.method != "POST":
                raise
            self.message_user(
                request,
                "Удаление запрещено: связанные данные изменились или защищены историей.",
                level=messages.ERROR,
            )
            return HttpResponseRedirect(
                reverse(
                    f"admin:{self.opts.app_label}_{self.opts.model_name}_changelist",
                    current_app=self.admin_site.name,
                )
            )

    lock_object_on_post = True

    def get_object(self, request, object_id, from_field=None):
        obj = super().get_object(request, object_id, from_field)
        using = router.db_for_write(self.model)
        if (
            obj is not None
            and request.method == "POST"
            and self.lock_object_on_post
            and transaction.get_connection(using).in_atomic_block
        ):
            return (
                self.model.objects.using(using)
                .select_for_update()
                .filter(pk=obj.pk)
                .first()
            )
        return obj


class ProductAttributeValueForm(forms.ModelForm):
    """Select the storage slot explicitly, preserving false/zero/empty text."""

    value_kind = forms.ChoiceField(
        label="Тип значения",
        choices=(("text", "Текст"), ("number", "Число"), ("boolean", "Да / Нет")),
        help_text="Выберите одно поле хранения. Это не словарь data_type.",
    )
    value_text = forms.CharField(required=False, strip=False, widget=forms.Textarea)
    value_boolean = forms.NullBooleanField(required=False)

    class Meta:
        model = ProductAttributeValue
        fields = (
            "product",
            "category_attribute",
            "value_kind",
            "value_text",
            "value_number",
            "value_boolean",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial["value_kind"] = next(
                kind
                for kind in ("text", "number", "boolean")
                if getattr(self.instance, "value_" + kind) is not None
            )

    def clean(self):
        cleaned = super().clean()
        kind = cleaned.get("value_kind")
        if kind not in {"text", "number", "boolean"}:
            return cleaned
        for other in {"text", "number", "boolean"} - {kind}:
            field = "value_" + other
            value = cleaned.get(field)
            if value is not None and not (other == "text" and value == ""):
                raise ValidationError("Заполните только выбранное поле значения.")
            cleaned[field] = None
        selected = "value_" + kind
        if cleaned.get(selected) is None and selected not in self.errors:
            self.add_error(selected, "Укажите выбранное значение.")
        return cleaned


@admin.register(ProductCategory)
class ProductCategoryAdmin(admin.ModelAdmin):
    """Manage categories with Django's existing model permissions."""

    list_display = ("id", "name")
    search_fields = ("name",)
    ordering = ("name", "id")


@admin.register(Product)
class ProductAdmin(CatalogAdmin):
    allow_delete = False
    list_display = ("id", "name", "category", "status", "updated_at")
    search_fields = ("name", "brand", "model")
    list_filter = ("category", "status")
    list_select_related = ("category",)
    ordering = ("name", "id")
    readonly_fields = ("created_at", "updated_at")

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        if obj and obj.attribute_values.exists():
            fields += ("category",)
        return fields


@admin.register(AttributeDefinition)
class AttributeDefinitionAdmin(CatalogAdmin):
    allow_delete = False
    list_display = ("id", "code", "name", "data_type")
    search_fields = ("code", "name")
    ordering = ("code", "id")

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and (
            obj is None or not obj.category_attributes.exists()
        )

    def save_model(self, request, obj, form, change):
        if change and obj.category_attributes.exists():
            raise ValidationError(
                "Используемое определение характеристики доступно только для чтения."
            )
        super().save_model(request, obj, form, change)


@admin.register(CategoryAttribute)
class CategoryAttributeAdmin(CatalogAdmin):
    allow_delete = False
    list_display = ("id", "category", "attribute_definition", "unit", "is_filterable")
    list_select_related = ("category", "attribute_definition")
    search_fields = (
        "category__name",
        "attribute_definition__name",
        "attribute_definition__code",
    )
    list_filter = ("category", "is_filterable")
    ordering = ("id",)

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and (
            obj is None or not obj.product_values.exists()
        )

    def save_model(self, request, obj, form, change):
        using = router.db_for_write(type(obj))
        with transaction.atomic(using=using):
            # Synchronize definition editing with its first assignment.
            AttributeDefinition.objects.using(using).select_for_update().get(
                pk=obj.attribute_definition_id
            )
            if change and obj.product_values.exists():
                raise ValidationError(
                    "Используемая характеристика категории доступна только для чтения."
                )
            super().save_model(request, obj, form, change)


@admin.register(ProductAttributeValue)
class ProductAttributeValueAdmin(CatalogAdmin):
    form = ProductAttributeValueForm
    list_display = (
        "id",
        "product",
        "category_attribute",
        "value_text",
        "value_number",
        "value_boolean",
    )
    list_select_related = ("product", "category_attribute__attribute_definition")
    search_fields = ("product__name", "category_attribute__attribute_definition__name")
    ordering = ("id",)


@admin.register(ProductComponent)
class ProductComponentAdmin(CatalogAdmin):
    # Component.save/delete acquire Product before Component themselves.
    lock_object_on_post = False
    list_display = ("id", "product", "name", "quantity")
    list_select_related = ("product",)
    search_fields = ("product__name", "name")
    ordering = ("product_id", "id")

    @staticmethod
    def _inspected(obj):
        return obj.product.items.filter(inspections__isnull=False).exists()

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and (
            obj is None or not self._inspected(obj)
        )

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and (
            obj is None or not self._inspected(obj)
        )


@admin.register(ProductTariff)
class ProductTariffAdmin(CatalogAdmin):
    allow_delete = False
    list_display = ("id", "product", "hourly_rate", "valid_from", "valid_to")
    list_select_related = ("product",)
    search_fields = ("product__name",)
    ordering = ("product_id", "-valid_from", "-id")
    readonly_fields = ("created_at",)

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and (
            obj is None or obj.valid_to is None
        )

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        if obj:
            fields += ("product", "hourly_rate", "valid_from")
        return fields
