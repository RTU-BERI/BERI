from apps.accounts.models import Account
from .models import Notification


def create_notification(*, account_id, event_key, notification_type, title, message,
                        related_object_type=None, related_object_id=None):
    if not Account.objects.filter(pk=account_id, account_type=Account.AccountType.CUSTOMER).exists():
        return None
    # UNIQUE(account, event_key) защищает и от параллельных повторов.
    notification, _ = Notification.objects.get_or_create(
        account_id=account_id, event_key=event_key,
        defaults={
            "notification_type": notification_type, "title": title, "message": message,
            "related_object_type": related_object_type,
            "related_object_id": str(related_object_id) if related_object_id is not None else None,
        },
    )
    return notification
