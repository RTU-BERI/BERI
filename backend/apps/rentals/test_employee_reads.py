"""Secured, scoped employee reads against Django's disposable PostgreSQL."""

from uuid import uuid4

from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.reservations.services import create_reservation
from .test_return import ReturnFixtures


class EmployeeRentalReadTests(ReturnFixtures, TestCase):
    def setUp(self):
        super().setUp()
        for code in ("view_rental", "view_inspection"):
            self.actor.user_permissions.add(Permission.objects.get(
                content_type__app_label="rentals", codename=code,
            ))
        self.list_url = reverse("employee-rental-list")
        self.detail_url = reverse("employee-rental-detail", kwargs={"pk": self.rental.pk})
        self.client = APIClient()
        self.client.force_login(self.actor)

    def test_active_context_contains_real_component_ids_and_no_private_fields(self):
        before = self.snapshot()
        listing = self.client.get(self.list_url)
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(len(listing.data), 1)
        contract_fields = {"contract_id", "contract_status", "contract_current_end_at", "contract_can_issue",
                           "contract_requires_attention"}
        self.assertEqual(set(listing.data[0]), {
            "id", "product_item_id", "product_name", "pickup_point_id", "status", "started_at",
        } | contract_fields)
        for field in contract_fields:
            self.assertIsNone(listing.data[0][field])
        self.assertEqual(listing.data[0]["id"], str(self.rental.pk))
        detail = self.client.get(self.detail_url)
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertEqual(set(detail.data), set(listing.data[0]) | {
            "ended_at", "final_amount", "components", "return_result",
        })
        self.assertEqual(detail.data["components"], [{
            "id": self.component.pk, "name": self.component.name, "quantity": self.component.quantity,
        }])
        self.assertIsNone(detail.data["return_result"])
        self.assertIsNone(detail.data["ended_at"])
        self.assertIsNone(detail.data["final_amount"])
        self.assertEqual(self.snapshot(), before)

    def test_scope_ignores_query_claims_and_uses_employee_current_point(self):
        self.employee.pickup_point = self.other_point
        self.employee.save()
        response = self.client.get(self.list_url, {"pickup_point_id": self.point.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])
        self.assertEqual(self.client.get(self.detail_url).status_code, 404)

    def test_customer_and_anonymous_cannot_read_either_endpoint(self):
        for account in (None, self.customer):
            self.client.logout()
            if account:
                self.client.force_login(account)
            for url in (self.list_url, self.detail_url):
                with self.subTest(account=account, url=url):
                    self.assertEqual(self.client.get(url).status_code, 403)

    def test_employee_without_profile_cannot_read(self):
        actor = self.make_customer(account_type="employee")
        actor.user_permissions.set(self.actor.user_permissions.all())
        self.client.force_login(actor)
        for url in (self.list_url, self.detail_url):
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_revoked_permissions_are_checked_again_for_each_request(self):
        self.assertEqual(self.client.get(self.detail_url).status_code, 200)
        inspection_permission = self.actor.user_permissions.get(codename="view_inspection")
        self.actor.user_permissions.remove(inspection_permission)
        self.assertEqual(self.client.get(self.list_url).status_code, 200)
        self.assertEqual(self.client.get(self.detail_url).status_code, 403)
        self.actor.user_permissions.remove(self.actor.user_permissions.get(codename="view_rental"))
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        self.assertEqual(self.client.get(self.detail_url).status_code, 403)

    def test_inactive_employee_cannot_read(self):
        self.write(self.actor, is_active=False)
        for url in (self.list_url, self.detail_url):
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_unknown_and_invalid_uuid_are_not_found(self):
        for pk in (str(uuid4()), "not-a-uuid"):
            self.assertEqual(self.client.get(f"/api/employee/rentals/{pk}/").status_code, 404)

    def test_completed_rental_disappears_from_list_but_detail_reproduces_post(self):
        url = reverse("rental-return", kwargs={"pk": self.rental.pk})
        saved = self.client.post(url, self.healthy_return, format="json")
        self.assertEqual(saved.status_code, 201, saved.data)
        before = self.snapshot()
        self.assertEqual(self.client.get(self.list_url).data, [])
        for _ in range(2):
            detail = self.client.get(self.detail_url)
            self.assertEqual(detail.status_code, 200, detail.data)
            self.assertEqual(detail.data["return_result"], saved.data)
            self.assertEqual(detail.data["final_amount"], saved.data["final_amount"])
        self.assertEqual(self.snapshot(), before)

    def test_saved_status_stays_historical_when_item_reserved_again(self):
        self.finish()
        create_reservation(customer_account_id=self.other_customer.pk,
                           product_id=self.product.pk, pickup_point_id=self.point.pk, request_id=uuid4())
        before = self.snapshot()
        result = self.client.get(self.detail_url)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["return_result"]["item_status"], "available")
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, "reserved")
        self.assertEqual(self.snapshot(), before)

    def test_damage_and_shortage_history_are_read_without_changes(self):
        self.finish(condition_ok=False, completeness_ok=False, problems=[
            {"problem_type": "damage", "description": "Трещина"},
            {"problem_type": "missing_component", "description": "Нет кабеля",
             "product_component_id": self.component.pk, "missing_quantity": 1},
        ])
        before = self.snapshot()
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, 200)
        result = response.data["return_result"]
        self.assertEqual(result["item_status"], "unavailable")
        self.assertEqual(result["inspection"]["problems"][1]["product_component_id"], self.component.pk)
        self.assertEqual(self.snapshot(), before)

    def test_read_urls_cannot_write(self):
        before = self.snapshot()
        for url in (self.list_url, self.detail_url):
            for method in (self.client.post, self.client.put, self.client.patch, self.client.delete):
                self.assertIn(method(url, {}, format="json").status_code, (403, 405))
        self.assertEqual(self.snapshot(), before)

    def test_legacy_completed_rental_without_inspection_is_a_conflict(self):
        # Deliberately inconsistent test-only history must never become a success.
        from django.utils import timezone
        self.write(self.rental, status="completed", ended_at=timezone.now(),
                   ended_by_employee=self.employee, final_amount="1.00")
        self.assertEqual(self.client.get(self.detail_url).status_code, 409)
