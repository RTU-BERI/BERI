"""Read-only business inspection; mutations remain in approved services."""
from django.contrib import admin

from apps.demo_admin import HistoryReadOnlyAdmin
from .models import TelegramBinding, TelegramLinkToken, RentalNotification, TelegramAction


@admin.register(TelegramBinding)
class TelegramBindingAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'account_id', 'created_at', 'revoked_at')
    list_display = ('id', 'account_id', 'created_at', 'revoked_at')
    ordering = ("-pk",)


@admin.register(TelegramLinkToken)
class TelegramLinkTokenAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'account_id', 'created_at', 'expires_at', 'used_at', 'revoked_at')
    list_display = ('id', 'account_id', 'created_at', 'expires_at', 'used_at', 'revoked_at')
    ordering = ("-pk",)


@admin.register(RentalNotification)
class RentalNotificationAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'contract_id', 'binding_id', 'deadline_at', 'type', 'status', 'created_at', 'attempted_at', 'sent_at', 'attempts')
    list_display = ('id', 'contract_id', 'deadline_at', 'status', 'attempts', 'sent_at')
    ordering = ("-pk",)


@admin.register(TelegramAction)
class TelegramActionAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'binding_id', 'contract_id', 'expected_current_end_at', 'amount', 'expires_at', 'created_at', 'status', 'used_at')
    list_display = ('id', 'contract_id', 'amount', 'status', 'expires_at', 'used_at')
    ordering = ("-pk",)
