"""Local privacy boundaries for saved payment-method validation and services.

This protects newly created Django cursors inside the guard. It does not mask
raw SQL, pre-existing cursors, third-party execute wrappers or PostgreSQL logs.
"""

from contextlib import contextmanager
from threading import Lock, RLock
from weakref import WeakKeyDictionary

from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.db import DatabaseError, connections, models, router
from django.views.decorators.debug import sensitive_variables


_MISSING = object()
_connection_locks = WeakKeyDictionary()
_registry_lock = Lock()


def _lock_for(connection):
    with _registry_lock:
        lock = _connection_locks.get(connection)
        if lock is None:
            lock = RLock()
            _connection_locks[connection] = lock
        return lock


@contextmanager
def private_queries(using):
    """Suppress Django SQL debugging only for this connection and scope.

    DEBUG and force_debug_cursor remain unchanged. An instance-level factory
    override bypasses CursorDebugWrapper, including its queries_log recording.
    The reentrant connection lock preserves nested restoration and also avoids
    non-LIFO restoration if a wrapper explicitly permits thread sharing.
    """
    connection = connections[using]
    connection.validate_thread_sharing()
    with _lock_for(connection):
        previous = connection.__dict__.get("make_debug_cursor", _MISSING)
        connection.make_debug_cursor = connection.make_cursor
        try:
            yield
        finally:
            if previous is _MISSING:
                connection.__dict__.pop("make_debug_cursor", None)
            else:
                connection.make_debug_cursor = previous


def _safe_error_fields(instance, error):
    allowed = {field.name for field in instance._meta.get_fields()}
    allowed.update(field.attname for field in instance._meta.concrete_fields)
    allowed.add(NON_FIELD_ERRORS)
    if not hasattr(error, "error_dict"):
        return (NON_FIELD_ERRORS,)
    return tuple(dict.fromkeys(
        name if isinstance(name, str) and name in allowed else NON_FIELD_ERRORS
        for name in error.error_dict
    )) or (NON_FIELD_ERRORS,)


@sensitive_variables("instance", "value", "error")
def safe_full_clean(instance, *args, **kwargs):
    """Не возвращаем токен, детали SQL и исходное исключение даже через __context__."""
    using = instance._state.db or router.db_for_write(type(instance), instance=instance)
    method = instance._meta.model_name == "paymentmethod"
    with private_queries(using):
        value = getattr(instance, "external_id", None)
        if (method or value is not None) and (
            not isinstance(value, str) or not value.strip() or len(value) > 255
        ):
            fields = ("external_id",)
        else:
            try:
                return models.Model.full_clean(instance, *args, **kwargs)
            except ValidationError as error:
                fields = _safe_error_fields(instance, error)
            except (DatabaseError, TypeError, ValueError, OverflowError):
                fields = (NON_FIELD_ERRORS,)

    message = "Invalid payment method data." if method else "Invalid financial data."
    code = "invalid_payment_method" if method else "invalid_financial_data"
    raise ValidationError({name: ValidationError(message, code=code) for name in fields}) from None
