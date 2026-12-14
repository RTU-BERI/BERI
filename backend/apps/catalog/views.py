"""Публичное API для каталога."""

import re

from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.viewsets import ReadOnlyModelViewSet

from .models import Product, ProductCategory
from .serializers import (ProductCategorySerializer, ProductDetailSerializer, ProductListSerializer)


class PublicCatalog:
    permission_classes = (AllowAny,)
    authentication_classes = ()
    pagination_class = None


class ProductCategoryViewSet(PublicCatalog, ReadOnlyModelViewSet):
    """Публичный справочник категорий."""

    queryset = ProductCategory.objects.order_by("name", "id")
    serializer_class = ProductCategorySerializer
    http_method_names = ("get", "head", "options")


class ProductListAPIView(PublicCatalog, generics.ListAPIView):
    """Список товаров с поиском и фильтром по категории."""

    serializer_class = ProductListSerializer

    def get_queryset(self):
        qs = Product.objects.select_related("category").all()

        search = self.request.query_params.get("search")
        if search:
            qs = qs.filter(name__icontains=search.strip())

        category = self.request.query_params.get("category")
        if category:
            # Bound the input before int()/ORM conversion, including huge strings.
            if (
                re.fullmatch(r"[0-9]{1,19}", category) is None
                or not 1 <= int(category) <= 9223372036854775807
            ):
                raise ValidationError(
                    {"category": [
                        "Укажите целый ID категории от 1 до "
                        "9223372036854775807 (1–19 ASCII-цифр)."
                    ]}
                )
            qs = qs.filter(category_id=int(category))

        return qs.order_by("name", "id")


class ProductDetailAPIView(PublicCatalog, generics.RetrieveAPIView):
    """Карточка конкретного товара."""

    serializer_class = ProductDetailSerializer

    def get_queryset(self):
        return Product.objects.prefetch_related(
            "attribute_values__category_attribute__attribute_definition",
            "components",
        ).select_related("category")
