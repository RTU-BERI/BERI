"""Read confirmed business facts; never perform a financial transition."""
from decimal import Decimal

from .errors import DocumentError

INITIAL_TYPES = ("contract", "initial_receipt")
EXTENSION_TYPES = ("extension_agreement", "extension_receipt")


def expected_types(payment):
    if payment.status != "succeeded":
        return ()
    if payment.purpose == "initial" and payment.extension_id is None:
        return INITIAL_TYPES
    if payment.purpose == "extension" and payment.extension_id is not None:
        extension = payment.extension
        if (extension.status == "succeeded" and extension.applied_at is not None
                and extension.resolved_at is not None and extension.contract_id == payment.contract_id):
            return EXTENSION_TYPES
    return ()


def validate_event(payment, document_type):
    contract = payment.contract
    if (document_type not in expected_types(payment) or payment.resolved_at is None
            or payment.currency != "RUB" or contract.currency != "RUB"
            or not isinstance(payment.amount, Decimal) or not payment.amount.is_finite()
            or payment.amount <= 0):
        raise DocumentError("invalid_event")
    if payment.purpose == "initial":
        if (payment.amount != contract.initial_amount
                or contract.initial_paid_operation_ref != payment.pk or contract.paid_at is None):
            raise DocumentError("invalid_event")
    else:
        extension = payment.extension
        if (extension.amount != payment.amount or extension.proposed_end_at <= extension.old_end_at
                or extension.applied_at < extension.resolved_at):
            raise DocumentError("invalid_event")


def event_key(document_type, payment_id):
    return f"{document_type}:{payment_id}"
