from django.contrib.auth.models import Permission
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Account
from apps.pickup_points.models import PickupPoint
from apps.test_support import SANDBOX, Shop
from .models import ProductItem


@override_settings(**SANDBOX)
class DemoStockAdminTests(Shop, TestCase):
    def test_superuser_prepares_point_hours_and_item_with_history(self):
        browser = Client()
        browser.force_login(Account.objects.create_superuser("+12025550105", "example-only", "customer", "demo"))
        prefix = "pickuppointworkinghours_set"
        point_path = reverse("admin:pickup_points_pickuppoint_add")
        response = browser.post(point_path, {
            "name": "New point", "address": "Demo address", "latitude": "55", "longitude": "37",
            "status": "demo", f"{prefix}-TOTAL_FORMS": 1, f"{prefix}-INITIAL_FORMS": 0,
            f"{prefix}-0-weekday": 1, f"{prefix}-0-opens_at": "09:00", f"{prefix}-0-closes_at": "18:00",
        })
        self.assertEqual(response.status_code, 302)
        point = PickupPoint.objects.get(name="New point")
        self.assertEqual(point.pickuppointworkinghours_set.get().weekday, 1)
        item_path = reverse("admin:inventory_productitem_add")
        self.assertEqual(browser.post(item_path, {"product": self.product.pk, "inventory_code": "NEW"}).status_code, 200)
        self.assertFalse(ProductItem.objects.filter(inventory_code="NEW").exists())
        self.assertEqual(browser.post(item_path, {
            "product": self.product.pk, "pickup_point": point.pk, "inventory_code": "NEW", "status": "rented",
        }).status_code, 302)
        item = ProductItem.objects.get(inventory_code="NEW")
        self.assertEqual((item.status, item.pickup_point, item.location_history.get().pickup_point),
                         ("available", point, point))
        change_path = reverse("admin:inventory_productitem_change", args=[item.pk])
        item.status = "reserved"
        item.save(update_fields=["status"])
        self.assertEqual(browser.get(change_path).status_code, 200)
        self.assertEqual(browser.post(change_path, {"status": "available"}).status_code, 403)
        item.refresh_from_db()
        self.assertEqual(item.status, "reserved")
        self.employee.is_staff = True
        self.employee.save(update_fields=["is_staff"])
        self.employee.user_permissions.add(*Permission.objects.filter(content_type__app_label__in=["inventory", "pickup_points"]))
        browser.force_login(self.employee)
        for path in (point_path, item_path, change_path):
            self.assertEqual(browser.get(path).status_code, 403)
            self.assertEqual(browser.post(path).status_code, 403)
