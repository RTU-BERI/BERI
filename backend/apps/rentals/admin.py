"""Read-only business inspection; mutations remain in approved services."""
from django.contrib import admin

from apps.demo_admin import HistoryReadOnlyAdmin
from .models import Rental, Inspection, InspectionProblem


@admin.register(Rental)
class RentalAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'reservation_id', 'product_item_id', 'tariff_id', 'payment_method_id', 'hourly_rate_applied', 'started_by_employee_id', 'ended_by_employee_id', 'status', 'started_at', 'ended_at', 'final_amount')
    list_display = ('id', 'product_item_id', 'status', 'started_at', 'ended_at', 'final_amount')
    ordering = ("-pk",)


@admin.register(Inspection)
class InspectionAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'product_item_id', 'employee_id', 'inspection_type', 'reservation_id', 'rental_id', 'condition_ok', 'completeness_ok', 'inspected_at', 'customer_confirmed_at')
    list_display = ('id', 'product_item_id', 'inspection_type', 'condition_ok', 'completeness_ok', 'inspected_at')
    ordering = ("-pk",)


@admin.register(InspectionProblem)
class InspectionProblemAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'inspection_id', 'problem_type', 'product_component_id', 'missing_quantity')
    list_display = ('id', 'inspection_id', 'problem_type', 'product_component_id', 'missing_quantity')
    ordering = ("-pk",)
