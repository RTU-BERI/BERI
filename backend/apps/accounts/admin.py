from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin, UserAdmin
from django.contrib.auth.forms import BaseUserCreationForm, UserChangeForm
from django.contrib.auth.models import Group

from .models import Account, Employee
from .validators import normalize_phone


class SuperuserOnly:
    def has_module_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_superuser

    has_view_permission = has_add_permission = has_change_permission = has_module_permission

    def has_delete_permission(self, request, obj=None):
        return False


class CreateAccount(BaseUserCreationForm):
    class Meta:
        model = Account
        fields = ("phone", "account_type", "status", "is_active")

    def clean_phone(self):
        return normalize_phone(self.cleaned_data["phone"])


class EditAccount(UserChangeForm):
    class Meta:
        model = Account
        fields = "__all__"


@admin.register(Account)
class AccountAdmin(SuperuserOnly, UserAdmin):
    form = EditAccount
    add_form = CreateAccount
    list_display = ("phone", "account_type", "status", "is_active")
    list_filter = ("account_type", "is_active")
    search_fields = ("phone",)
    ordering = ("phone",)
    fieldsets = (
        (None, {"fields": ("phone", "account_type", "password", "status", "is_active")}),
        ("Права", {"fields": ("groups", "user_permissions")}),
    )
    add_fieldsets = ((None, {"fields": ("phone", "password1", "password2", "account_type", "status", "is_active")}),)

    def get_readonly_fields(self, request, obj=None):
        return ("phone", "account_type") if obj else ()


@admin.register(Employee)
class EmployeeAdmin(SuperuserOnly, admin.ModelAdmin):
    list_display = ("account", "pickup_point")

    def has_change_permission(self, request, obj=None):
        return False

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "account":
            kwargs["queryset"] = Account.objects.filter(account_type="employee", employee=None)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


admin.site.unregister(Group)


@admin.register(Group)
class Groups(SuperuserOnly, GroupAdmin):
    pass
