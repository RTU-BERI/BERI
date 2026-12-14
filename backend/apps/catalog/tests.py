"""Catalog, pickup points and inventory are read from PostgreSQL."""
from datetime import time, timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Account
from apps.inventory.models import ProductItem
from apps.inventory.services import set_location
from apps.pickup_points.models import PickupPointWorkingHours
from apps.test_support import SANDBOX, Shop

from .models import AttributeDefinition, CategoryAttribute, ProductAttributeValue, ProductTariff


@override_settings(**SANDBOX)
class CatalogTests(Shop, TestCase):
    def test_category_search_filter_and_invalid_input(self):
        self.assertEqual(self.client.get("/api/categories/").json(),
                         [{"id": self.category.pk, "name": "Tools"}])
        products = self.client.get("/api/products/", {"search": "DRILL",
                                                       "category": self.category.pk}).json()
        self.assertEqual([product["id"] for product in products], [self.product.pk])
        self.assertEqual(self.client.get("/api/products/", {"search": "saw"}).json(), [])
        self.assertEqual(self.client.get("/api/products/", {"category": "abc"}).status_code, 400)

    def test_product_detail_fields_and_current_price(self):
        definition = AttributeDefinition.objects.create(code="voltage", name="Voltage",
                                                        data_type="number")
        attribute = CategoryAttribute.objects.create(
            category=self.category, attribute_definition=definition, unit="V", is_filterable=True,
        )
        ProductAttributeValue.objects.create(product=self.product, category_attribute=attribute,
                                             value_number=Decimal("18"))
        detail = self.client.get(f"/api/products/{self.product.pk}/").json()
        self.assertEqual(detail["image_url"], "/drill.svg")
        self.assertEqual(detail["attributes"][0]["name"], "Voltage")
        self.assertEqual(Decimal(detail["attributes"][0]["value_number"]), Decimal("18"))
        self.assertEqual(detail["components"], [{"name": "Battery", "quantity": 1}])
        self.assertEqual(detail["tariff"]["hourly_rate"], "125.50")

    def test_working_hours_and_stock_follow_relocation(self):
        PickupPointWorkingHours.objects.create(pickup_point=self.point, weekday=1,
                                              opens_at=time(9), closes_at=time(18))
        point = self.client.get(f"/api/pickup-points/{self.point.pk}/").json()
        self.assertEqual(point["working_hours"][0]["opens_at"], "09:00:00")
        url = f"/api/products/{self.product.pk}/availability/"
        self.assertEqual(self.client.get(url).json()["pickup_points"][0]["available_count"], 1)
        set_location(self.item, self.other_point)
        counts = {row["pickup_point_id"]: row["available_count"]
                  for row in self.client.get(url).json()["pickup_points"]}
        self.assertEqual(counts, {self.point.pk: 0, self.other_point.pk: 1})
        self.assertEqual(self.item.location_history.count(), 2)

    def test_admin_permissions_and_catalogue_write(self):
        url = reverse("admin:catalog_product_add")
        staff = Account.objects.create_user(phone="+12025550105", password=None,
                                            account_type="employee", status="demo")
        staff.is_staff = True
        staff.save(update_fields=["is_staff"])
        admin_browser = Client()
        admin_browser.force_login(staff)
        self.assertEqual(admin_browser.get(url).status_code, 403)
        admin = Account.objects.create_superuser(phone="+12025550106", password="test-password-only",
                                                 account_type="employee", status="demo")
        admin_browser.force_login(admin)
        definition = AttributeDefinition.objects.create(name="Voltage", code="v", data_type="number")
        attribute = CategoryAttribute.objects.create(category=self.category, attribute_definition=definition, is_filterable=False)
        values = reverse("admin:catalog_productattributevalue_add")
        fields = {"category_attribute": attribute.pk, "product": self.product.pk, "value_text": ""}
        self.assertEqual(admin_browser.post(values, fields | {"value_number": "0"}).status_code, 302)
        self.assertEqual(self.product.attribute_values.get().value_number, 0)
        component = reverse("admin:catalog_productcomponent_change", args=[self.component.pk])
        self.assertEqual(admin_browser.post(component, {"name": "Unsafe", "quantity": 2}).status_code, 403)
        add = reverse("admin:catalog_productcomponent_add")
        self.assertEqual(admin_browser.post(add, {"product": self.product.pk, "name": "Extra", "quantity": 1}).status_code, 200)
        self.assertEqual(self.product.components.count(), 1)
        self.component.refresh_from_db()
        self.assertEqual(self.component.name, "Battery")
        tariff = reverse("admin:catalog_producttariff_change", args=[self.tariff.pk])
        end = (timezone.now() + timedelta(days=2)).date().isoformat()
        data = {"valid_to_0": end, "valid_to_1": "12:00:00", "hourly_rate": "1.00"}
        self.assertEqual(admin_browser.post(tariff, data).status_code, 302)
        self.tariff.refresh_from_db()
        self.assertEqual(self.tariff.hourly_rate, Decimal("125.50"))
        self.assertEqual(admin_browser.post(tariff, data).status_code, 403)
        data = {"product": self.product.pk, "valid_from_0": end, "valid_from_1": "12:00:00", "hourly_rate": "130"}
        self.assertEqual(admin_browser.post(reverse("admin:catalog_producttariff_add"), data).status_code, 302)
        self.assertEqual(self.product.tariffs.count(), 2)
        self.assertEqual(admin_browser.post(url, {"name": "Demo saw", "category": self.category.pk,
                                               "description": "Saw", "status": "demo"}).status_code, 302)
        self.assertEqual(self.client.get("/api/products/", {"search": "Demo saw"}).json()[0]["name"],
                         "Demo saw")

    def test_database_rejects_overlapping_tariffs_and_duplicate_inventory_code(self):
        duplicate_tariff = ProductTariff(product=self.product, hourly_rate=Decimal("1.00"),
                                         valid_from=self.tariff.valid_from + timedelta(seconds=1))
        with self.assertRaises(IntegrityError) as overlap, transaction.atomic():
            duplicate_tariff.save(force_insert=True)
        self.assertEqual(overlap.exception.__cause__.diag.constraint_name, "product_tariff_no_overlap")
        duplicate_item = ProductItem(product=self.product, inventory_code=self.item.inventory_code,
                                     status=self.item.status, status_changed_at=self.item.status_changed_at)
        with self.assertRaises(IntegrityError) as duplicate, transaction.atomic():
            duplicate_item.save(force_insert=True)
        self.assertEqual(duplicate.exception.__cause__.diag.constraint_name, "product_item_inventory_code_key")
