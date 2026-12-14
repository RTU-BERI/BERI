"""Booking holds one physical item and releases it exactly once."""
from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.test import TestCase, TransactionTestCase, override_settings

from apps.inventory.models import ProductItem
from apps.notifications.models import Notification
from apps.test_support import SANDBOX, Shop, api, race

from .models import Reservation, ReservationItemAssignment
from .services import ReservationConflict


@override_settings(**SANDBOX)
class BookingTests(Shop, TestCase):
    def test_api_books_once_for_same_request_and_releases_on_cancel(self):
        key = str(uuid4())
        data = {"request_id": key, "product_id": self.product.pk, "pickup_point_id": self.point.pk}
        for _ in range(2):
            response = self.client.post("/api/reservations/", data, format="json")
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.json()["id"], key)
        booking = Reservation.objects.get(pk=key)
        self.assertEqual(booking.expires_at - booking.created_at, timedelta(minutes=60))
        self.assertEqual(booking.assignments.get().product_item_id, self.item.pk)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, "reserved")
        self.assertEqual(self.client.post(f"/api/reservations/{key}/cancel/").status_code, 204)
        self.assertEqual(self.client.post(f"/api/reservations/{key}/cancel/").status_code, 409)
        self.item.refresh_from_db()
        booking.refresh_from_db()
        self.assertEqual((booking.status, self.item.status), ("cancelled", "available"))
        self.assertIsNotNone(booking.assignments.get().released_at)

    def test_no_second_booking_or_booking_at_empty_pickup_point(self):
        self.booking()
        with self.assertRaises(ReservationConflict):
            self.booking(self.other)
        with self.assertRaises(ReservationConflict):
            self.booking(self.other, point=self.other_point)
        self.assertEqual(Reservation.objects.count(), 1)

    def test_expiry_command_releases_item_and_keeps_history(self):
        booking = self.booking()
        output = StringIO()
        with patch("django.utils.timezone.now", return_value=booking.expires_at):
            call_command("expire_reservations", stdout=output)
            call_command("expire_reservations", stdout=output)
        booking.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual((booking.status, self.item.status), ("expired", "available"))
        self.assertEqual(booking.assignments.get().released_at, booking.expires_at)
        self.assertIn("Expired reservations: 0", output.getvalue())

    def test_expiry_leaves_unavailable_item_and_future_booking_intact(self):
        broken = self.booking()
        ProductItem.objects.filter(pk=self.item.pk).update(status="unavailable")
        with patch("django.utils.timezone.now", return_value=broken.created_at + timedelta(seconds=1)):
            self.stock("SECOND")
            future = self.booking()
        with patch("django.utils.timezone.now", return_value=broken.expires_at):
            for _ in range(2):
                call_command("expire_reservations", stdout=StringIO())
        broken.refresh_from_db()
        future.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual((broken.status, future.status, self.item.status), ("expired", "active", "unavailable"))
        self.assertEqual(broken.assignments.get().released_at, broken.expires_at)
        self.assertIsNone(future.assignments.get().released_at)
        self.assertEqual(Notification.objects.filter(notification_type="reservation_expired").count(), 1)

    def test_customer_scope_and_employee_pickup_point(self):
        booking = self.booking()
        self.assertEqual(api(self.other).get("/api/reservations/").json(), [])
        self.assertEqual(api(self.other).post(f"/api/reservations/{booking.pk}/cancel/").status_code, 404)
        self.assertEqual(api(self.employee).get("/api/reservations/").status_code, 403)
        own = api(self.employee).get("/api/employee/reservations/")
        foreign = api(self.foreign_employee).get("/api/employee/reservations/")
        self.assertEqual([row["id"] for row in own.json()], [str(booking.pk)])
        self.assertEqual(foreign.json(), [])

    def test_payment_method_required_before_booking(self):
        response = api(self.account(107)).post("/api/reservations/", {
            "request_id": str(uuid4()), "product_id": self.product.pk, "pickup_point_id": self.point.pk,
        }, format="json")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "payment_method_required")
        self.assertFalse(Reservation.objects.exists())


@override_settings(**SANDBOX)
class BookingRaceTest(Shop, TransactionTestCase):
    def test_two_customers_compete_for_one_item(self):
        winners = [result for result in race(self.booking, self.customer, self.other) if result]
        self.assertEqual(len(winners), 1)
        self.assertEqual(Reservation.objects.count(), 1)
        self.assertEqual(ReservationItemAssignment.objects.get().product_item_id, self.item.pk)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, "reserved")
