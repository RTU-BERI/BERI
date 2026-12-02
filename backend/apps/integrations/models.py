"""Approved P5 cache tables; immutable contract snapshots live in P1."""
from django.db import models
from apps.academic_support import AcademicRecord, FixedCharField


class Organization(AcademicRecord):
    inn = FixedCharField(max_length=10)
    kpp = models.CharField(max_length=9, default="", blank=True)
    ogrn = models.CharField(max_length=13)
    name = models.CharField(max_length=500)
    legal_address = models.CharField(max_length=1000)
    source = models.CharField(max_length=6, default="dadata")
    fetched_at = models.DateTimeField()

    class Meta(AcademicRecord.Meta):
        db_table = "organization"
        constraints = [
            models.UniqueConstraint(fields=["inn", "kpp"], name="ac_org_inn_kpp_unique"),
            models.CheckConstraint(condition=models.Q(inn__regex=r"^[0-9]{10}$"), name="ac_org_inn_valid"),
            models.CheckConstraint(condition=models.Q(ogrn__regex=r"^[0-9]{13}$"), name="ac_org_ogrn_valid"),
            models.CheckConstraint(condition=models.Q(source="dadata"), name="ac_org_source_valid"),
        ]
        indexes = [models.Index(fields=["fetched_at"], name="ac_org_fetched_idx")]


class ExchangeRate(AcademicRecord):
    class Currency(models.TextChoices):
        USD = "USD", "USD"
        EUR = "EUR", "EUR"

    currency = models.CharField(max_length=3, choices=Currency.choices)
    rate_date = models.DateField()
    nominal = models.PositiveIntegerField()
    value_rub = models.DecimalField(max_digits=20, decimal_places=8)
    fetched_at = models.DateTimeField()

    class Meta(AcademicRecord.Meta):
        db_table = "exchange_rate"
        constraints = [
            models.UniqueConstraint(fields=["currency", "rate_date"], name="ac_rate_currency_date_unique"),
            models.CheckConstraint(condition=models.Q(currency__in=["USD", "EUR"]), name="ac_rate_currency_valid"),
            models.CheckConstraint(condition=models.Q(nominal__gt=0), name="ac_rate_nominal_positive"),
            models.CheckConstraint(condition=models.Q(value_rub__gt=0, value_rub__lte="999999999999.99999999"), name="ac_rate_value_finite"),
        ]
        indexes = [models.Index(fields=["rate_date"], name="ac_rate_date_idx")]
