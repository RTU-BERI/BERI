"""Доступ к учётным записям, сотрудникам и группам только для суперпользователя."""
from contextlib import contextmanager
from functools import wraps

from django.contrib.admin.utils import unquote
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from .models import Account, Employee


def _has_locked_authorization(request):
    return (request.user is not None and getattr(request, "_locked_actor", None) is request.user
            and transaction.get_connection().in_atomic_block)


def is_trusted_admin(request):
    if _has_locked_authorization(request):
        return True
    user = request.user
    return bool(
        getattr(user, "is_authenticated", False)
        and Account.objects.filter(
            pk=user.pk, is_active=True, is_staff=True, is_superuser=True
        ).exists()
    )


def _account_id(value):
    try:
        return Account._meta.pk.to_python(unquote(str(value)))
    except (ValidationError, ValueError, TypeError):
        return None


@contextmanager
def trusted_admin_transaction(request, *, account_ids=()):
    if _has_locked_authorization(request):
        # A trusted actor may edit their own flags. The authorization preceding
        # that write remains valid only through this already locked request;
        # its next request must pass the fresh database check again.
        yield
        return
    if not getattr(request.user, "is_authenticated", False):
        raise PermissionDenied
    actor_id = request.user.pk
    ids = {_account_id(value) for value in account_ids} - {None}
    ids.add(actor_id)
    # Единый порядок при взаимной правке двух администраторов.
    with transaction.atomic():
        rows = Account.objects.select_for_update().filter(pk__in=ids).order_by("pk")
        actor = {row.pk: row for row in rows}.get(actor_id)
        if not (actor and actor.is_active and actor.is_staff and actor.is_superuser):
            raise PermissionDenied
        request.user = request._locked_actor = actor
        try:
            yield
        finally:
            del request._locked_actor


class TrustedAdminMixin:
    def has_module_permission(self, request, obj=None):
        return is_trusted_admin(request)

    has_view_permission = has_add_permission = has_module_permission
    has_change_permission = has_delete_permission = has_module_permission

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return queryset if is_trusted_admin(request) else queryset.none()

    def _related_account_ids(self, request, kwargs):
        route_id = kwargs.get("object_id", kwargs.get("id"))
        selected = request.POST.getlist("_selected_action")
        if self.model is Account:
            if any(_account_id(value) is None for value in selected):
                raise PermissionDenied
            return [route_id, *selected]
        if self.model is not Employee:
            return []

        employee_ids = []
        for value in selected + ([route_id] if route_id else []):
            try:
                pk = int(unquote(str(value)))
                if not -(1 << 63) <= pk < (1 << 63):
                    raise ValueError
                employee_ids.append(pk)
            except (TypeError, ValueError, OverflowError):
                if value in selected:
                    raise PermissionDenied from None
        accounts = Employee.objects.filter(pk__in=employee_ids).values_list("account_id", flat=True)
        return [request.POST.get("account"), *accounts]

    def get_urls(self):
        urls = super().get_urls()
        for url in urls:
            original = url.callback

            @wraps(original)
            def guarded(request, *args, _original=original, **kwargs):
                if not getattr(request.user, "is_authenticated", False):
                    # Preserve Django's ordinary anonymous login redirect.
                    return _original(request, *args, **kwargs)
                with trusted_admin_transaction(
                    request,
                    account_ids=self._related_account_ids(request, kwargs),
                ):
                    return _original(request, *args, **kwargs)

            url.callback = guarded
        return urls

    def get_object(self, request, object_id, from_field=None):
        obj = super().get_object(request, object_id, from_field)
        if obj and request.method == "POST" and transaction.get_connection().in_atomic_block:
            return self.model.objects.select_for_update().get(pk=obj.pk)
        return obj

    def save_model(self, request, obj, form, change):
        with trusted_admin_transaction(request):
            return super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        with trusted_admin_transaction(request):
            return super().save_related(request, form, formsets, change)

    def delete_model(self, request, obj):
        with trusted_admin_transaction(request):
            return super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        with trusted_admin_transaction(request):
            return super().delete_queryset(request, queryset)
