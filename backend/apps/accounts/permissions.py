from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission

from .models import Employee


def employee_for(user):
    if not user.is_authenticated or not user.is_active or user.account_type != "employee":
        return None
    return Employee.objects.filter(account=user).first()


def require_physical_access(user, pickup_point_id, permissions):
    employee = employee_for(user)
    if not employee or employee.pickup_point_id != pickup_point_id or not user.has_perms(permissions):
        raise PermissionDenied("Недостаточно прав для операции в этом ПВ.")
    return employee


class IsClientOwner(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return user.is_authenticated and user.is_active and user.account_type == "customer"


class ClientOwnedQuerysetMixin:
    def get_queryset(self):
        return super().get_queryset().filter(**{self.owner_lookup: self.request.user.pk})


class CanPerformPhysicalOperation(BasePermission):
    def has_permission(self, request, view):
        view.employee = employee_for(request.user)
        return bool(view.employee and request.user.has_perms(view.required_permissions))


class EmployeePickupPointQuerysetMixin:
    def get_queryset(self):
        return super().get_queryset().filter(**{self.pickup_point_lookup: self.employee.pickup_point_id})
