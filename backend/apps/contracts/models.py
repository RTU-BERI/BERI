"""P1 owns contract state. No model or service imports from P2/P3/P4."""
from django.conf import settings
from django.db import models
from apps.academic_support import AcademicRecord, MAX_AMOUNT


class RentalContract(AcademicRecord):
    class Status(models.TextChoices):
        AWAITING_PAYMENT = "awaiting_payment", "Awaiting payment"
        PAYMENT_PENDING = "payment_pending", "Payment pending"
        PAID = "paid", "Paid"
        ACTIVE = "active", "Active"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    class PartyType(models.TextChoices):
        INDIVIDUAL = "individual", "Individual"
        ORGANIZATION = "organization", "Organization"

    class PendingKind(models.TextChoices):
        INITIAL = "initial", "Initial"
        EXTENSION = "extension", "Extension"

    number = models.CharField(max_length=35, unique=True)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="rental_contracts")
    reservation = models.OneToOneField("reservations.Reservation", on_delete=models.PROTECT, related_name="contract")
    rental = models.OneToOneField("rentals.Rental", on_delete=models.PROTECT, related_name="contract", null=True, blank=True)
    tariff = models.ForeignKey("catalog.ProductTariff", on_delete=models.PROTECT, related_name="contracts")
    payment_method = models.ForeignKey("payments.PaymentMethod", on_delete=models.PROTECT, related_name="contracts", null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices)
    original_duration_days = models.PositiveSmallIntegerField()
    planned_start_at = models.DateTimeField()
    planned_end_at = models.DateTimeField()
    current_end_at = models.DateTimeField()
    hourly_rate_applied = models.DecimalField(max_digits=12, decimal_places=2)
    initial_amount = models.DecimalField(max_digits=12, decimal_places=2)
    total_paid_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    currency = models.CharField(max_length=3)
    party_type = models.CharField(max_length=20, choices=PartyType.choices)
    party_snapshot = models.JSONField()
    lessor_snapshot = models.JSONField()
    item_snapshot = models.JSONField()
    creation_key = models.UUIDField()
    creation_fingerprint = models.CharField(max_length=64, blank=True)
    initial_paid_operation_ref = models.UUIDField(null=True, blank=True)
    pending_operation_ref = models.UUIDField(null=True, blank=True)
    pending_kind = models.CharField(max_length=9, choices=PendingKind.choices, null=True, blank=True)
    pending_old_end_at = models.DateTimeField(null=True, blank=True)
    pending_new_end_at = models.DateTimeField(null=True, blank=True)
    last_applied_extension_ref = models.UUIDField(null=True, blank=True)
    requires_attention = models.BooleanField(default=False)
    attention_reason = models.TextField(blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    paid_at = models.DateTimeField(null=True, blank=True)
    activated_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta(AcademicRecord.Meta):
        db_table = "rental_contract"
        indexes = [
            models.Index(fields=["status", "current_end_at"], name="ac_contract_deadline_idx"),
            models.Index(fields=["created_at"], name="ac_contract_created_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["customer", "creation_key"], name="ac_contract_creation_unique"),
            models.CheckConstraint(condition=models.Q(status__in=["awaiting_payment", "payment_pending", "paid", "active", "completed", "cancelled"]), name="ac_contract_status_valid"),
            models.CheckConstraint(condition=models.Q(party_type__in=["individual", "organization"]), name="ac_contract_party_valid"),
            models.CheckConstraint(condition=models.Q(currency="RUB"), name="ac_contract_currency_valid"),
            models.CheckConstraint(condition=models.Q(number__regex=r"^AC-[0-9A-F]{32}$"), name="ac_contract_number_valid"),
            models.CheckConstraint(condition=models.Q(original_duration_days__gte=1, original_duration_days__lte=365), name="ac_contract_duration_valid"),
            models.CheckConstraint(condition=models.Q(planned_end_at__gt=models.F("planned_start_at"), current_end_at__gte=models.F("planned_end_at")), name="ac_contract_period_valid"),
            models.CheckConstraint(condition=models.Q(hourly_rate_applied__gt=0, hourly_rate_applied__lte=MAX_AMOUNT, initial_amount__gte=1, initial_amount__lte=MAX_AMOUNT, total_paid_amount__gte=0, total_paid_amount__lte=MAX_AMOUNT), name="ac_contract_amounts_valid"),
            models.CheckConstraint(condition=(
                models.Q(pending_operation_ref__isnull=True, pending_kind__isnull=True, pending_old_end_at__isnull=True, pending_new_end_at__isnull=True) & ~models.Q(status="payment_pending")
                | models.Q(status="payment_pending", pending_operation_ref__isnull=False, pending_kind="initial", pending_kind__isnull=False, payment_method__isnull=False, pending_old_end_at__isnull=True, pending_new_end_at__isnull=True)
                | models.Q(status="active", pending_operation_ref__isnull=False, pending_kind="extension", pending_kind__isnull=False, pending_old_end_at__isnull=False, pending_new_end_at__isnull=False, pending_new_end_at__gt=models.F("pending_old_end_at"))
            ), name="ac_contract_pending_valid"),
            models.CheckConstraint(condition=(
                models.Q(status__in=["awaiting_payment", "payment_pending", "cancelled"], paid_at__isnull=True, initial_paid_operation_ref__isnull=True, total_paid_amount=0, activated_at__isnull=True, completed_at__isnull=True, rental__isnull=True)
                | models.Q(status__in=["paid", "active", "completed"], paid_at__isnull=False, paid_at__gte=models.F("created_at"), initial_paid_operation_ref__isnull=False, payment_method__isnull=False, total_paid_amount__gte=models.F("initial_amount"))
            ), name="ac_contract_paid_valid"),
            models.CheckConstraint(condition=(models.Q(status="cancelled", cancelled_at__isnull=False, cancelled_at__gte=models.F("created_at")) | (~models.Q(status="cancelled") & models.Q(cancelled_at__isnull=True))), name="ac_contract_cancel_valid"),
            models.CheckConstraint(condition=(models.Q(status__in=["active", "completed"], rental__isnull=False, activated_at__isnull=False, activated_at__gte=models.F("paid_at")) | models.Q(status__in=["awaiting_payment", "payment_pending", "paid", "cancelled"], rental__isnull=True, activated_at__isnull=True)), name="ac_contract_activation_valid"),
            models.CheckConstraint(condition=(models.Q(status="completed", completed_at__isnull=False, completed_at__gte=models.F("activated_at")) | (~models.Q(status="completed") & models.Q(completed_at__isnull=True))), name="ac_contract_completion_valid"),
            models.CheckConstraint(condition=models.Q(updated_at__gte=models.F("created_at")), name="ac_contract_update_valid"),
        ]


class RentalContractTransition(AcademicRecord):
    contract = models.ForeignKey(RentalContract, on_delete=models.PROTECT, related_name="transitions")
    event = models.CharField(max_length=32)
    from_status = models.CharField(max_length=20, choices=RentalContract.Status.choices, blank=True)
    to_status = models.CharField(max_length=20, choices=RentalContract.Status.choices)
    occurred_at = models.DateTimeField()
    operation_ref = models.UUIDField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta(AcademicRecord.Meta):
        db_table = "rental_contract_transition"
        ordering = ("occurred_at", "pk")
        indexes = [models.Index(fields=("contract", "occurred_at"), name="ac_transition_history_idx")]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(from_status__in=["", *RentalContract.Status.values])
                           & models.Q(to_status__in=RentalContract.Status.values)),
                name="ac_transition_status_valid",
            ),
        ]
