from django.contrib import admin

from apps.accounts.admin import SuperuserOnly
from .models import PickupPoint, PickupPointWorkingHours


class WorkingHoursInline(SuperuserOnly, admin.TabularInline):
    model = PickupPointWorkingHours
    extra = 1


@admin.register(PickupPoint)
class PickupPointAdmin(SuperuserOnly, admin.ModelAdmin):
    list_display = ("name", "address", "status")
    inlines = (WorkingHoursInline,)
