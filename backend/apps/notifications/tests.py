
from django.db import transaction
from django.test import TestCase
from django.urls import reverse

from rest_framework.test import APIClient

from apps.accounts.models import Account

from .models import Notification
from .services import create_notification


class NotificationServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = Account.objects.create_user(
            phone="+12025550191",
            password="Synthetic-test-password-729!",
            account_type=Account.AccountType.CUSTOMER,
            status="active",
        )

        cls.employee = Account.objects.create_user(
            phone="+12025550192",
            password="Synthetic-test-password-729!",
            account_type=Account.AccountType.EMPLOYEE,
            status="active",
        )

    def create_test_notification(self, account=None, event_key="rental:1:issued"):
        return create_notification(
            account_id=(account or self.customer).pk,
            notification_type=Notification.Type.RENTAL_ISSUED,
            title="Rental issued",
            message="Your rental has been successfully issued.",
            event_key=event_key,
            related_object_type="rental",
            related_object_id="1",
        )

    def test_creates_notification_for_customer(self):
        notification = self.create_test_notification()

        self.assertIsNotNone(notification)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(notification.account_id, self.customer.pk)

    def test_repeated_event_does_not_create_duplicate(self):
        first = self.create_test_notification()
        second = self.create_test_notification()

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(Notification.objects.count(), 1)

    def test_employee_does_not_receive_client_notification(self):
        notification = self.create_test_notification(account=self.employee)

        self.assertIsNone(notification)
        self.assertEqual(Notification.objects.count(), 0)

    def test_notification_rolls_back_with_outer_transaction(self):
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                self.create_test_notification()
                raise RuntimeError("Simulated business transaction failure")

        self.assertEqual(Notification.objects.count(), 0)


class NotificationAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = Account.objects.create_user(
            phone="+12025550193",
            password="Synthetic-test-password-729!",
            account_type=Account.AccountType.CUSTOMER,
            status="active",
        )
        cls.other_customer = Account.objects.create_user(
            phone="+12025550194",
            password="Synthetic-test-password-729!",
            account_type=Account.AccountType.CUSTOMER,
            status="active",
        )

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(user=self.customer)

    def create_notification_for(self, account, event_key):
        return Notification.objects.create(
            account=account,
            notification_type=Notification.Type.RENTAL_ISSUED,
            title="Rental issued",
            message="Your rental has been successfully issued.",
            event_key=event_key,
            related_object_type="rental",
            related_object_id="1",
        )

    def test_customer_receives_only_own_notifications(self):
        own = self.create_notification_for(self.customer, "own:event")
        self.create_notification_for(self.other_customer, "other:event")

        response = self.client.get(reverse("notification-list"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(str(response.data[0]["id"]), str(own.pk))

    def test_unread_count(self):
        self.create_notification_for(self.customer, "unread:1")
        read = self.create_notification_for(self.customer, "read:1")
        read.read_at = read.created_at
        read.save(update_fields=["read_at"])

        response = self.client.get(reverse("notification-unread-count"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["unread_count"], 1)

    def test_customer_can_mark_own_notification_as_read(self):
        notification = self.create_notification_for(
            self.customer, "read:own",
        )

        response = self.client.post(
            reverse(
                "notification-mark-read",
                kwargs={"pk": notification.pk},
            ),
        )

        self.assertEqual(response.status_code, 200)

        notification.refresh_from_db()
        self.assertIsNotNone(notification.read_at)

    def test_customer_cannot_mark_another_customers_notification_as_read(self):
        notification = self.create_notification_for(
            self.other_customer, "read:foreign",
        )

        response = self.client.post(
            reverse(
                "notification-mark-read",
                kwargs={"pk": notification.pk},
            ),
        )

        self.assertEqual(response.status_code, 404)

        notification.refresh_from_db()
        self.assertIsNone(notification.read_at)
