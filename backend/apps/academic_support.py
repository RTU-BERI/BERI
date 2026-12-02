"""Small shared storage primitives, independent of all academic business apps.

Owners implement trusted writers in P1–P5. Public ORM writes stay closed until
then. As with legacy history, private ORM internals/raw SQL are not a security
boundary and must never be exposed to clients.
"""
from datetime import datetime
from decimal import Decimal
import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.utils import NotSupportedError
from django.utils import timezone

MAX_AMOUNT = Decimal("9999999999.99")


class FixedCharField(models.CharField):
    """Literal PostgreSQL CHAR(n), not VARCHAR(n); keep path for migrations."""
    def db_type(self, connection):
        return f"char({self.max_length})"


class HistoryQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise NotSupportedError("Use the owning academic service.")

    def delete(self):
        raise NotSupportedError("Academic history cannot be deleted.")

    def bulk_create(self, *args, **kwargs):
        raise NotSupportedError("Use the owning academic service.")

    def bulk_update(self, *args, **kwargs):
        raise NotSupportedError("Use the owning academic service.")


class HistoryManager(models.Manager.from_queryset(HistoryQuerySet)):
    use_in_migrations = True


class AcademicRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    objects = HistoryManager()

    class Meta:
        abstract = True
        base_manager_name = "objects"

    def clean(self):
        super().clean()
        errors = {}
        for field in self._meta.concrete_fields:
            value = getattr(self, field.attname)
            if isinstance(field, models.DateTimeField) and value is not None:
                if not isinstance(value, datetime) or timezone.is_naive(value):
                    errors[field.name] = "Use a timezone-aware timestamp."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        raise NotSupportedError("Use the owning academic service.")

    def delete(self, *args, **kwargs):
        raise NotSupportedError("Academic history cannot be deleted.")
