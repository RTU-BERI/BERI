"""Business event delivery and owner-scoped read state."""
from django.test import TestCase, override_settings

from apps.test_support import SANDBOX, Shop, api

from .models import Notification
from .services import create_notification


@override_settings(**SANDBOX)
class NotificationTests(Shop, TestCase):
    def test_booking_event_delivered_once_and_marked_read_by_owner(self):
        booking = self.booking()
        self.booking(request_id=booking.pk)
        notification = Notification.objects.get(account=self.customer)
        self.assertEqual(notification.notification_type, "reservation_confirmed")
        self.assertEqual(self.client.get("/api/notifications/unread-count/").json(), {"unread_count": 1})
        self.assertEqual(api(self.other).get("/api/notifications/").json(), [])
        path = f"/api/notifications/{notification.pk}/read/"
        self.assertEqual(api(self.other).post(path).status_code, 404)
        self.assertEqual(self.client.post(path).status_code, 200)
        self.assertEqual(self.client.get("/api/notifications/unread-count/").json(), {"unread_count": 0})

    def test_duplicate_event_is_not_a_second_notification(self):
        args = (self.customer.pk, "rental_returned", "rental", self.customer.pk, "returned", "Возврат")
        self.assertEqual(create_notification(*args).pk, create_notification(*args).pk)
        self.assertEqual(Notification.objects.count(), 1)
