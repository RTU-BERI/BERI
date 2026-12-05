"""Read-only business inspection; mutations remain in approved services."""
from django.contrib import admin

from apps.demo_admin import HistoryReadOnlyAdmin
from .models import Reservation, ReservationItemAssignment


@admin.register(Reservation)
class ReservationAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'customer_account_id', 'pickup_point_id', 'initial_product_item_id', 'assigned_product_item_id', 'status', 'completion_reason', 'created_at', 'expires_at', 'cancelled_at', 'completed_at')
    list_display = ('id', 'pickup_point_id', 'status', 'created_at', 'expires_at')
    ordering = ("-pk",)


@admin.register(ReservationItemAssignment)
class ReservationItemAssignmentAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'reservation_id', 'product_item_id', 'assigned_by_employee_id', 'sequence_no', 'reason', 'assigned_at', 'released_at')
    list_display = ('id', 'reservation_id', 'product_item_id', 'sequence_no', 'assigned_at', 'released_at')
    ordering = ("-pk",)
