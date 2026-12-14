"""Employee operations preserve assignment, observation and price history."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from apps.payments.models import Payment
from apps.reservations.models import Reservation
from apps.reservations.services import ReservationConflict
from apps.test_support import DAMAGE, HEALTHY, SANDBOX, PhysicalFlow, api, race

from .models import Inspection, Rental
from .pricing import calculate_rental_cost
from .returns import complete_return
from .services import record_pre_issue, replace_after_inspection



@override_settings(**SANDBOX)
class PhysicalTests(PhysicalFlow, TestCase):
    def test_two_damaged_assignments_can_be_replaced_without_losing_history(self):
        second = self.stock("DEMO-2")
        third = self.stock("DEMO-3")
        for selected in [second, third]:
            inspection, _, self.assignment = replace_after_inspection(
                **self.employee_args(), **DAMAGE, reason="Damage", replacement_item_id=selected.pk,
            )
            self.assertEqual(inspection.problems.get().description, "Cracked casing")
        self.reservation.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, "unavailable")
        self.assertEqual(self.reservation.initial_product_item_id, self.item.pk)
        self.assertEqual(self.reservation.assigned_product_item_id, third.pk)
        self.assertEqual(list(self.reservation.assignments.order_by("sequence_no")
                              .values_list("product_item_id", flat=True)), [self.item.pk, second.pk, third.pk])
        with self.assertRaises(ReservationConflict):
            self.issue()
        self.healthy_inspection()
        self.assertEqual(self.issue()[0].product_item_id, third.pk)

    def test_refusing_replacement_cancels_and_quarantines_old_item(self):
        replace_after_inspection(**self.employee_args(), **DAMAGE, reason="Damage",
                                 decline_replacement=True, completion_reason="Client refused")
        self.reservation.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual((self.reservation.status, self.item.status), ("cancelled", "unavailable"))
        self.assertIsNotNone(self.reservation.assignments.get().released_at)

    def test_bad_observation_does_not_partially_create_inspection(self):
        with self.assertRaises(ValidationError):
            record_pre_issue(**self.employee_args(), **DAMAGE)
        self.assertFalse(Inspection.objects.exists())
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, "reserved")

    def test_only_authorized_employee_of_correct_point_can_issue(self):
        self.healthy_inspection()
        url = f"/api/employee/reservations/{self.reservation.pk}/issue/"
        payload = {"expected_assignment_id": self.assignment.pk}
        self.assertEqual(self.client.post(url, payload, format="json").status_code, 403)
        denied = api(self.foreign_employee).post(url, payload, format="json")
        self.assertIn(denied.status_code, (403, 404))
        self.assertFalse(Rental.objects.exists())
        self.assertEqual(self.employee_api.post(url, payload, format="json").status_code, 201)

    def test_expired_reservation_cannot_be_issued(self):
        self.healthy_inspection()
        with patch("django.utils.timezone.now", return_value=self.reservation.expires_at):
            with self.assertRaises((ReservationConflict, ValidationError)):
                self.issue()
        self.assertFalse(Rental.objects.exists())
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, "reserved")

    def test_return_damaged_item_uses_saved_rate_and_keeps_observation(self):
        self.healthy_inspection()
        rental, _ = self.issue()
        boundary = rental.started_at + timedelta(seconds=1)
        self.tariff.valid_to = boundary
        self.tariff.save(update_fields=["valid_to"])
        self.tariff.__class__.objects.create(
            product=self.product, hourly_rate=Decimal("999.00"), valid_from=boundary,
        )
        with patch("django.utils.timezone.now", return_value=rental.started_at + timedelta(minutes=30)):
            completed, inspection, _ = self.return_item(rental, **DAMAGE)
        self.assertEqual((completed.status, completed.final_amount), ("completed", Decimal("62.75")))
        self.assertEqual(inspection.problems.get().problem_type, "damage")
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, "unavailable")

    def test_missing_component_must_belong_to_kit_and_fit_quantity(self):
        self.healthy_inspection()
        rental, _ = self.issue()
        problem = dict(problem_type="missing_component", description="Battery",
                       product_component_id=self.component.pk, missing_quantity=2)
        with self.assertRaises(ValidationError):
            self.return_item(rental, completeness_ok=False, problems=[problem])
        self.assertFalse(rental.inspections.exists())
        problem["missing_quantity"] = 1
        _, inspection, _ = self.return_item(rental, completeness_ok=False, problems=[problem])
        self.assertEqual(inspection.problems.get().product_component, self.component)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, "unavailable")

    def test_wrong_point_cannot_return_active_rental(self):
        self.healthy_inspection()
        rental, _ = self.issue()
        with self.assertRaises(PermissionDenied):
            complete_return(actor_account_id=self.foreign_employee.pk, rental_id=rental.pk, **HEALTHY)
        rental.refresh_from_db()
        self.assertEqual(rental.status, "active")
        self.assertEqual(Inspection.objects.count(), 1)


@override_settings(**SANDBOX)
class LifecycleTests(PhysicalFlow, TransactionTestCase):
    def test_http_inspection_issue_return_payment_and_own_history(self):
        url = f"/api/employee/reservations/{self.reservation.pk}/"
        assignment = {"expected_assignment_id": self.assignment.pk}
        self.assertEqual(self.employee_api.post(url+"inspections/", assignment | HEALTHY,
                                                format="json").status_code, 200)
        issued = self.employee_api.post(url+"issue/", assignment, format="json")
        self.assertEqual(issued.status_code, 201)
        rental_id = issued.json()["id"]
        repeated = self.employee_api.post(url+"issue/", assignment, format="json")
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(repeated.json()["id"], rental_id)
        self.assertEqual(Rental.objects.count(), 1)
        active = self.client.get("/api/rentals/").json()
        self.assertEqual((active[0]["status"], active[0]["final_amount"]), ("active", None))
        self.assertEqual(api(self.other).get(f"/api/rentals/{rental_id}/").status_code, 404)
        path = f"/api/employee/rentals/{rental_id}/return/"
        self.assertEqual(self.employee_api.post(path, HEALTHY, format="json").status_code, 201)
        self.assertEqual(self.employee_api.post(path, HEALTHY, format="json").status_code, 200)
        completed = self.client.get(f"/api/rentals/{rental_id}/").json()
        self.assertEqual(completed["status"], "completed")
        self.assertEqual(completed["hourly_rate_applied"], "125.50")
        self.assertEqual([row["status"] for row in completed["payments"]], ["succeeded"])
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, "available")

    def test_parallel_returns_keep_one_inspection_and_one_initial_payment(self):
        self.healthy_inspection()
        rental, _ = self.issue()
        results = race(self.return_item, rental, rental)
        self.assertEqual(sorted(result[2] for result in results), [False, True])
        self.assertEqual(Inspection.objects.filter(rental=rental).count(), 1)
        payment = Payment.objects.get(rental=rental)
        self.assertEqual(payment.idempotency_key, f"rental:{rental.pk}:initial")

    def test_api_lifecycle_begins_with_real_csrf_session_registration(self):
        password = "Synthetic-demo-test!9Long"
        with override_settings(BERI_DEMO_REGISTRATION_ENABLED=True, ALLOWED_HOSTS=["localhost"]):
            browser = APIClient(enforce_csrf_checks=True)
            headers = {"HTTP_HOST": "localhost", "REMOTE_ADDR": "127.0.0.1"}
            browser.get("/api/auth/csrf/", **headers)
            data = {"phone": "+12025550109", "password": password}
            registered = browser.post("/api/auth/register/", {**data, "password_confirm": password},
                                      format="json", HTTP_X_CSRFTOKEN=browser.cookies["csrftoken"].value, **headers)
            self.assertEqual(registered.status_code, 201)
            login = browser.post("/api/auth/login/", data, format="json",
                                 HTTP_X_CSRFTOKEN=browser.cookies["csrftoken"].value, **headers)
            self.assertEqual(login.status_code, 200)
            csrf = {"HTTP_X_CSRFTOKEN": browser.cookies["csrftoken"].value, **headers}
            created = browser.post("/api/payment-methods/", {}, format="json", **csrf)
            self.assertEqual(created.status_code, 201)
            url = f"/api/payment-methods/{created.json()['id']}/default/"
            self.assertEqual(browser.post(url, {}, format="json", **csrf).status_code, 200)
            self.assertEqual(browser.get("/api/products/", **headers).json()[0]["id"], self.product.pk)
            second_item = self.stock("DEMO-SECOND")
            booked = browser.post("/api/reservations/", {
                "product_id": self.product.pk, "pickup_point_id": self.point.pk, "request_id": str(uuid4()),
            }, format="json", **csrf)
            self.assertEqual(booked.status_code, 201)
            self.assertEqual(booked.json()["assigned_product_item_id"], second_item.pk)
            booking = Reservation.objects.get(pk=booked.json()["id"])
            employee_url = f"/api/employee/reservations/{booking.pk}/"
            expected = {"expected_assignment_id": booking.assignments.get().pk}
            inspected = self.employee_api.post(employee_url+"inspections/", expected | HEALTHY, format="json", **headers)
            self.assertEqual(inspected.status_code, 200)
            issued = self.employee_api.post(employee_url+"issue/", expected, format="json", **headers)
            self.assertEqual(issued.status_code, 201)
            rental_id = issued.json()["id"]
            completed = self.employee_api.post(f"/api/employee/rentals/{rental_id}/return/",
                                               HEALTHY, format="json", **headers)
            self.assertEqual(completed.status_code, 201)
            history = browser.get(f"/api/rentals/{rental_id}/", **headers).json()
            self.assertEqual(history["status"], "completed")
            self.assertEqual(history["payments"][0]["status"], "succeeded")


class PricingTest(SimpleTestCase):
    def test_pricing_uses_decimal_and_fractional_hours(self):
        start = timezone.now()
        self.assertEqual(calculate_rental_cost(start, start + timedelta(minutes=37, seconds=30),
                                              Decimal("125.50")), Decimal("78.44"))
        self.assertEqual(calculate_rental_cost(start, start, Decimal("125.50")), Decimal("1.00"))
        with self.assertRaises(ValueError):
            calculate_rental_cost(start, start - timedelta(seconds=1), Decimal("125.50"))
