"""Server quotes and atomic contract creation using the existing booking service."""

import json
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID, uuid4

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.debug import sensitive_variables

from apps.academic_support import MAX_AMOUNT
from apps.accounts.models import Account
from apps.catalog.models import Product, ProductTariff
from apps.integrations.errors import IntegrationError
from apps.integrations.services import MAX_ADDRESS_TOKEN_LENGTH, get_organization_snapshot, verify_address_token
from apps.pickup_points.models import PickupPoint
from apps.reservations.services import MAX_BIGINT_ID, ReservationConflict, available_items, create_reservation

from .domain import ContractError, academic_mutation_lock, save_contract
from .models import RentalContract

CENT = Decimal("0.01")


def _validate_terms(product_id, pickup_point_id, duration_days):
    if (any(type(pk) is not int or not 1 <= pk <= MAX_BIGINT_ID for pk in (product_id, pickup_point_id))
            or type(duration_days) is not int or not 1 <= duration_days <= 365):
        raise ContractError("invalid_input", "Проверьте товар, пункт выдачи и срок от 1 до 365 дней.")


def _targets(product_id, point_id, *, lock=False):
    products, points = Product.objects.all(), PickupPoint.objects.all()
    if lock:
        products, points = products.select_for_update(no_key=True), points.select_for_update(no_key=True)
    product, point = products.filter(pk=product_id).first(), points.filter(pk=point_id).first()
    if product is None or point is None:
        raise ContractError("not_found", "Товар или пункт выдачи не найден.")
    return product, point


def _price(product_id, duration_days, at, *, lock=False):
    tariffs = ProductTariff.objects.filter(product_id=product_id, valid_from__lte=at).filter(
        models.Q(valid_to__isnull=True) | models.Q(valid_to__gt=at),
    )
    if lock:
        tariffs = tariffs.select_for_update(no_key=True)
    tariff = tariffs.first()
    if tariff is None or not tariff.hourly_rate.is_finite() or tariff.hourly_rate <= 0:
        raise ContractError("invalid_state", "У товара нет действующего положительного тарифа.")
    amount = (tariff.hourly_rate * 24 * duration_days).quantize(CENT, rounding=ROUND_HALF_UP)
    if not Decimal("1.00") <= amount <= MAX_AMOUNT:
        raise ContractError("invalid_input", "Стоимость выходит за допустимые пределы.")
    return tariff, amount


def quote_contract(*, product_id, pickup_point_id, duration_days):
    _validate_terms(product_id, pickup_point_id, duration_days)
    _targets(product_id, pickup_point_id)
    tariff, amount = _price(product_id, duration_days, timezone.now())
    return {
        "product_id": product_id, "pickup_point_id": pickup_point_id, "duration_days": duration_days,
        "hourly_rate_applied": format(tariff.hourly_rate, ".2f"), "initial_amount": format(amount, ".2f"), "currency": "RUB",
        "available_count": available_items(product_id, pickup_point_id).count(),
    }


def active_customer(customer_id, *, lock=False):
    customers = Account.objects.filter(is_active=True, account_type=Account.AccountType.CUSTOMER)
    if lock:
        customers = customers.select_for_update(no_key=True)
    customer = customers.filter(pk=customer_id).first() if isinstance(customer_id, UUID) else None
    if customer is None:
        raise ContractError("permission_denied", "Доступ разрешён только активному клиенту.")
    return customer


def _name(value):
    if isinstance(value, str):
        value = value.strip()
        if 1 <= len(value) <= 200 and all(char.isprintable() for char in value):
            return value
    raise ContractError("invalid_input", "Укажите корректное имя.")


@sensitive_variables("party_input")
def _normalize_party(party_type, party_input):
    if isinstance(party_input, dict):
        if party_type == RentalContract.PartyType.INDIVIDUAL and party_input.keys() == {"full_name", "address_token"}:
            token = party_input["address_token"]
            if isinstance(token, str) and 1 <= len(token) <= MAX_ADDRESS_TOKEN_LENGTH:
                return {"full_name": _name(party_input["full_name"]), "address_token": token}
        if (party_type == RentalContract.PartyType.ORGANIZATION
                and party_input.keys() == {"organization_id", "representative_name", "confirmed"}
                and party_input["confirmed"] is True):
            raw_id = party_input["organization_id"]
            try:
                org_id = str(UUID(str(raw_id))) if isinstance(raw_id, (str, UUID)) else None
            except ValueError:
                org_id = None
            if org_id is not None:
                return {"organization_id": org_id, "representative_name": _name(party_input["representative_name"]),
                        "confirmed": True}
    raise ContractError("invalid_input", "Проверьте реквизиты арендатора.")


@sensitive_variables("party")
def _party_snapshot(party_type, party, customer):
    try:
        if party_type == RentalContract.PartyType.INDIVIDUAL:
            return {"full_name": party["full_name"], "phone": customer.phone,
                    "address": verify_address_token(party["address_token"])}
        return {**get_organization_snapshot(party["organization_id"]),
                "representative_name": party["representative_name"], "phone": customer.phone}
    except IntegrationError as error:
        raise ContractError(error.code, "Не удалось подтвердить реквизиты арендатора.") from error


def _lessor_snapshot():
    data = {"name": settings.AC_LESSOR_NAME.strip(), "address": settings.AC_LESSOR_ADDRESS.strip(),
            "inn": settings.AC_LESSOR_INN.strip()}
    if not all(data.values()):
        raise ContractError("upstream_unavailable", "Реквизиты арендодателя пока недоступны.")
    return data


@sensitive_variables("canonical", "secret")
def _fingerprint(canonical, secret):
    return salted_hmac("contracts.creation.v1", canonical, secret=secret, algorithm="sha256").hexdigest()


@sensitive_variables("party_input", "party", "canonical", "snapshot")
@transaction.atomic
def create_contract(*, customer_id, product_id, pickup_point_id, duration_days, party_type, party_input,
                    creation_key, expected_initial_amount):
    """Return (contract, created). A valid retry beats mutable tariff and token TTL."""
    _validate_terms(product_id, pickup_point_id, duration_days)
    if (not isinstance(creation_key, UUID) or not isinstance(expected_initial_amount, Decimal)
            or not expected_initial_amount.is_finite() or not Decimal("1.00") <= expected_initial_amount <= MAX_AMOUNT
            or expected_initial_amount != expected_initial_amount.quantize(CENT, rounding=ROUND_HALF_UP)):
        raise ContractError("invalid_input", "Проверьте ключ оформления и ожидаемую цену.")
    party = _normalize_party(party_type, party_input)
    canonical = json.dumps([str(customer_id), str(creation_key), product_id, pickup_point_id, duration_days,
                            party_type, party, format(expected_initial_amount, ".2f")], sort_keys=True)
    academic_mutation_lock()
    active_customer(customer_id)
    previous = RentalContract.objects.filter(customer_id=customer_id, creation_key=creation_key).first()
    if previous is not None:
        active_customer(customer_id, lock=True)
        secrets = (settings.SECRET_KEY, *settings.SECRET_KEY_FALLBACKS)
        if not any(constant_time_compare(previous.creation_fingerprint, _fingerprint(canonical, key)) for key in secrets):
            raise ContractError("idempotency_conflict", "Ключ уже использован для другого запроса.")
        return previous, False

    product, point = _targets(product_id, pickup_point_id, lock=True)
    customer = active_customer(customer_id, lock=True)
    snapshot = _party_snapshot(party_type, party, customer)
    lessor = _lessor_snapshot()
    try:
        reservation = create_reservation(customer_account_id=customer.pk, product_id=product.pk,
                                         pickup_point_id=point.pk, request_id=uuid4())
    except PermissionDenied as error:
        raise ContractError("permission_denied", "Доступ разрешён только активному клиенту.") from error
    except ValidationError as error:
        raise ContractError("invalid_input", "Проверьте реквизиты бронирования.") from error
    except ReservationConflict as error:
        raise ContractError("no_availability", "В пункте выдачи нет свободного экземпляра.") from error

    now = reservation.created_at
    tariff, amount = _price(product.pk, duration_days, now, lock=True)
    if amount != expected_initial_amount:
        raise ContractError("stale_quote", "Цена изменилась. Рассчитайте стоимость снова.")
    end = now + timedelta(days=duration_days)
    ident = uuid4()
    contract = RentalContract(
        id=ident, number=f"AC-{ident.hex.upper()}", customer=customer, reservation=reservation,
        tariff=tariff, status=RentalContract.Status.AWAITING_PAYMENT, original_duration_days=duration_days,
        planned_start_at=now, planned_end_at=end, current_end_at=end, hourly_rate_applied=tariff.hourly_rate,
        initial_amount=amount, currency="RUB", party_type=party_type, party_snapshot=snapshot,
        lessor_snapshot=lessor, item_snapshot={"product_id": product.pk, "product_name": product.name,
                                               "pickup_point_id": point.pk, "pickup_point_name": point.name,
                                               "pickup_point_address": point.address},
        creation_key=creation_key, creation_fingerprint=_fingerprint(canonical, settings.SECRET_KEY),
        created_at=now, updated_at=now,
    )
    return save_contract(contract, event="created"), True
