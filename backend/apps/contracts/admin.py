"""Read-only business inspection; mutations remain in approved services."""
from django.contrib import admin

from apps.demo_admin import HistoryReadOnlyAdmin
from .models import RentalContract, RentalContractTransition


@admin.register(RentalContract)
class RentalContractAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'number', 'customer_id', 'reservation_id', 'rental_id', 'tariff_id', 'payment_method_id', 'status', 'original_duration_days', 'planned_start_at', 'planned_end_at', 'current_end_at', 'hourly_rate_applied', 'initial_amount', 'total_paid_amount', 'currency', 'party_type', 'pending_kind', 'requires_attention', 'created_at', 'updated_at', 'paid_at', 'activated_at', 'completed_at', 'cancelled_at')
    list_display = ('number', 'status', 'original_duration_days', 'current_end_at', 'total_paid_amount', 'requires_attention')
    search_fields = ('number',)
    ordering = ("-pk",)


@admin.register(RentalContractTransition)
class RentalContractTransitionAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'contract_id', 'event', 'from_status', 'to_status', 'occurred_at', 'resolved_at')
    list_display = ('id', 'contract_id', 'event', 'from_status', 'to_status', 'occurred_at')
    ordering = ("-pk",)
