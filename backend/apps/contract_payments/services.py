"""Owner-scoped sandbox payments. P1 owns every contract state transition.

Only the creator dispatches, after the reservation transaction has committed.
Unknown outcomes remain pending; replay and recovery never dispatch a charge.
"""
from datetime import datetime
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid5

from django.core.exceptions import ValidationError
from django.db import connection, models, transaction
from django.utils import timezone

from apps.academic_support import MAX_AMOUNT
from apps.contracts import services as contracts
from apps.payments.adapters import PaymentAdapterError, PaymentResult, get_payment_adapter
from apps.payments.models import Debt, PaymentMethod
from apps.payments.privacy import private_queries

from .models import ContractPayment, RentalExtension


class ContractPaymentError(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message
        super().__init__(message)


def _error(code):
    raise ContractPaymentError(code, "Операция оплаты недоступна.")


def _uuid(value):
    if not isinstance(value, UUID):
        _error("invalid_input")
    return value


def _timestamp(value):
    if not isinstance(value, datetime) or timezone.is_naive(value):
        _error("invalid_input")
    return value


def _amount(value):
    if (not isinstance(value, Decimal) or not value.is_finite()
            or not Decimal("1.00") <= value <= MAX_AMOUNT
            or value != value.quantize(Decimal("0.01"))):
        _error("invalid_state")
    return value


def _require_autocommit():
    # A savepoint cannot make pending durable or release locks before charge.
    if connection.in_atomic_block or not connection.get_autocommit():
        _error("invalid_state")


def _adapter():
    try:
        return get_payment_adapter()
    except PaymentAdapterError:
        _error("upstream_unavailable")


def _insert(record):
    record.full_clean()
    models.Model.save(record, force_insert=True)
    return record


def _update(record, **changes):
    if record.status != "pending":
        _error("conflict")
    for field, value in changes.items():
        setattr(record, field, value)
    record.full_clean()
    models.Model.save(record, update_fields=tuple(changes))


def _method(contract, *, initial):
    # P1 has locked the default/pinned methods before Contract. Do not lock
    # backwards here; match the existing safe issuance selector and validation.
    filters = dict(customer_account_id=contract.customer_id, status=PaymentMethod.Status.ACTIVE,
                   verification_status=PaymentMethod.VerificationStatus.CONFIRMED)
    if initial:
        filters["is_default"] = True
    else:
        filters["pk"] = contract.payment_method_id
    method = PaymentMethod.objects.filter(**filters).first()
    if method is None:
        _error("invalid_state")
    try:
        method.full_clean()
    except ValidationError:
        _error("invalid_state")
    return method


def _locked_owned(customer_id, contract_id):
    contracts.academic_mutation_lock()
    contract = contracts.lock_contract_for_payment(customer_id=customer_id, contract_id=contract_id)
    # P1 locking permits deactivated owners for trusted recovery; public calls
    # must additionally enforce a current active customer, including replay.
    contracts.get_contract(customer_id=customer_id, contract_id=contract_id)
    return contract


def _payment(payment_id):
    return ContractPayment.objects.select_related("extension", "contract").get(pk=payment_id)


def _replay(contract, key, purpose, expected=None):
    payment = ContractPayment.objects.select_related("extension").filter(idempotency_key=key).first()
    if payment is None:
        return None
    if (payment.contract_id != contract.pk or payment.purpose != purpose
            or (purpose == "extension" and
                (payment.extension is None or payment.extension.old_end_at != expected))):
        _error("idempotency_conflict")
    _consistent(payment, contract)
    return payment


def _consistent(payment, contract):
    """Check stored obligations, without rechecking eligibility of old replay."""
    _amount(payment.amount)
    if (payment.contract_id != contract.pk or payment.currency != "RUB"
            or payment.amount != contract.initial_amount
            or payment.payment_method.customer_account_id != contract.customer_id):
        _error("conflict")
    if payment.purpose == "initial":
        if payment.extension_id is not None:
            _error("conflict")
    elif payment.purpose == "extension":
        extension = payment.extension
        if (extension is None or extension.contract_id != contract.pk
                or extension.amount != payment.amount or extension.status != payment.status
                or extension.duration_days != contract.original_duration_days
                or payment.payment_method_id != contract.payment_method_id):
            _error("conflict")
        try:
            extension.clean()
        except ValidationError:
            _error("conflict")
    else:
        _error("conflict")
    # Failed initial attempts clear the pin. Historical replay must still work.
    if payment.status == "pending":
        if (payment.payment_method_id != contract.payment_method_id
                or contract.pending_operation_ref != payment.pk or contract.pending_kind != payment.purpose):
            _error("conflict")
        if payment.purpose == "extension" and (
                contract.pending_old_end_at != payment.extension.old_end_at
                or contract.pending_new_end_at != payment.extension.proposed_end_at):
            _error("conflict")


def _no_pending(contract):
    if (contract.pending_operation_ref is not None
            or ContractPayment.objects.filter(contract=contract, status="pending").exists()
            or RentalExtension.objects.filter(contract=contract, status="pending").exists()):
        _error("payment_pending")


def _dispatch(payment, adapter):
    try:
        result = adapter.charge(operation_id=payment.pk, amount=payment.amount,
                                idempotency_key=str(payment.idempotency_key))
    except Exception:
        # A transport/provider exception proves neither success nor failure.
        # Do not retry or expose raw adapter exceptions.
        return _payment(payment.pk)
    try:
        return record_contract_payment_result(payment_id=payment.pk, result=result)
    except ContractPaymentError as error:
        if error.code == "invalid_input":
            return _payment(payment.pk)
        raise


def pay_contract(*, customer_id, contract_id, idempotency_key):
    _require_autocommit()
    _uuid(customer_id), _uuid(contract_id), _uuid(idempotency_key)
    with transaction.atomic(), private_queries("default"):
        contract = _locked_owned(customer_id, contract_id)
        replay = _replay(contract, idempotency_key, "initial")
        if replay is not None:
            return _payment(replay.pk)
        _no_pending(contract)
        if contract.status != "awaiting_payment":
            _error("invalid_state")
        if Debt.objects.filter(rental__reservation__customer_account_id=customer_id, status="open").exists():
            _error("invalid_state")
        method = _method(contract, initial=True)
        adapter = _adapter()
        payment = _insert(ContractPayment(contract=contract, purpose="initial", payment_method=method,
            amount=_amount(contract.initial_amount), currency="RUB", idempotency_key=idempotency_key,
            status="pending", created_at=timezone.now()))
        contracts.mark_payment_pending(contract_id=contract.pk, operation_id=payment.pk,
                                      payment_method_id=method.pk, amount=payment.amount)
    return _dispatch(payment, adapter)


def quote_extension(*, customer_id, contract_id):
    _uuid(customer_id), _uuid(contract_id)
    terms = contracts.get_extension_terms(customer_id=customer_id, contract_id=contract_id)
    return dict(contract_id=contract_id, expected_current_end_at=terms["old_end_at"],
                new_end_at=terms["new_end_at"], duration_days=terms["duration_days"],
                amount=terms["amount"], currency=terms["currency"])


def extend_contract(*, customer_id, contract_id, expected_current_end_at, idempotency_key):
    _require_autocommit()
    _uuid(customer_id), _uuid(contract_id), _uuid(idempotency_key)
    _timestamp(expected_current_end_at)
    with transaction.atomic(), private_queries("default"):
        contract = _locked_owned(customer_id, contract_id)
        replay = _replay(contract, idempotency_key, "extension", expected_current_end_at)
        if replay is not None:
            return _payment(replay.pk)
        _no_pending(contract)
        terms = contracts.get_extension_terms(customer_id=customer_id, contract_id=contract_id)
        if terms["old_end_at"] != expected_current_end_at:
            _error("stale_quote")
        amount = _amount(terms["amount"])
        if contract.total_paid_amount + amount > MAX_AMOUNT:
            _error("invalid_state")
        method = _method(contract, initial=False)
        adapter = _adapter()
        now = timezone.now()
        extension = _insert(RentalExtension(contract=contract, old_end_at=terms["old_end_at"],
            proposed_end_at=terms["new_end_at"], duration_days=terms["duration_days"],
            amount=amount, status="pending", created_at=now))
        payment = _insert(ContractPayment(contract=contract, extension=extension, purpose="extension",
            payment_method=method, amount=amount, currency="RUB", idempotency_key=idempotency_key,
            status="pending", created_at=now))
        contracts.reserve_extension(contract_id=contract.pk, operation_id=payment.pk,
            expected_current_end_at=terms["old_end_at"], new_end_at=terms["new_end_at"], amount=amount)
    return _dispatch(payment, adapter)


def list_contract_payments(*, customer_id, contract_id):
    _uuid(customer_id), _uuid(contract_id)
    contracts.get_contract(customer_id=customer_id, contract_id=contract_id)
    return ContractPayment.objects.filter(contract_id=contract_id).select_related("contract", "extension").order_by("-created_at", "id")


def list_contract_extensions(*, customer_id, contract_id):
    _uuid(customer_id), _uuid(contract_id)
    contracts.get_contract(customer_id=customer_id, contract_id=contract_id)
    return RentalExtension.objects.filter(contract_id=contract_id).order_by("-created_at", "id")


def synthetic_external_id(payment):
    """Existing sandbox identity format; does not establish a terminal outcome."""
    return "test-" + str(uuid5(NAMESPACE_URL, f"beri-test-payment:{payment.pk}:{payment.idempotency_key}"))


def _validate_result(payment, result):
    # Only the existing local adapter is supported. This is not a production
    # webhook authentication; result must come from trusted server code.
    _adapter()
    if (not isinstance(result, PaymentResult) or not isinstance(result.status, str)
            or result.status not in {"pending", "succeeded", "failed"}
            or not isinstance(result.external_id, str)
            or result.external_id != synthetic_external_id(payment)
            or result.failure_code != ("test_declined" if result.status == "failed" else None)
            or (result.status != "failed" and result.failure_message is not None)
            or (result.status == "failed" and result.failure_message not in (None, "Synthetic payment failure."))):
        _error("invalid_input")


def record_contract_payment_result(*, payment_id, result):
    """Trusted server-only finalization; never charges or recreates operations."""
    _uuid(payment_id)
    with transaction.atomic(), private_queries("default"):
        contracts.academic_mutation_lock()
        identity = ContractPayment.objects.filter(pk=payment_id).values("contract_id", "contract__customer_id", "extension_id").first()
        if identity is None:
            _error("not_found")
        contract = contracts.lock_contract_for_payment(customer_id=identity["contract__customer_id"], contract_id=identity["contract_id"])
        # Contract precedes financial locks. Avoid locking nullable joined rows.
        extension = None
        if identity["extension_id"] is not None:
            extension = RentalExtension.objects.select_for_update().get(pk=identity["extension_id"])
        payment = ContractPayment.objects.select_for_update().get(pk=payment_id)
        if extension is not None:
            payment.extension = extension
        _validate_result(payment, result)
        _consistent(payment, contract)
        if payment.status != "pending":
            if (payment.status, payment.external_id, payment.failure_code) != (result.status, result.external_id, result.failure_code):
                _error("conflict")
            return _payment(payment.pk)
        if payment.external_id is not None and payment.external_id != result.external_id:
            _error("conflict")
        if result.status == "pending":
            if payment.external_id is None:
                _update(payment, external_id=result.external_id)
            return _payment(payment.pk)
        resolved = timezone.now()
        if payment.purpose == "initial":
            if result.status == "succeeded":
                contracts.confirm_initial_payment(contract_id=contract.pk, operation_id=payment.pk,
                    amount=payment.amount, resolved_at=resolved)
            else:
                contracts.reject_initial_payment(contract_id=contract.pk, operation_id=payment.pk, resolved_at=resolved)
        else:
            if result.status == "succeeded":
                contracts.apply_extension(contract_id=contract.pk, operation_id=payment.pk, extension_id=extension.pk,
                    expected_current_end_at=extension.old_end_at, new_end_at=extension.proposed_end_at,
                    amount=payment.amount, resolved_at=resolved)
            else:
                contracts.release_extension(contract_id=contract.pk, operation_id=payment.pk)
            _update(extension, status=result.status, resolved_at=resolved,
                    applied_at=resolved if result.status == "succeeded" else None)
        _update(payment, status=result.status, external_id=result.external_id,
                failure_code=result.failure_code, resolved_at=resolved)
        return _payment(payment.pk)
