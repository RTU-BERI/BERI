"""DaData/CBR services. P1 snapshot/token reads never perform external IO."""
import re
import time
import uuid
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP, localcontext

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core import signing
from django.core.cache import cache
from django.db import connection
from django.db.models import Count, Subquery
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from apps.accounts.models import Account
from . import clients
from .errors import IntegrationError
from .models import ExchangeRate, Organization
from .persistence import _save_organizations, _save_rates
from .serializers import OrganizationSerializer

ADDRESS_SALT = "beri.academic.address.v1"
ADDRESS_TTL = 900
MAX_ADDRESS_TOKEN_LENGTH = 32768  # Covers JSON-escaped 1000-character Unicode addresses.
MAX_AMOUNT = Decimal("9999999999.99")
CBR_LOCK = (42612026, 5)  # Session lock, distinct from the P1 transaction lock.


def _customer(customer_id):
    try:
        account = Account.objects.filter(pk=customer_id, is_active=True, account_type="customer").first()
    except (ValidationError, ValueError, TypeError):
        account = None
    if account is None:
        raise IntegrationError("permission_denied")
    return account


def _dadata_budget(customer_id):
    # Fixed UTC-minute windows; cache.add/incr are atomic in the configured LocMemCache.
    # Scope is this process (per account, combined party/address). See docs for multiworker limits.
    key = f"ac:p5:dadata:{customer_id}:{int(time.time()) // 60}"
    cache.add(key, 0, timeout=65)
    try:
        count = cache.incr(key)
    except ValueError:
        raise IntegrationError("upstream_unavailable") from None
    if count > 30:
        raise IntegrationError("rate_limited")


def _text(value, maximum):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or any(ord(c) < 32 for c in value):
        raise ValueError
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise ValueError from None
    return value.strip()


@sensitive_variables("api_key", "query", "suggestions")
def _dadata_call(customer_id, query, fetch):
    _customer(customer_id)
    clients.require_autocommit()
    api_key = settings.DADATA_API_KEY
    if not isinstance(api_key, str) or not api_key.strip() or "\n" in api_key or "\r" in api_key:
        raise IntegrationError("upstream_unavailable")
    _dadata_budget(customer_id)
    return fetch(query, api_key)


def search_organizations(*, customer_id, inn):
    if not isinstance(inn, str) or re.fullmatch(r"[0-9]{10}", inn) is None:
        raise IntegrationError("invalid_input")
    suggestions = _dadata_call(customer_id, inn, clients.fetch_organizations)
    rows = {}
    invalid_matching = False
    fetched_at = timezone.now()
    for suggestion in suggestions:
        if not isinstance(suggestion, dict) or not isinstance(suggestion.get("data"), dict):
            invalid_matching = True
            continue
        data = suggestion["data"]
        if data.get("type") != "LEGAL" or data.get("inn") != inn:
            continue
        try:
            ogrn = data.get("ogrn")
            if not isinstance(ogrn, str) or re.fullmatch(r"[0-9]{13}", ogrn) is None:
                raise ValueError
            kpp = data.get("kpp")
            if kpp is None or kpp == "":
                kpp = ""
            elif not isinstance(kpp, str) or len(kpp) > 9 or any(ord(c) < 32 for c in kpp):
                raise ValueError
            else:
                kpp = kpp.strip()
                try:
                    kpp.encode("utf-8")
                except UnicodeError:
                    raise ValueError from None
            names, address = data.get("name"), data.get("address")
            if not isinstance(names, dict) or not isinstance(address, dict):
                raise ValueError
            row = dict(inn=inn, kpp=kpp, ogrn=ogrn,
                       name=_text(names.get("full_with_opf"), 500),
                       legal_address=_text(address.get("value"), 1000),
                       source="dadata", fetched_at=fetched_at)
            key = (inn, kpp)
            if key in rows and rows[key] != row:
                raise IntegrationError("upstream_unavailable")
            rows[key] = row
        except (ValueError, TypeError):
            invalid_matching = True
    if invalid_matching and not rows:
        raise IntegrationError("upstream_unavailable")
    return list(OrganizationSerializer(_save_organizations(list(rows.values())), many=True).data)


def get_organization_snapshot(organization_id):
    invalid = False
    try:
        pk = uuid.UUID(str(organization_id))
    except (ValueError, TypeError, AttributeError):
        invalid = True
    if invalid:
        raise IntegrationError("invalid_input")
    obj = Organization.objects.filter(pk=pk).first()
    if obj is None:
        raise IntegrationError("not_found")
    dto = dict(OrganizationSerializer(obj).data)
    return {"organization_id": dto["id"], **{k: dto[k] for k in (
        "inn", "kpp", "ogrn", "name", "legal_address", "fetched_at")}}


def _address(payload):
    if not isinstance(payload, dict) or set(payload) != {"value", "fias_id"}:
        raise ValueError
    value = _text(payload["value"], 1000)
    fias_id = payload["fias_id"]
    if fias_id is not None:
        if not isinstance(fias_id, str):
            raise ValueError
        fias_id = str(uuid.UUID(fias_id))
    return {"value": value, "fias_id": fias_id}


@sensitive_variables("query", "suggestions", "suggestion", "payload")
def suggest_addresses(*, customer_id, query):
    invalid = False
    try:
        query = _text(query, 200)
        if len(query) < 3:
            raise ValueError
    except (ValueError, TypeError):
        invalid = True
    if invalid:
        raise IntegrationError("invalid_input")
    suggestions = _dadata_call(customer_id, query, clients.fetch_addresses)
    result = []
    for suggestion in suggestions:
        invalid = False
        try:
            data = suggestion["data"]
            fias_id = data.get("fias_id") or None
            payload = _address({"value": suggestion["value"], "fias_id": fias_id})
        except (ValueError, TypeError, KeyError, AttributeError):
            invalid = True
        if invalid:
            raise IntegrationError("upstream_unavailable")
        result.append({**payload, "address_token": signing.dumps(payload, salt=ADDRESS_SALT)})
    return result


@sensitive_variables("token", "payload")
def verify_address_token(token):
    invalid = False
    if not isinstance(token, str) or not token or len(token) > MAX_ADDRESS_TOKEN_LENGTH:
        raise IntegrationError("invalid_input")
    try:
        payload = signing.loads(token, salt=ADDRESS_SALT, max_age=ADDRESS_TTL)
        address = _address(payload)
    except (signing.BadSignature, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        invalid = True
    if invalid:
        raise IntegrationError("invalid_input")
    return address


def _cached_pair():
    complete_dates = (ExchangeRate.objects.filter(currency__in=["USD", "EUR"])
                      .values("rate_date").annotate(size=Count("currency"))
                      .filter(size=2).order_by("-rate_date").values("rate_date")[:1])
    # Both currencies and all fields are read in ONE PostgreSQL statement/snapshot.
    return list(ExchangeRate.objects.filter(rate_date=Subquery(complete_dates)).order_by("currency"))


def _is_stale(pair):
    return not pair or timezone.now() - min(row.fetched_at for row in pair) > timedelta(hours=36)


def refresh_exchange_rates(*, _automatic=False):
    clients.require_autocommit()
    if _automatic and not cache.add("ac:p5:cbr:auto-refresh", True, timeout=60):
        raise IntegrationError("upstream_unavailable")
    # Session advisory lock spans IO but NOT a DB transaction. Always released.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s,%s)", CBR_LOCK)
        acquired = cursor.fetchone()[0]
    if not acquired:
        raise IntegrationError("upstream_unavailable")
    try:
        if _automatic:
            current = _cached_pair()
            if not _is_stale(current):
                return current
        values = clients.fetch_rates()
        return _save_rates(values, timezone.now())
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s,%s)", CBR_LOCK)


def _amount(value):
    if value is None:
        return None
    if not isinstance(value, str) or re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,2})?", value) is None:
        raise IntegrationError("invalid_input")
    amount = Decimal(value)
    if not amount.is_finite() or not 0 <= amount <= MAX_AMOUNT:
        raise IntegrationError("invalid_input")
    return amount


def get_exchange_rates(*, amount=None):
    amount = _amount(amount)
    pair = _cached_pair()
    if _is_stale(pair):
        try:
            refresh_exchange_rates(_automatic=True)
        except IntegrationError:
            pass
        pair = _cached_pair()
    if not pair:
        raise IntegrationError("upstream_unavailable")
    stale = _is_stale(pair)
    equivalents = None
    if amount is not None:
        with localcontext() as context:
            context.prec = 50
            equivalents = {row.currency: format((amount * row.nominal / row.value_rub)
                            .quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), ".2f") for row in pair}
    return {
        "rates": [{"currency": row.currency, "nominal": row.nominal,
                   "value_rub": format(row.value_rub, ".8f"), "rate_date": row.rate_date.isoformat(),
                   "fetched_at": row.fetched_at.isoformat().replace("+00:00", "Z"), "stale": stale} for row in sorted(pair, key=lambda row: (row.currency != "USD"))],
        "rate_date": pair[0].rate_date.isoformat(), "stale": stale,
        "amount_rub": None if amount is None else format(amount, ".2f"), "equivalents": equivalents,
    }
