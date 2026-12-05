"""Read-only business inspection; mutations remain in approved services."""
from django.contrib import admin

from apps.demo_admin import HistoryReadOnlyAdmin
from .models import Organization, ExchangeRate


@admin.register(Organization)
class OrganizationAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'inn', 'kpp', 'ogrn', 'name', 'legal_address', 'source', 'fetched_at')
    list_display = ('id', 'name', 'inn', 'kpp', 'fetched_at')
    search_fields = ('name', 'inn', 'kpp')
    ordering = ("-pk",)


@admin.register(ExchangeRate)
class ExchangeRateAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'currency', 'rate_date', 'nominal', 'value_rub', 'fetched_at')
    list_display = ('currency', 'rate_date', 'nominal', 'value_rub', 'fetched_at')
    ordering = ("-pk",)
