"""Eventual PDF generation outside P1/P2 transactions; PostgreSQL event locks."""
from contextlib import contextmanager
import hashlib
from uuid import UUID, uuid5

from django.db import connection, models, transaction
from django.utils import timezone
from apps.contract_payments.models import ContractPayment
from apps.payments.privacy import private_queries
from .errors import DocumentError
from .events import event_key, validate_event
from .models import RentalDocument
from .pdf import render_pdf
from . import storage

DOCUMENT_NAMESPACE = UUID("189a647e-5a25-4bfc-899c-8e58464d574c")


@contextmanager
def event_lock(key):
    if connection.vendor != "postgresql" or connection.in_atomic_block or not connection.get_autocommit():
        raise DocumentError("invalid_generation_context")
    lock_id = int.from_bytes(hashlib.sha256(key.encode("ascii")).digest()[:4], "big", signed=True)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(42612027, %s)", [lock_id])
        acquired = cursor.fetchone()[0]
    if not acquired:
        raise DocumentError("event_busy")
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(42612027, %s)", [lock_id])


def generate_document(*, payment_id, document_type, repair_files=False):
    """Return (document, created); never rewrite a healthy historical PDF."""
    try:
        payment_id = UUID(str(payment_id))
    except (ValueError, TypeError, AttributeError):
        raise DocumentError("invalid_event") from None
    if document_type not in RentalDocument.Type.values:
        raise DocumentError("invalid_event")
    key = event_key(document_type, payment_id)
    with event_lock(key):
        with private_queries("default"):
            payment = ContractPayment.objects.select_related("contract", "extension").filter(pk=payment_id).first()
        if payment is None:
            raise DocumentError("invalid_event")
        validate_event(payment, document_type)
        document = RentalDocument.objects.filter(event_key=key).first()
        if document is not None:
            if (document.contract_id != payment.contract_id or document.payment_id != payment.pk
                    or document.extension_id != payment.extension_id or document.type != document_type):
                raise DocumentError("invalid_event")
            try:
                storage.open_verified(document.storage_path, document.sha256).close()
                return document, False
            except DocumentError:
                if not repair_files:
                    raise
            content = render_pdf(payment=payment, document_type=document_type, number=document.number)
            if storage.validate_pdf(content) != document.sha256:
                raise DocumentError("repair_checksum_mismatch")
            storage.publish(document.storage_path, content, repair=True)
            return document, False
        identifier = uuid5(DOCUMENT_NAMESPACE, key)
        number, name = "DOC-" + identifier.hex, f"{identifier}.pdf"
        content = render_pdf(payment=payment, document_type=document_type, number=number)
        checksum = storage.validate_pdf(content)
        if storage.path_for(name).exists():
            # Adopt only this event's exact complete orphan after SQL/commit failure.
            storage.open_verified(name, checksum).close()
        else:
            storage.publish(name, content)
        document = RentalDocument(id=identifier, contract_id=payment.contract_id,
            extension_id=payment.extension_id, payment_id=payment.pk, type=document_type,
            event_key=key, number=number, storage_path=name, sha256=checksum, created_at=timezone.now())
        # A failed/unknown commit leaves an owned complete orphan for exact-byte
        # adoption on retry. Do not delete it: commit may actually have succeeded.
        with transaction.atomic():
            document.full_clean()
            models.Model.save(document, force_insert=True)
        return document, True
