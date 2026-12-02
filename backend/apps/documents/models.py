"""Only finished private documents, not generation jobs or public media."""
from django.db import models
from apps.academic_support import AcademicRecord, FixedCharField


class RentalDocument(AcademicRecord):
    class Type(models.TextChoices):
        CONTRACT = "contract", "Contract"
        INITIAL_RECEIPT = "initial_receipt", "Initial receipt"
        EXTENSION_AGREEMENT = "extension_agreement", "Extension agreement"
        EXTENSION_RECEIPT = "extension_receipt", "Extension receipt"

    contract = models.ForeignKey("contracts.RentalContract", on_delete=models.PROTECT, related_name="documents")
    extension = models.ForeignKey("contract_payments.RentalExtension", on_delete=models.PROTECT, related_name="documents", null=True, blank=True)
    payment = models.ForeignKey("contract_payments.ContractPayment", on_delete=models.PROTECT, related_name="documents", null=True, blank=True)
    type = models.CharField(max_length=19, choices=Type.choices)
    event_key = models.CharField(max_length=56, unique=True)
    number = models.CharField(max_length=36, unique=True)
    storage_path = models.TextField(unique=True)
    sha256 = FixedCharField(max_length=64)
    created_at = models.DateTimeField()

    class Meta(AcademicRecord.Meta):
        db_table = "rental_document"
        indexes = [models.Index(fields=["created_at"], name="ac_document_created_idx")]
        constraints = [
            models.CheckConstraint(condition=(models.Q(type__in=["contract", "initial_receipt"], extension__isnull=True) | models.Q(type__in=["extension_agreement", "extension_receipt"], extension__isnull=False)), name="ac_document_type_parent_valid"),
            models.CheckConstraint(condition=models.Q(number__regex=r"^DOC-[0-9A-Fa-f]{32}$"), name="ac_document_number_valid"),
            models.CheckConstraint(condition=models.Q(sha256__regex=r"^[0-9a-f]{64}$"), name="ac_document_hash_valid"),
            models.CheckConstraint(condition=~models.Q(storage_path=""), name="ac_document_path_present"),
        ]
