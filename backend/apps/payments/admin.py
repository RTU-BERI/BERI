"""Read-only business inspection; mutations remain in approved services."""
from django.contrib import admin

from apps.demo_admin import HistoryReadOnlyAdmin
from .models import PaymentMethod, Payment, Debt


@admin.register(PaymentMethod)
class PaymentMethodAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'customer_account_id', 'brand', 'last4', 'expires_month', 'expires_year', 'is_default', 'status', 'verification_status', 'created_at', 'deactivated_at')
    list_display = ('id', 'customer_account_id', 'status', 'verification_status', 'is_default')
    ordering = ("-pk",)


@admin.register(Payment)
class PaymentAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'rental_id', 'payment_method_id', 'amount', 'status', 'failure_code', 'created_at', 'resolved_at')
    list_display = ('id', 'rental_id', 'amount', 'status', 'created_at', 'resolved_at')
    ordering = ("-pk",)


@admin.register(Debt)
class DebtAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'rental_id', 'amount', 'status', 'created_at', 'settled_at')
    list_display = ('id', 'rental_id', 'amount', 'status', 'created_at', 'settled_at')
    ordering = ("-pk",)
