"""Read-only business inspection; mutations remain in approved services."""
from django.contrib import admin

from apps.demo_admin import HistoryReadOnlyAdmin
from .models import PickupPoint, PickupPointWorkingHours


@admin.register(PickupPoint)
class PickupPointAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'name', 'address', 'latitude', 'longitude', 'status', 'created_at', 'updated_at')
    list_display = ('id', 'name', 'status')
    search_fields = ('name', 'address')
    ordering = ("-pk",)


@admin.register(PickupPointWorkingHours)
class PickupPointWorkingHoursAdmin(HistoryReadOnlyAdmin):
    fields = ('id', 'pickup_point_id', 'weekday', 'opens_at', 'closes_at')
    list_display = ('id', 'pickup_point_id', 'weekday', 'opens_at', 'closes_at')
    ordering = ("-pk",)
