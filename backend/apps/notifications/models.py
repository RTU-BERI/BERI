import uuid

from django.conf import settings
from django.db import models


class Notification(models.Model):
    class Type(models.TextChoices):
        RESERVATION_CONFIRMED = "reservation_confirmed", "Бронирование подтверждено"
        RESERVATION_EXPIRED = "reservation_expired", "Срок бронирования истёк"
        RENTAL_ISSUED = "rental_issued", "Аренда оформлена"
        RENTAL_RETURNED = "rental_returned", "Товар возвращён"
        PAYMENT_SUCCEEDED = "payment_succeeded", "Оплата прошла успешно"
        PAYMENT_FAILED = "payment_failed", "Ошибка оплаты"
        DEBT_CREATED = "debt_created", "Образовалась задолженность"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    notification_type = models.CharField(max_length=32, choices=Type.choices)
    title = models.CharField(max_length=150)
    message = models.TextField()
    event_key = models.CharField(max_length=160)
    related_object_type = models.CharField(max_length=32, null=True, blank=True)
    related_object_id = models.CharField(max_length=64, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "notification"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["account", "event_key"],
                name="notif_account_event_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["account", "-created_at"],
                name="notif_account_created_idx",
            ),
            models.Index(
                fields=["account", "read_at"],
                name="notif_account_read_idx",
            ),
        ]

    def __str__(self):
        return f"{self.title} ({self.account_id})"
