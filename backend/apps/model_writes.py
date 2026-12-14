"""Shared save and validation helpers for catalogue and inventory history."""

from datetime import datetime

from django.utils import timezone
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeBoundary, RangeOperators
from django.core.exceptions import ValidationError
from django.db import models, router
from django.db.utils import NotSupportedError


def reject_write(*args, **kwargs):
    raise NotSupportedError("Use an individual validated save or the domain service.")


class ValidatedQuerySet(models.QuerySet):
    update = bulk_create = bulk_update = reject_write


class HistoryQuerySet(ValidatedQuerySet):
    delete = reject_write


class ServiceRecord(models.Model):
    """Историю пишут только сервисы внутри транзакции."""
    objects = HistoryQuerySet.as_manager()
    save = delete = reject_write

    class Meta:
        abstract = True


def _validation_database(instance):
    return instance._state.db or router.db_for_write(type(instance), instance=instance)


def _save_options(instance, args, kwargs):
    options = dict(kwargs)
    if args:
        values = instance._parse_save_params(
            *args,
            method_name="save",
            force_insert=options.get("force_insert", False),
            force_update=options.get("force_update", False),
            using=options.get("using"),
            update_fields=options.get("update_fields"),
        )
        options.update(zip(("force_insert", "force_update", "using", "update_fields"), values))
    using = options.get("using") or _validation_database(instance)
    options["using"] = using
    if options.get("update_fields") is not None:
        options["update_fields"] = frozenset(options["update_fields"])
    return using, options


def _stored_instance(instance, using, *, lock=False):
    if instance.pk is None:
        return None
    queryset = type(instance)._base_manager.using(using)
    if lock:
        queryset = queryset.select_for_update()
    return queryset.filter(pk=instance.pk).first()


def _full_clean_using(instance, using):
    previous_database = instance._state.db
    instance._state.db = using
    try:
        instance.full_clean()
    finally:
        instance._state.db = previous_database


def period_constraints(owner, prefix):
    """Один полуоткрытый интервал [valid_from, valid_to) на момент времени."""
    period = models.Func(models.F("valid_from"), models.F("valid_to"), RangeBoundary(),
                         function="TSTZRANGE", output_field=DateTimeRangeField())
    return [
        models.CheckConstraint(
            condition=models.Q(valid_to__isnull=True) | models.Q(valid_to__gt=models.F("valid_from")),
            name=prefix + "_valid_period",
        ),
        ExclusionConstraint(
            name=prefix + "_no_overlap",
            expressions=[(owner, RangeOperators.EQUAL), (period, RangeOperators.OVERLAPS)],
        ),
    ]


def validate_period(instance, immutable, extra_fields=()):
    """Проверяем даты до EXCLUDE. Менять можно только конец открытого периода."""
    errors = {}
    for name in ("valid_from", "valid_to", *extra_fields):
        try:
            field = instance._meta.get_field(name)
            setattr(instance, name, field.clean(getattr(instance, name), instance))
        except ValidationError as error:
            errors[name] = error
    if not {"valid_from", "valid_to"}.intersection(errors):
        if instance.valid_to is not None and instance.valid_to <= instance.valid_from:
            errors["valid_to"] = "The end must be later than the start."
    if errors:
        raise ValidationError(errors)
    stored = _stored_instance(instance, _validation_database(instance))
    if stored:
        for name in (*immutable, "valid_from"):
            key = instance._meta.get_field(name).attname
            if getattr(instance, key) != getattr(stored, key):
                errors[name] = "Saved history is immutable."
        if stored.valid_to is not None and instance.valid_to != stored.valid_to:
            errors["valid_to"] = "A closed period is immutable."
    if errors:
        raise ValidationError(errors)
    return stored


def validate_times(instance, *names):
    errors = {}
    for name in names:
        value = getattr(instance, name)
        if value is not None and (not isinstance(value, datetime) or timezone.is_naive(value)):
            errors[name] = "Use a timezone-aware timestamp."
    if errors:
        raise ValidationError(errors)
