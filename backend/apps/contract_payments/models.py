"""P2 financial history, separate from the legacy completed-Rental payment."""
from datetime import timedelta
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.lookups import Exact
from apps.academic_support import AcademicRecord, MAX_AMOUNT


class PaymentStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    SUCCEEDED = "succeeded", "Succeeded"
    FAILED = "failed", "Failed"


class RentalExtension(AcademicRecord):
    Status = PaymentStatus
    contract = models.ForeignKey("contracts.RentalContract", on_delete=models.PROTECT, related_name="extensions")
    old_end_at = models.DateTimeField()
    proposed_end_at = models.DateTimeField()
    duration_days = models.PositiveSmallIntegerField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=9, choices=PaymentStatus.choices)
    created_at = models.DateTimeField()
    resolved_at = models.DateTimeField(null=True, blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)

    def clean(self):
        super().clean()
        if (self.old_end_at is not None and self.proposed_end_at is not None
                and self.duration_days is not None
                and self.proposed_end_at - self.old_end_at != timedelta(days=self.duration_days)):
            raise ValidationError("Продление должно соответствовать сохранённому числу суток.")

    class Meta(AcademicRecord.Meta):
        db_table = "rental_extension"
        indexes = [models.Index(fields=["status", "created_at"], name="ac_extension_status_idx")]
        constraints = [
            models.CheckConstraint(condition=Exact(
                models.ExpressionWrapper(models.F("proposed_end_at") - models.F("old_end_at"), output_field=models.DurationField()),
                models.ExpressionWrapper(models.F("duration_days") * models.Value(timedelta(days=1)), output_field=models.DurationField()),
            ), name="ac_extension_exact_duration"),
            models.UniqueConstraint(fields=["contract"], condition=models.Q(status="pending"), name="ac_extension_one_pending"),
            models.UniqueConstraint(fields=["contract", "old_end_at"], condition=models.Q(status="succeeded"), name="ac_extension_one_success_end"),
            models.CheckConstraint(condition=models.Q(duration_days__gte=1, duration_days__lte=365, proposed_end_at__gt=models.F("old_end_at")), name="ac_extension_period_valid"),
            models.CheckConstraint(condition=models.Q(amount__gte=1, amount__lte=MAX_AMOUNT), name="ac_extension_amount_valid"),
            models.CheckConstraint(condition=(models.Q(status="pending", resolved_at__isnull=True, applied_at__isnull=True) | models.Q(status="failed", resolved_at__isnull=False, resolved_at__gte=models.F("created_at"), applied_at__isnull=True) | models.Q(status="succeeded", resolved_at__isnull=False, resolved_at__gte=models.F("created_at"), applied_at__isnull=False, applied_at__gte=models.F("resolved_at"))), name="ac_extension_state_valid"),
        ]


class ContractPayment(AcademicRecord):
    class Purpose(models.TextChoices):
        INITIAL = "initial", "Initial"
        EXTENSION = "extension", "Extension"

    Status = PaymentStatus
    contract = models.ForeignKey("contracts.RentalContract", on_delete=models.PROTECT, related_name="payments")
    extension = models.ForeignKey(RentalExtension, on_delete=models.PROTECT, related_name="payments", null=True, blank=True)
    purpose = models.CharField(max_length=9, choices=Purpose.choices)
    payment_method = models.ForeignKey("payments.PaymentMethod", on_delete=models.PROTECT, related_name="contract_payments")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3)
    idempotency_key = models.UUIDField(unique=True)
    status = models.CharField(max_length=9, choices=PaymentStatus.choices)
    external_id = models.CharField(max_length=255, null=True, blank=True)
    failure_code = models.CharField(max_length=100, null=True, blank=True)
    created_at = models.DateTimeField()
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta(AcademicRecord.Meta):
        db_table = "contract_payment"
        indexes = [models.Index(fields=["status", "created_at"], name="ac_payment_status_idx")]
        constraints = [
            models.UniqueConstraint(fields=["contract"], condition=models.Q(status="pending"), name="ac_payment_one_pending"),
            models.UniqueConstraint(fields=["contract"], condition=models.Q(purpose="initial", status="pending"), name="ac_initial_one_pending"),
            models.UniqueConstraint(fields=["contract"], condition=models.Q(purpose="initial", status="succeeded"), name="ac_initial_one_success"),
            models.UniqueConstraint(fields=["extension"], condition=models.Q(status="pending"), name="ac_ext_payment_one_pending"),
            models.UniqueConstraint(fields=["extension"], condition=models.Q(status="succeeded"), name="ac_ext_payment_one_success"),
            models.CheckConstraint(condition=(models.Q(purpose="initial", extension__isnull=True) | models.Q(purpose="extension", extension__isnull=False)), name="ac_payment_purpose_valid"),
            models.CheckConstraint(condition=models.Q(currency="RUB", amount__gte=1, amount__lte=MAX_AMOUNT), name="ac_payment_amount_valid"),
            models.CheckConstraint(condition=(models.Q(status="pending", resolved_at__isnull=True, failure_code__isnull=True) | models.Q(status="succeeded", resolved_at__isnull=False, resolved_at__gte=models.F("created_at"), failure_code__isnull=True) | models.Q(status="failed", resolved_at__isnull=False, resolved_at__gte=models.F("created_at"))), name="ac_payment_state_valid"),
        ]
