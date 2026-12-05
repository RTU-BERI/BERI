"""Read-only business inspection; mutations remain in approved services."""
from django.contrib import admin

from apps.demo_admin import HistoryReadOnlyAdmin
from .models import ContractPayment, RentalExtension


@admin.register(ContractPayment)
class ContractPaymentAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'contract_id', 'extension_id', 'purpose', 'payment_method_id', 'amount', 'currency', 'status', 'failure_code', 'created_at', 'resolved_at')
    list_display = ('id', 'contract_id', 'purpose', 'amount', 'status', 'created_at')
    ordering = ("-pk",)


@admin.register(RentalExtension)
class RentalExtensionAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'contract_id', 'old_end_at', 'proposed_end_at', 'duration_days', 'amount', 'status', 'created_at', 'resolved_at', 'applied_at')
    list_display = ('id', 'contract_id', 'duration_days', 'amount', 'status', 'proposed_end_at')
    ordering = ("-pk",)
