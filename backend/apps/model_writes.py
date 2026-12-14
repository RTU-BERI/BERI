"""Shared save and validation helpers for catalogue and inventory history."""

from django.db import router


def _validation_database(instance):
    return instance._state.db or router.db_for_write(
        type(instance), instance=instance
    )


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
        options.update(
            zip(
                ("force_insert", "force_update", "using", "update_fields"),
                values,
            )
        )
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
