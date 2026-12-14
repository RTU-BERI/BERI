"""Trusted payment-attempt orchestration."""

import logging
import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, models, transaction
from django.utils import timezone

from apps.payments.adapters import (
    PaymentAdapterError,
    PaymentResult,
    get_payment_adapter, valid_key,
)
from apps.accounts.models import Account
from apps.payments.models import Debt, Payment, PaymentMethod
from apps.payments.privacy import private_queries
from apps.rentals.models import Rental
from apps.notifications.models import Notification
from apps.notifications.services import create_notification

class PaymentServiceError(ValueError):
    """Raised when a payment attempt cannot be processed safely."""


def has_open_debt(customer_id):
    return Debt.objects.filter(
        rental__reservation__customer_account_id=customer_id,
        status=Debt.Status.OPEN,
    ).exists()


def lock_default_payment_method(customer_id):
    """Return a validated default method while the caller holds the account lock."""
    method = PaymentMethod.objects.select_for_update(no_key=True).filter(
        customer_account_id=customer_id, is_default=True,
        status=PaymentMethod.Status.ACTIVE, verification_status=PaymentMethod.VerificationStatus.CONFIRMED,
    ).first()
    if method:
        method.full_clean()
    return method


def _check_replay(payment, rental):
    if (payment.rental_id != rental.pk or payment.payment_method_id != rental.payment_method_id
            or payment.amount != rental.final_amount):
        raise PaymentServiceError("Idempotency key was already used for another payment request.")


def _lock_rental(rental_id):
    """Share the Customer lock used by issuance, then lock only Rental itself."""
    owner_id = Rental.objects.filter(pk=rental_id).values_list(
        "reservation__customer_account_id", flat=True,
    ).first()
    if owner_id is None:
        raise PaymentServiceError("Rental was not found.")
    customer = Account.objects.select_for_update(no_key=True).get(pk=owner_id)
    rental = Rental.objects.select_for_update(of=("self",)).select_related(
        "reservation", "payment_method",
    ).get(pk=rental_id)
    if rental.reservation.customer_account_id != customer.pk:
        raise PaymentServiceError("Rental ownership changed.")
    if rental.status != Rental.Status.COMPLETED:
        raise PaymentServiceError("Rental is not completed.")
    amount = rental.final_amount
    if not isinstance(amount, Decimal) or not amount.is_finite() or amount <= 0:
        raise PaymentServiceError("Rental amount is not payable.")
    return customer, rental


def _sync_debt(rental, payment, now):
    """Caller holds Customer -> Rental -> Payment. Debt is always locked last."""
    _check_replay(payment, rental)
    if rental.payment_method.customer_account_id != rental.reservation.customer_account_id:
        raise PaymentServiceError("Payment does not cover the rental obligation.")
    debt = Debt.objects.select_for_update().filter(rental=rental).first()
    if debt is not None:
        if debt.amount != rental.final_amount:
            raise PaymentServiceError("Debt amount does not match the rental.")
        debt.full_clean()
    if payment.status == Payment.Status.PENDING:
        return debt
    # A historical failed replay must never reopen a subsequently paid debt.
    succeeded = Payment.objects.filter(rental=rental, status=Payment.Status.SUCCEEDED).first()
    if succeeded is not None:
        _check_replay(succeeded, rental)
        if debt is not None and debt.status == Debt.Status.OPEN:
            debt.status, debt.settled_at = Debt.Status.PAID, now
            debt.full_clean()
            models.Model.save(debt, update_fields=("status", "settled_at"))
    elif debt is not None and debt.status == Debt.Status.PAID:
        raise PaymentServiceError("Paid debt has no successful payment.")
    elif payment.status == Payment.Status.FAILED and debt is None:
        debt = Debt(rental=rental, amount=rental.final_amount,
                    status=Debt.Status.OPEN, created_at=now)
        debt.full_clean()
        models.Model.save(debt, force_insert=True)

        create_notification(
            account_id=rental.reservation.customer_account_id,
            notification_type=Notification.Type.DEBT_CREATED,
            title="Debt created",
            message="An outstanding debt has been created for your rental.",
            event_key=f"debt:{debt.pk}:created",
            related_object_type="debt",
            related_object_id=debt.pk,
        )
    return debt


def create_payment_attempt(*, rental_id, idempotency_key,
                           customer_account_id=None, debt_id=None):
    """Только создатель pending вызывает адаптер, строго между двумя транзакциями."""
    key = idempotency_key
    if not valid_key(key):
        raise PaymentServiceError("A valid idempotency key is required.")
    with transaction.atomic(), private_queries("default"):
        customer, rental = _lock_rental(rental_id)
        if customer_account_id is not None and (
            customer.pk != customer_account_id or not customer.is_active
            or customer.account_type != Account.AccountType.CUSTOMER
        ):
            raise PermissionDenied("Недостаточно прав для погашения задолженности.")

        if debt_id is not None:
            if customer_account_id is None:
                raise PermissionDenied("Погашение требует удостоверенного владельца.")
            if key.startswith("rental:") and key.endswith(":initial"):
                raise PaymentServiceError("Ключ зарезервирован для автоматической оплаты.")
            debt = Debt.objects.filter(pk=debt_id, rental=rental).first()
            if debt is None or debt.amount != rental.final_amount:
                raise PaymentServiceError("Debt is missing or its amount is inconsistent.")
            try:
                debt.full_clean()
            except ValidationError as exc:
                raise PaymentServiceError("Debt history is inconsistent.") from exc
        elif key == f"rental:{rental.pk}:initial":
            # Проверка под блокировкой защищает восстановление даже при другом ключе попытки.
            previous = rental.payments.first()
            if previous:
                return previous

        attempts = rental.payments.select_for_update()
        existing = Payment.objects.filter(idempotency_key=key).first()
        if existing:
            _check_replay(existing, rental)  # чужой платёж не блокируем
            payment = attempts.get(pk=existing.pk)
            _sync_debt(rental, payment, timezone.now())
            return payment
        succeeded = attempts.filter(status=Payment.Status.SUCCEEDED).first()
        if succeeded:
            if debt_id is None:
                raise PaymentServiceError("Rental already has a successful payment.")
            _sync_debt(rental, succeeded, timezone.now())
            return succeeded
        if attempts.filter(status=Payment.Status.PENDING).exists():
            raise PaymentServiceError("Another payment attempt is already pending.")
        if debt_id is not None and debt.status != Debt.Status.OPEN:
            raise PaymentServiceError("Debt is not open.")

        method = rental.payment_method
        if (method.customer_account_id != customer.pk or method.status != "active"
                or method.verification_status != "confirmed"):
            raise PaymentServiceError("Payment method is not usable by this customer.")
        try:
            adapter = get_payment_adapter()
        except PaymentAdapterError as exc:
            raise PaymentServiceError("Payment processing is currently unavailable.") from exc
        payment = Payment(rental=rental, payment_method=method, idempotency_key=key,
                          amount=rental.final_amount, status=Payment.Status.PENDING, created_at=timezone.now())
        try:
            payment.full_clean()
            models.Model.save(payment, force_insert=True)
        except (IntegrityError, ValidationError) as exc:
            raise PaymentServiceError("Payment attempt conflicts with an existing operation.") from exc

    # A crash/unknown adapter error leaves pending. Replays never charge again.
    try:
        result = adapter.charge(operation_id=payment.pk, amount=payment.amount, idempotency_key=key)
    except PaymentAdapterError as exc:
        raise PaymentServiceError("Payment adapter rejected the request.") from exc
    return record_payment_result(payment_id=payment.pk, result=result)


def record_payment_result(*, payment_id, result):
    """Только внутреннее подтверждение результата. Повтор не меняет финальный статус."""
    if (not isinstance(result, PaymentResult) or result.status not in Payment.Status.values
            or not valid_key(result.external_id)):
        raise PaymentServiceError("Payment adapter returned an invalid result.")
    if result.status != Payment.Status.FAILED and (
        result.failure_code is not None or result.failure_message is not None
    ):
        raise PaymentServiceError("Non-failed payment has failure details.")
    if (result.failure_code is not None and (
        not isinstance(result.failure_code, str) or len(result.failure_code) > 100
    )) or (result.failure_message is not None and not isinstance(result.failure_message, str)):
        raise PaymentServiceError("Invalid payment failure details.")
    rental_id = Payment.objects.filter(pk=payment_id).values_list("rental_id", flat=True).first()
    if rental_id is None:
        raise PaymentServiceError("Payment was not found.")
    try:
        with transaction.atomic(), private_queries("default"):
            _, rental = _lock_rental(rental_id)
            payment = Payment.objects.select_for_update().get(pk=payment_id)
            if payment.rental_id != rental.pk:
                raise PaymentServiceError("Payment rental changed.")
            if payment.external_id is not None and payment.external_id != result.external_id:
                raise PaymentServiceError("Provider operation does not match the saved attempt.")
            if payment.status != Payment.Status.PENDING:
                if (payment.status != result.status or payment.failure_code != result.failure_code
                        or payment.failure_message != result.failure_message):
                    raise PaymentServiceError("A terminal payment result cannot be overwritten.")
                _sync_debt(rental, payment, timezone.now())
                return payment
            now = timezone.now()
            payment.external_id = result.external_id
            payment.status = result.status
            if result.status != Payment.Status.PENDING:
                payment.resolved_at = now
                payment.failure_code = result.failure_code
                payment.failure_message = result.failure_message
            payment.full_clean()
            models.Model.save(payment, update_fields=(
                "external_id", "status", "resolved_at", "failure_code", "failure_message",
            ))
            _sync_debt(rental, payment, now)

            if payment.status != Payment.Status.PENDING:
                if payment.status == Payment.Status.SUCCEEDED:
                    kind = Notification.Type.PAYMENT_SUCCEEDED
                    title = "Payment successful"
                    message = "Your rental payment has been successfully processed."
                else:
                    kind = Notification.Type.PAYMENT_FAILED
                    title = "Payment failed"
                    message = "Your rental payment could not be processed."
                create_notification(
                    account_id=rental.reservation.customer_account_id,
                    notification_type=kind,
                    title=title,
                    message=message,
                    event_key=f"payment:{payment.pk}:result",
                    related_object_type="payment",
                    related_object_id=payment.pk,
                )
            return payment
    except (IntegrityError, ValidationError) as exc:
        raise PaymentServiceError("Financial result conflicts with saved history.") from exc


def settle_debt(*, customer_account_id, debt_id, idempotency_key):
    """Owner-only full settlement through the existing payment attempt service."""
    rental_id = Debt.objects.filter(
        pk=debt_id, rental__reservation__customer_account_id=customer_account_id,
    ).values_list("rental_id", flat=True).first()
    if rental_id is None:
        raise PermissionDenied("Недостаточно прав для погашения задолженности.")
    return create_payment_attempt(
        rental_id=rental_id, idempotency_key=idempotency_key,
        customer_account_id=customer_account_id, debt_id=debt_id,
    )


def initial_payment(rental_id):
    """One initial operation; callers/recovery may retry preparation, never a charge."""
    try:
        if not Rental.objects.filter(pk=rental_id, status=Rental.Status.COMPLETED, final_amount__gt=0).exists():
            return
        return create_payment_attempt(rental_id=rental_id, idempotency_key=f"rental:{rental_id}:initial")
    except Exception:
        # Return is committed. No adapter payload/token or traceback in this log.
        logging.getLogger(__name__).warning("Initial rental payment requires review: %s", rental_id)


def _new_test_method(customer, *, is_default):
    if not settings.DEBUG:
        raise PermissionDenied("Тестовые средства недоступны.")
    method = PaymentMethod(customer_account=customer, external_id=f"test-{uuid.uuid4()}",
        is_default=is_default, status=PaymentMethod.Status.ACTIVE,
        verification_status=PaymentMethod.VerificationStatus.CONFIRMED, created_at=timezone.now())
    with private_queries("default"):
        method.full_clean()
        models.Model.save(method, force_insert=True)
    return method


def manage_payment_method(*, customer_account_id, action, method_id=None):
    """Serialize method writes with issuance/billing using Account -> Method locks."""
    with transaction.atomic(), private_queries("default"):
        customer = Account.objects.select_for_update(no_key=True).filter(
            pk=customer_account_id, is_active=True, account_type=Account.AccountType.CUSTOMER,
        ).first()
        if customer is None:
            raise PermissionDenied("Нужен активный клиент.")
        if action == "create":
            if not (settings.DEBUG and settings.BERI_LOCAL_BIND_CONFIRMED
                    and settings.PAYMENT_ADAPTER == "test"):
                raise PermissionDenied("Создание доступно только в локальном sandbox.")
            return _new_test_method(customer, is_default=False)
        if action not in {"default", "deactivate"}:
            raise PaymentServiceError("Unknown payment-method operation.")
        methods = customer.payment_methods.select_for_update()
        method = methods.filter(pk=method_id).first()
        if method is None:
            raise PermissionDenied("Средство не найдено.")
        if action == "default":
            if method.status != "active" or method.verification_status != "confirmed":
                raise PaymentServiceError("Нельзя назначить это средство основным.")
            previous = methods.filter(is_default=True).exclude(pk=method.pk).first()
            if previous:
                previous.is_default = False
                models.Model.save(previous, update_fields=("is_default",))
            method.is_default = True
        elif method.status == "inactive":
            return method
        else:
            rentals = method.rentals.all()
            unpaid = rentals.filter(status=Rental.Status.COMPLETED, final_amount__gt=0).exclude(
                payments__status=Payment.Status.SUCCEEDED)
            if (rentals.filter(status=Rental.Status.ACTIVE).exists() or unpaid.exists()
                    or rentals.filter(debt__status=Debt.Status.OPEN).exists()):
                raise PaymentServiceError("Средство необходимо для оплаты аренды или долга.")
            method.status, method.deactivated_at, method.is_default = "inactive", timezone.now(), False
        method.full_clean()
        models.Model.save(method, update_fields=("is_default", "status", "deactivated_at"))
        return method
