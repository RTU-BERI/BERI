from django.db import IntegrityError, transaction

from apps.accounts.models import Account

from .models import Notification


def create_notification(
    *,
    account_id,
    notification_type,
    title,
    message,
    event_key,
    related_object_type=None,
    related_object_id=None,
):
    """
    Create one client notification for a business event.
    Repeated calls with the same account and event key are idempotent.
    """
    if not Account.objects.filter(
        pk=account_id,
        account_type=Account.AccountType.CUSTOMER,
    ).exists():
        return None

    defaults = {
        "notification_type": notification_type,
        "title": title,
        "message": message,
        "related_object_type": related_object_type,
        "related_object_id": (
            str(related_object_id) if related_object_id is not None else None
        ),
    }

    try:
        with transaction.atomic():
            notification, created = Notification.objects.get_or_create(
                account_id=account_id,
                event_key=event_key,
                defaults=defaults,
            )
    except IntegrityError:
        notification = Notification.objects.get(
            account_id=account_id,
            event_key=event_key,
        )
        created = False

    return notification
