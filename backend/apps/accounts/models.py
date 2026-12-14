"""The Account table from the approved BERI physical data model."""

import uuid

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.utils.translation import gettext_lazy as _

from .managers import AccountManager
from .validators import (PHONE_PATTERN, validate_phone, validate_status)


class Account(AbstractBaseUser, PermissionsMixin):
    class AccountType(models.TextChoices):
        CUSTOMER = "customer", _("Customer")
        EMPLOYEE = "employee", _("Employee")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    phone = models.CharField(max_length=20, unique=True, validators=[validate_phone])
    account_type = models.CharField(max_length=20, choices=AccountType.choices)
    status = models.CharField(max_length=20, validators=[validate_status])
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    phone_verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # password, last_login, and is_superuser are standard inherited fields.
    objects = AccountManager()

    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = ["account_type", "status"]

    class Meta:
        db_table = "account"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(account_type__in=["customer", "employee"]),
                name="account_type_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(phone__regex=rf"^{PHONE_PATTERN}$"),
                name="account_phone_canonical",
            ),
        ]


class Employee(models.Model):
    id = models.BigAutoField(primary_key=True)
    account = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="employee")
    pickup_point = models.ForeignKey(
        "pickup_points.PickupPoint", on_delete=models.PROTECT, related_name="employees")

    class Meta:
        db_table = "employee"
