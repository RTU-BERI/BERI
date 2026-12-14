"""Локальный симулятор. Любое изменение финансов начинается с блокировки клиента."""
import logging
import uuid
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Account
from apps.notifications.services import create_notification
from apps.rentals.models import Rental
from .models import Debt, Payment, PaymentMethod


class PaymentServiceError(ValueError):
    pass


def has_open_debt(customer_id):
    return Debt.objects.filter(rental__reservation__customer_account_id=customer_id, status="open").exists()


def lock_default_payment_method(customer_id):
    return PaymentMethod.objects.select_for_update().filter(
        customer_account_id=customer_id, is_default=True, status="active", verification_status="confirmed"
    ).first()


def _result(payment, status):
    """Запись результата и долга входит в одну транзакцию с созданием попытки."""
    if status not in Payment.Status.values:
        raise PaymentServiceError("Неизвестный результат оплаты.")
    rental = payment.rental
    owner = rental.reservation.customer_account_id
    now = timezone.now()
    payment.status = status
    if status == "pending":
        payment.save()
        return
    payment.resolved_at = now
    if status == "failed":
        payment.failure_code = "test_declined"
    payment.save()
    success = status == "succeeded"
    create_notification(
        owner, f"payment_{status}", "payment", payment.pk, "result",
        f"Учебная оплата на сумму {payment.amount} ₽.",
    )
    if success:
        Debt.objects.filter(rental=rental, status="open").update(status="paid", settled_at=now)
    else:
        debt, created = Debt.objects.get_or_create(
            rental=rental, defaults={"amount": payment.amount, "status": "open", "created_at": now})
        if created:
            create_notification(
                owner, "debt_created", "debt", debt.pk, "created",
                f"К погашению {debt.amount} ₽.",
            )


@transaction.atomic
def _pay(owner, rental_id, key, debt_id=None):
    customer = Account.objects.select_for_update().get(pk=owner)
    if debt_id and (not customer.is_active or customer.account_type != "customer"):
        raise PermissionDenied
    rental = Rental.objects.select_for_update().get(
        pk=rental_id, reservation__customer_account=customer, status="completed", final_amount__gt=0)
    attempts = rental.payments.order_by("created_at", "pk")
    if debt_id is None:
        first = attempts.first()
        if first:
            return first
    else:
        debt = Debt.objects.get(pk=debt_id, rental=rental)
        if debt.amount != rental.final_amount or (key.startswith("rental:") and key.endswith(":initial")):
            raise PaymentServiceError("Проверьте сумму долга и ключ.")
        replay = Payment.objects.filter(idempotency_key=key).first()
        if replay and replay.rental_id != rental.pk:
            raise PaymentServiceError("Ключ занят.")
        if replay:
            return replay
        if debt.status == "paid":
            return attempts.get(status="succeeded")
        if attempts.filter(status__in=["pending", "succeeded"]).exists():
            raise PaymentServiceError("Повторная оплата недоступна.")

    method = rental.payment_method
    if (not settings.DEBUG or settings.PAYMENT_ADAPTER != "test" or method.customer_account_id != owner
            or method.status != "active" or method.verification_status != "confirmed"):
        raise PaymentServiceError("Учебное средство недоступно.")
    payment = Payment(rental=rental, payment_method=method, amount=rental.final_amount,
                      idempotency_key=key, created_at=timezone.now())
    _result(payment, settings.PAYMENT_TEST_SCENARIO)
    return payment


def settle_debt(*, customer_account_id, debt_id, idempotency_key):
    debt = Debt.objects.get(pk=debt_id, rental__reservation__customer_account_id=customer_account_id)
    return _pay(customer_account_id, debt.rental_id, idempotency_key, debt.pk)


def initial_payment(rental_id):
    try:
        owner = Rental.objects.values_list("reservation__customer_account_id", flat=True).get(pk=rental_id)
        return _pay(owner, rental_id, f"rental:{rental_id}:initial")
    except Exception:
        # Возврат уже принят. Фоновая проверка подберёт аренду без попытки.
        logging.getLogger(__name__).warning("Проверьте оплату аренды %s", rental_id)


@transaction.atomic
def resolve_pending(payment_id, status):
    """Фиксирует конечный исход существующей попытки под блокировкой клиента."""
    if not settings.DEBUG or settings.PAYMENT_ADAPTER != "test" or status not in ("succeeded", "failed"):
        raise PaymentServiceError("Требуется конечный учебный результат.")
    owner = Payment.objects.values_list("rental__reservation__customer_account_id", flat=True).get(pk=payment_id)
    Account.objects.select_for_update().get(pk=owner)
    payment = Payment.objects.select_for_update().get(pk=payment_id, status="pending")
    _result(payment, status)


def resolve_due_payments():
    cutoff = timezone.now() - timedelta(seconds=settings.PAYMENT_PENDING_DELAY_SECONDS)
    due = Payment.objects.filter(status="pending", created_at__lte=cutoff)
    for payment_id in due.values_list("pk", flat=True).iterator():
        try:
            resolve_pending(payment_id, settings.PAYMENT_PENDING_RESULT)
        except Payment.DoesNotExist:
            continue  # Пока ждали блокировку, другой вызов завершил попытку.
        except Exception:
            logging.getLogger(__name__).exception("Не удалось завершить учебный платёж %s", payment_id)


def _new_test_method(customer, *, is_default):
    if not settings.DEBUG or settings.PAYMENT_ADAPTER != "test":
        raise PermissionDenied("Тестовые средства недоступны.")
    return PaymentMethod.objects.create(
        customer_account=customer, external_id=f"test-{uuid.uuid4()}", is_default=is_default,
        status="active", verification_status="confirmed", created_at=timezone.now())


def manage_payment_method(*, customer_account_id, action, method_id=None):
    """Serialize method writes with issuance/billing using Account -> Method locks."""
    with transaction.atomic():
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
            methods.filter(is_default=True).exclude(pk=method.pk).update(is_default=False)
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
        method.save(update_fields=("is_default", "status", "deactivated_at"))
        return method
