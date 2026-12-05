"""Read-only business inspection; mutations remain in approved services."""
from django.contrib import admin

from apps.demo_admin import HistoryReadOnlyAdmin
from .models import RentalDocument


@admin.register(RentalDocument)
class RentalDocumentAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'contract_id', 'extension_id', 'payment_id', 'type', 'number', 'created_at')
    list_display = ('number', 'contract_id', 'type', 'created_at')
    search_fields = ('number',)
    ordering = ("-pk",)
