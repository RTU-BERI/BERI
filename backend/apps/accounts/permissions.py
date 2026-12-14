from django.core.exceptions import FieldDoesNotExist
from rest_framework.permissions import BasePermission, SAFE_METHODS

from .access import (
    get_active_account,
    get_employee,
    has_permissions,
    require_physical_access,
)
from .models import Account


def _lookup(view, attribute, model):
    """Validate a server-configured field path; malformed scopes fail closed."""
    path = getattr(view, attribute, None)
    if not isinstance(path, str) or not path or path != path.strip():
        return None
    parts = path.split("__")
    for index, part in enumerate(parts):
        if not part.isidentifier() or part.startswith("_"):
            return None
        try:
            field = model._meta.pk if part == "pk" else model._meta.get_field(part)
        except (FieldDoesNotExist, AttributeError):
            return None
        if index != len(parts) - 1:
            if not field.is_relation or field.related_model is None:
                return None
            model = field.related_model
        elif field.many_to_many or field.one_to_many:
            return None
    return path


class IsClient(BasePermission):
    def has_permission(self, request, view):
        account = get_active_account(request.user)
        return account is not None and account.account_type == Account.AccountType.CUSTOMER

    def has_object_permission(self, request, view, obj):
        return self.has_permission(request, view)


class HasDjangoPermissions(BasePermission):
    def has_permission(self, request, view):
        return has_permissions(request.user, getattr(view, "required_permissions", None))

    def has_object_permission(self, request, view, obj):
        return self.has_permission(request, view)


class ClientOwnedQuerysetMixin:
    def get_queryset(self):
        rows = super().get_queryset()
        field = _lookup(self, "owner_lookup", rows.model)
        account = get_active_account(self.request.user)
        if not field or not account or account.account_type != Account.AccountType.CUSTOMER:
            return rows.none()
        return rows.filter(**{field: account.pk})


class EmployeePickupPointQuerysetMixin:
    def get_queryset(self):
        rows = super().get_queryset()
        field = _lookup(self, "pickup_point_lookup", rows.model)
        employee = get_employee(self.request.user)
        if not field or not employee or not has_permissions(self.request.user, getattr(self, "required_permissions", None)):
            return rows.none()
        return rows.filter(**{field: employee.pickup_point_id})


class IsClientOwner(IsClient):
    def has_permission(self, request, view):
        return (isinstance(view, ClientOwnedQuerysetMixin)
                and bool(_lookup(view, "owner_lookup", view.queryset.model))
                and super().has_permission(request, view))

    def has_object_permission(self, request, view, obj):
        account = get_active_account(request.user)
        field = _lookup(view, "owner_lookup", type(obj))
        return bool(isinstance(view, ClientOwnedQuerysetMixin) and field and account
                    and account.account_type == Account.AccountType.CUSTOMER
                    and type(obj).objects.filter(pk=obj.pk).filter(**{field: account.pk}).exists())


class CanPerformPhysicalOperation(HasDjangoPermissions):
    def has_permission(self, request, view):
        if not (isinstance(view, EmployeePickupPointQuerysetMixin)
                and _lookup(view, "pickup_point_lookup", view.queryset.model)
                and get_employee(request.user) and super().has_permission(request, view)):
            return False
        if request.method not in SAFE_METHODS:
            resolve = getattr(view, "get_physical_pickup_point_id", None)
            if not callable(resolve):
                return False
            require_physical_access(request.user, resolve(), view.required_permissions)
        return True

    def has_object_permission(self, request, view, obj):
        employee = get_employee(request.user)
        field = _lookup(view, "pickup_point_lookup", type(obj))
        return bool(isinstance(view, EmployeePickupPointQuerysetMixin) and field and employee
                    and super().has_permission(request, view)
                    and type(obj).objects.filter(pk=obj.pk).filter(**{field: employee.pickup_point_id}).exists())
