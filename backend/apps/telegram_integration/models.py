"""Private Telegram links and delivery/action history. No raw link tokens."""
from django.conf import settings
from django.db import models
from apps.academic_support import AcademicRecord, FixedCharField, MAX_AMOUNT


class TelegramBinding(AcademicRecord):
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="telegram_bindings")
    telegram_user_id = models.BigIntegerField()
    chat_id = models.BigIntegerField()
    created_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta(AcademicRecord.Meta):
        db_table = "telegram_binding"
        constraints = [
            models.UniqueConstraint(fields=["account"], condition=models.Q(revoked_at__isnull=True), name="ac_binding_one_account"),
            models.UniqueConstraint(fields=["telegram_user_id"], condition=models.Q(revoked_at__isnull=True), name="ac_binding_one_telegram"),
            models.CheckConstraint(condition=models.Q(telegram_user_id__gt=0, chat_id=models.F("telegram_user_id")), name="ac_binding_private_chat"),
            models.CheckConstraint(condition=models.Q(revoked_at__isnull=True) | models.Q(revoked_at__gte=models.F("created_at")), name="ac_binding_revoke_valid"),
        ]
        indexes = [models.Index(fields=["created_at"], name="ac_binding_created_idx")]


class TelegramLinkToken(AcademicRecord):
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="telegram_link_tokens")
    token_hash = FixedCharField(max_length=64, unique=True)
    created_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta(AcademicRecord.Meta):
        db_table = "telegram_link_token"
        indexes = [models.Index(fields=["expires_at"], name="ac_link_expiry_idx")]
        constraints = [
            models.CheckConstraint(condition=models.Q(token_hash__regex=r"^[0-9a-f]{64}$"), name="ac_link_hash_valid"),
            models.CheckConstraint(condition=models.Q(expires_at__gt=models.F("created_at")), name="ac_link_expiry_valid"),
            models.CheckConstraint(condition=models.Q(used_at__isnull=True) | models.Q(used_at__gte=models.F("created_at"), used_at__lt=models.F("expires_at"), revoked_at__isnull=True), name="ac_link_used_valid"),
            models.CheckConstraint(condition=models.Q(revoked_at__isnull=True) | models.Q(revoked_at__gte=models.F("created_at"), used_at__isnull=True), name="ac_link_revoked_valid"),
        ]


class RentalNotification(AcademicRecord):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        UNKNOWN = "unknown", "Unknown"

    contract = models.ForeignKey("contracts.RentalContract", on_delete=models.PROTECT, related_name="notifications")
    binding = models.ForeignKey(TelegramBinding, on_delete=models.PROTECT, related_name="notifications")
    deadline_at = models.DateTimeField()
    type = models.CharField(max_length=12, choices=[("reminder_10d", "Ten-day reminder")])
    status = models.CharField(max_length=7, choices=Status.choices)
    created_at = models.DateTimeField()
    attempted_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    telegram_message_id = models.BigIntegerField(null=True, blank=True)
    error_code = models.TextField(blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)

    class Meta(AcademicRecord.Meta):
        db_table = "rental_notification"
        indexes = [models.Index(fields=["status", "deadline_at"], name="ac_notice_due_idx"), models.Index(fields=["created_at"], name="ac_notice_created_idx")]
        constraints = [
            models.UniqueConstraint(fields=["contract", "deadline_at", "type"], name="ac_notice_event_unique"),
            models.CheckConstraint(condition=models.Q(type="reminder_10d", status__in=["pending", "sending", "sent", "failed", "unknown"], attempts__lte=3), name="ac_notice_type_state_valid"),
            models.CheckConstraint(condition=models.Q(attempted_at__isnull=True) | models.Q(attempted_at__gte=models.F("created_at")), name="ac_notice_attempt_time_valid"),
            models.CheckConstraint(condition=(models.Q(status="sent", attempted_at__isnull=False, sent_at__isnull=False, sent_at__gte=models.F("attempted_at"), telegram_message_id__isnull=False, telegram_message_id__gt=0, attempts__gte=1) | (~models.Q(status="sent") & models.Q(sent_at__isnull=True, telegram_message_id__isnull=True))), name="ac_notice_sent_valid"),
        ]


class TelegramAction(AcademicRecord):
    class Status(models.TextChoices):
        QUOTED = "quoted", "Quoted"
        ACCEPTED = "accepted", "Accepted"

    binding = models.ForeignKey(TelegramBinding, on_delete=models.PROTECT, related_name="actions")
    contract = models.ForeignKey("contracts.RentalContract", on_delete=models.PROTECT, related_name="telegram_actions")
    expected_current_end_at = models.DateTimeField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_key = models.UUIDField(unique=True)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField()
    status = models.CharField(max_length=8, choices=Status.choices)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta(AcademicRecord.Meta):
        db_table = "telegram_action"
        indexes = [models.Index(fields=["expires_at"], name="ac_action_expiry_idx")]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gte=1, amount__lte=MAX_AMOUNT, expires_at__gt=models.F("created_at")), name="ac_action_terms_valid"),
            models.CheckConstraint(condition=(models.Q(status="quoted", used_at__isnull=True) | models.Q(status="accepted", used_at__isnull=False, used_at__gte=models.F("created_at"), used_at__lt=models.F("expires_at"))), name="ac_action_state_valid"),
        ]
