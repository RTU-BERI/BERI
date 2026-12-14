"""Synthetic catalog and people for the compact PostgreSQL suite."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.db import close_old_connections, connection
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Account, Employee
from apps.catalog.models import Product, ProductCategory, ProductComponent, ProductTariff
from apps.inventory.services import create_item
from apps.payments.services import manage_payment_method
from apps.pickup_points.models import PickupPoint
from apps.rentals.issuance import ISSUE_PERMISSIONS, start_rental
from apps.rentals.returns import RETURN_PERMISSIONS, RETURN_PROBLEM_PERMISSION, complete_return
from apps.rentals.services import REPLACE_PERMISSIONS, record_pre_issue
from apps.reservations.services import ReservationConflict, create_reservation

SANDBOX = dict(DEBUG=True, PAYMENT_ADAPTER="test", PAYMENT_TEST_SCENARIO="succeeded",
               BERI_LOCAL_BIND_CONFIRMED=True)


def api(account=None):
    client = APIClient()
    client.force_authenticate(account)
    return client


def race(action, *arguments):
    """Give each participant its own Django connection and a common start."""
    barrier = Barrier(len(arguments))

    def worker(argument):
        close_old_connections()
        try:
            barrier.wait(timeout=8)
            return action(argument)
        except ReservationConflict:
            return None
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=len(arguments)) as executor:
        futures = [executor.submit(worker, argument) for argument in arguments]
        return [future.result(timeout=15) for future in futures]


class Shop:
    def setUp(self):
        super().setUp()
        self.customer = self.account(101)
        self.other = self.account(102)
        self.point = self.make_point("Centre")
        self.other_point = self.make_point("North")
        self.employee = self.make_employee(103, self.point)
        self.foreign_employee = self.make_employee(104, self.other_point)
        self.category = ProductCategory.objects.create(name="Tools")
        self.product = Product.objects.create(
            name="Cordless drill", description="Demo drill", category=self.category,
            status="test_enabled", image_url="/drill.svg",
        )
        self.component = ProductComponent.objects.create(
            product=self.product, name="Battery", quantity=1,
        )
        self.tariff = ProductTariff.objects.create(
            product=self.product, hourly_rate=Decimal("125.50"),
            valid_from=timezone.now() - timedelta(days=1),
        )
        self.item = self.stock("DEMO-1")
        self.method = self.enable_payment(self.customer)
        self.enable_payment(self.other)
        self.client = api(self.customer)

    def account(self, number, role="customer"):
        return Account.objects.create_user(
            phone=f"+12025550{number}", password=None, account_type=role, status="demo_test",
        )

    def make_point(self, name):
        return PickupPoint.objects.create(
            name=name, address=f"{name} demo address", latitude="55.750000",
            longitude="37.610000", status="test_enabled",
        )

    def make_employee(self, number, point):
        account = self.account(number, "employee")
        Employee.objects.create(account=account, pickup_point=point)
        permissions = set(ISSUE_PERMISSIONS + RETURN_PERMISSIONS + REPLACE_PERMISSIONS)
        permissions.update({RETURN_PROBLEM_PERMISSION, "accounts.view_employee",
                            "rentals.view_inspection", "rentals.view_rental"})
        for permission in sorted(permissions):
            app, code = permission.split(".")
            account.user_permissions.add(Permission.objects.get(
                content_type__app_label=app, codename=code,
            ))
        return account

    def stock(self, code, point=None):
        return create_item(product=self.product, pickup_point=point or self.point,
                           inventory_code=code, status="available")

    def enable_payment(self, account):
        method = manage_payment_method(customer_account_id=account.pk, action="create")
        return manage_payment_method(customer_account_id=account.pk,
                                     method_id=method.pk, action="default")

    def booking(self, account=None, request_id=None, point=None):
        return create_reservation(customer_account_id=(account or self.customer).pk,
                                  product_id=self.product.pk, pickup_point_id=(point or self.point).pk,
                                  request_id=request_id or uuid4())


HEALTHY = dict(condition_ok=True, completeness_ok=True)
DAMAGE = dict(condition_ok=False, completeness_ok=True,
              problems=[dict(problem_type="damage", description="Cracked casing")])


class PhysicalFlow(Shop):
    def setUp(self):
        super().setUp()
        self.reservation = self.booking()
        self.assignment = self.reservation.assignments.get()
        self.employee_api = api(self.employee)

    def employee_args(self):
        return {"actor_account_id": self.employee.pk, "reservation_id": self.reservation.pk,
                "expected_assignment_id": self.assignment.pk}

    def issue(self, **kwargs):
        return start_rental(**(self.employee_args() | kwargs))

    def healthy_inspection(self):
        return record_pre_issue(**self.employee_args(), **HEALTHY)[0]

    def return_item(self, rental, **observation):
        return complete_return(actor_account_id=self.employee.pk, rental_id=rental.pk,
                               **(HEALTHY | observation))
