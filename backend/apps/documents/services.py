"""Owner-scoped reads for P4/P6; no physical paths in the document DTO."""
from datetime import timezone as utc
from uuid import UUID

from apps.accounts.models import Account
from apps.contract_payments.models import ContractPayment
from apps.contracts.models import RentalContract
from .errors import DocumentError
from .events import event_key, expected_types
from .models import RentalDocument
from .storage import open_verified

__all__ = ["DocumentError", "list_contract_documents", "get_document_for_download"]


def _uuid(value):
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise DocumentError("not_found") from None


def _customer(customer_id):
    customer_id = _uuid(customer_id)
    if not Account.objects.filter(pk=customer_id, is_active=True, account_type=Account.AccountType.CUSTOMER).exists():
        raise DocumentError("permission_denied")
    return customer_id


def document_dto(document):
    return {
        "id": str(document.pk), "type": document.type, "number": document.number,
        "created_at": document.created_at.astimezone(utc.utc).isoformat().replace("+00:00", "Z"),
        "payment_id": str(document.payment_id) if document.payment_id else None,
        "extension_id": str(document.extension_id) if document.extension_id else None,
        "download_url": f"/api/documents/{document.pk}/download/",
    }


def list_contract_documents(*, customer_id, contract_id):
    customer_id, contract_id = _customer(customer_id), _uuid(contract_id)
    if not RentalContract.objects.filter(pk=contract_id, customer_id=customer_id).exists():
        raise DocumentError("not_found")
    payments = list(ContractPayment.objects.filter(contract_id=contract_id, status="succeeded").select_related("extension").order_by("created_at", "id"))
    documents = list(RentalDocument.objects.filter(contract_id=contract_id).order_by("-created_at", "id"))
    ready = {document.event_key for document in documents}
    pending = []
    for payment in payments:
        for kind in expected_types(payment):
            if event_key(kind, payment.pk) not in ready and kind not in pending:
                pending.append(kind)
    return {"documents": [document_dto(document) for document in documents], "pending_types": pending}


def get_document_for_download(*, customer_id, document_id):
    """Return (safe Document DTO, verified stream). The caller MUST close it.

    P4 passes the stream to its sender; HTTP FileResponse owns/closes it.
    Never return an absolute path, adapter data or raw exception.
    """
    customer_id = _customer(customer_id)
    document = RentalDocument.objects.filter(pk=_uuid(document_id), contract__customer_id=customer_id).first()
    if document is None:
        raise DocumentError("not_found")
    return document_dto(document), open_verified(document.storage_path, document.sha256)
