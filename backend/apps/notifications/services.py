from .models import Notification


def create_notification(account_id, kind, object_type, object_id, event, message):
    """Операция передаёт владельца из БД. UNIQUE не допускает повторной доставки."""
    notification, _ = Notification.objects.get_or_create(
        account_id=account_id, event_key=f"{object_type}:{object_id}:{event}",
        defaults={
            "notification_type": kind, "title": Notification.Type(kind).label, "message": message,
            "related_object_type": object_type, "related_object_id": str(object_id),
        },
    )
    return notification
