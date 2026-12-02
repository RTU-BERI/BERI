"""Two narrow trusted writers; no arbitrary model/field/bulk write interface.

ON CONFLICT and database UNIQUE serialize concurrent upserts. External calls
finish BEFORE these short atomic blocks. Public AcademicRecord guards remain.
"""

from django.core.exceptions import ValidationError
from django.db import connection, transaction

from .errors import IntegrationError
from .models import ExchangeRate, Organization
from .privacy import private_queries


def _validated(model, values):
    obj = model(**values)
    invalid = False
    try:
        obj.full_clean(validate_unique=False, validate_constraints=False)
    except (ValidationError, ValueError, TypeError, OverflowError):
        invalid = True
    if invalid:
        raise IntegrationError("upstream_unavailable")
    return obj


def _save_organizations(values):
    # Validate the entire provider batch before writing any row.
    objects = [_validated(Organization, row) for row in values]
    ids = []
    with private_queries("default"), transaction.atomic():
        for obj in sorted(objects, key=lambda row: (row.inn, row.kpp)):
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO organization (id,inn,kpp,ogrn,name,legal_address,source,fetched_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s,'dadata',%s) "
                    "ON CONFLICT (inn,kpp) DO UPDATE SET ogrn=EXCLUDED.ogrn,name=EXCLUDED.name,"
                    "legal_address=EXCLUDED.legal_address,fetched_at=EXCLUDED.fetched_at "
                    "WHERE organization.fetched_at <= EXCLUDED.fetched_at RETURNING id",
                    [obj.pk, obj.inn, obj.kpp, obj.ogrn, obj.name, obj.legal_address, obj.fetched_at],
                )
                result = cursor.fetchone()
            if result is None:
                ids.append(Organization.objects.get(inn=obj.inn, kpp=obj.kpp).pk)
            else:
                ids.append(result[0])
        return list(Organization.objects.filter(pk__in=ids).order_by("kpp", "id"))


def _save_rates(values, fetched_at):
    if len(values) != 2 or {row.get("currency") for row in values} != {"USD", "EUR"}:
        raise IntegrationError("upstream_unavailable")
    if values[0].get("rate_date") != values[1].get("rate_date"):
        raise IntegrationError("upstream_unavailable")
    objects = [_validated(ExchangeRate, {**row, "fetched_at": fetched_at}) for row in values]
    with transaction.atomic():
        for obj in sorted(objects, key=lambda row: row.currency):
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO exchange_rate (id,currency,rate_date,nominal,value_rub,fetched_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (currency,rate_date) DO UPDATE SET "
                    "nominal=EXCLUDED.nominal,value_rub=EXCLUDED.value_rub,fetched_at=EXCLUDED.fetched_at "
                    "WHERE exchange_rate.fetched_at <= EXCLUDED.fetched_at",
                    [obj.pk, obj.currency, obj.rate_date, obj.nominal, obj.value_rub, obj.fetched_at],
                )
        return list(ExchangeRate.objects.filter(rate_date=objects[0].rate_date).order_by("currency"))
