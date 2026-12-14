from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from apps.periods import period_constraints
from .validators import (MAX_HOURLY_RATE, validate_positive_hourly_rate, validate_product_status)


class ProductCategory(models.Model):
    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = "product_category"


class AttributeDefinition(models.Model):
    id = models.BigAutoField(primary_key=True)
    code = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=150)
    # The data-type vocabulary is deferred; there is no product default.
    data_type = models.CharField(max_length=20)

    def __str__(self):
        return self.name

    class Meta:
        db_table = "attribute_definition"


class Product(models.Model):
    id = models.BigAutoField(primary_key=True)
    category = models.ForeignKey(ProductCategory, on_delete=models.PROTECT, related_name="products")
    name = models.CharField(max_length=200)
    description = models.TextField()
    image_url = models.TextField(null=True, blank=True)
    brand = models.CharField(max_length=100, null=True, blank=True)
    model = models.CharField(max_length=100, null=True, blank=True)
    status = models.CharField(max_length=20, validators=[validate_product_status])
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = "product"
        base_manager_name = "objects"


class CategoryAttribute(models.Model):
    id = models.BigAutoField(primary_key=True)
    category = models.ForeignKey(
        ProductCategory, on_delete=models.PROTECT, related_name="category_attributes")
    attribute_definition = models.ForeignKey(
        AttributeDefinition, on_delete=models.PROTECT, related_name="category_attributes")
    unit = models.CharField(max_length=50, null=True, blank=True)
    is_filterable = models.BooleanField()

    def __str__(self):
        return f"{self.category} · {self.attribute_definition}"

    class Meta:
        db_table = "category_attribute"
        base_manager_name = "objects"
        constraints = [
            models.UniqueConstraint(
                fields=["category", "attribute_definition"],
                name="category_attribute_pair_unique",
            ),
        ]


class ProductAttributeValue(models.Model):
    id = models.BigAutoField(primary_key=True)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="attribute_values")
    category_attribute = models.ForeignKey(
        CategoryAttribute, on_delete=models.PROTECT, related_name="product_values")
    value_text = models.TextField(null=True, blank=True)
    value_number = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    value_boolean = models.BooleanField(null=True, blank=True)

    class Meta:
        db_table = "product_attribute_value"
        base_manager_name = "objects"
        constraints = [
            models.UniqueConstraint(
                fields=["product", "category_attribute"],
                name="product_attribute_value_pair_unique",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(value_text__isnull=False, value_number__isnull=True,
                             value_boolean__isnull=True)
                    | models.Q(value_text__isnull=True, value_number__isnull=False,
                               value_boolean__isnull=True)
                    | models.Q(value_text__isnull=True, value_number__isnull=True,
                               value_boolean__isnull=False)
                ),
                name="product_attribute_value_one_value",
            ),
        ]

    def clean(self):
        self.value_text = self.value_text or None
        values = (self.value_text, self.value_number, self.value_boolean)
        if sum(value is not None for value in values) != 1:
            raise ValidationError("Заполните одно значение характеристики.")
        if self.product_id and self.category_attribute_id:
            if self.product.category_id != self.category_attribute.category_id:
                raise ValidationError("Характеристика другой категории.")


class ProductComponent(models.Model):
    id = models.BigAutoField(primary_key=True)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="components")
    name = models.CharField(max_length=150)
    quantity = models.IntegerField(validators=[MinValueValidator(1)])

    class Meta:
        db_table = "product_component"
        base_manager_name = "objects"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0),
                name="product_component_quantity_positive",
            ),
        ]


class ProductTariff(models.Model):
    id = models.BigAutoField(primary_key=True)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="tariffs")
    hourly_rate = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[validate_positive_hourly_rate],
    )
    valid_from = models.DateTimeField()
    valid_to = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "product_tariff"
        base_manager_name = "objects"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(hourly_rate__gt=0, hourly_rate__lte=MAX_HOURLY_RATE),
                name="product_tariff_rate_positive_finite",
            ),
            *period_constraints("product", "product_tariff"),
        ]

    def clean(self):
        if self.valid_to and self.valid_from and self.valid_to <= self.valid_from:
            raise ValidationError("Конец тарифа должен быть позже начала.")
        if self.pk and self.valid_to and self.valid_to <= timezone.now():
            raise ValidationError("Закрыть действующий тариф можно только будущей датой.")
