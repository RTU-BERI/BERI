"""Synthetic S3-P6 data: run via manage.py shell on a NEW private PostgreSQL."""
from datetime import timedelta
from io import StringIO
import json
import os
from pathlib import Path
import secrets
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from apps.accounts.models import Account, Employee
from apps.catalog.models import Product, ProductCategory, ProductTariff
from apps.inventory.services import create_item
from apps.payments.models import Debt
from apps.payments.services import create_payment_attempt, settle_debt
from apps.pickup_points.models import PickupPoint
from apps.rentals.issuance import ISSUE_PERMISSIONS, start_rental
from apps.rentals.returns import RETURN_PERMISSIONS, complete_return
from apps.rentals.services import INSPECT_PERMISSIONS, record_pre_issue
from apps.reservations.services import create_reservation

database = settings.DATABASES['default']
if (os.environ.get('BERI_LIVE_ISOLATED') != '1' or not settings.DEBUG
        or database['ENGINE'] != 'django.db.backends.postgresql'
        or not database['NAME'].startswith('beri_s3p6_')
        or database['HOST'] not in ('localhost', '127.0.0.1')):
    raise RuntimeError('Use DEBUG, BERI_LIVE_ISOLATED=1 and a new private local beri_s3p6_* database.')
manifest_path = Path(os.environ['BERI_RENTALS_LIVE_FIXTURE']).resolve()
if manifest_path.is_relative_to(Path.cwd().parent) or manifest_path.exists():
    raise RuntimeError('Choose a new private manifest outside the repository.')
if Account.objects.exists() or Product.objects.exists() or PickupPoint.objects.exists():
    raise RuntimeError('Database must be empty. No existing records are removed.')

password = secrets.token_urlsafe(24)
accounts = {}
for index, role in enumerate(['customer', 'foreign', 'employee'], 1):
    accounts[role] = Account.objects.create_user(phone=f'+1555666{index:06d}', password=password,
        status='synthetic_s3p6', account_type='employee' if role == 'employee' else 'customer', phone_verified_at=timezone.now())
point = PickupPoint.objects.create(name='Учебный ПВ S3-P6', address='Синтетический адрес',
    latitude='55.750000', longitude='37.610000', status='demo')
Employee.objects.create(account=accounts['employee'], pickup_point=point)
for name in set(ISSUE_PERMISSIONS) | set(RETURN_PERMISSIONS) | set(INSPECT_PERMISSIONS) | {'rentals.view_rental', 'rentals.view_inspection'}:
    app, code = name.split('.')
    accounts['employee'].user_permissions.add(Permission.objects.get(content_type__app_label=app, codename=code))
for role in ['customer', 'foreign']:
    call_command('create_test_payment_method', str(accounts[role].pk), stdout=StringIO())
category = ProductCategory.objects.create(name='Учебные товары S3-P6')
product = Product.objects.create(name='Учебная дрель S3-P6', category=category, description='Изолированная проверка', status='demo')
ProductTariff.objects.create(product=product, hourly_rate='125.50', valid_from=timezone.now() - timedelta(days=1))
rentals = {}
for scenario in ['pay', 'pending', 'paid', 'concurrent', 'foreign', 'active']:
    owner = accounts['foreign'] if scenario == 'foreign' else accounts['customer']
    create_item(product=product, pickup_point=point, inventory_code=f'S3P6-{scenario}', status='available')
    booking = create_reservation(customer_account_id=owner.pk, product_id=product.pk, pickup_point_id=point.pk, request_id=uuid4())
    assignment = booking.assignments.get()
    record_pre_issue(actor_account_id=accounts['employee'].pk, reservation_id=booking.pk,
        expected_assignment_id=assignment.pk, condition_ok=True, completeness_ok=True)
    rental, _ = start_rental(actor_account_id=accounts['employee'].pk, reservation_id=booking.pk, expected_assignment_id=assignment.pk)
    rentals[scenario] = rental

# Real return/price services establish the authoritative final amount. No raw financial writes.
for scenario, rental in rentals.items():
    if scenario == 'active':
        continue
    complete_return(actor_account_id=accounts['employee'].pk, rental_id=rental.pk, condition_ok=True, completeness_ok=True)
    with override_settings(PAYMENT_TEST_SCENARIO='failed'):
        create_payment_attempt(rental_id=rental.pk, idempotency_key=f's3p6-initial-{scenario}')
    if scenario in ('pending', 'paid'):
        with override_settings(PAYMENT_TEST_SCENARIO='pending' if scenario == 'pending' else 'succeeded'):
            settle_debt(customer_account_id=accounts['customer'].pk, debt_id=Debt.objects.get(rental=rental).pk,
                idempotency_key=f's3p6-settle-{scenario}')

manifest = {'password': password, 'users': {role: account.phone for role, account in accounts.items()},
    'product_id': product.pk, 'rentals': {scenario: {'id': str(rental.pk),
        'debt_id': str(Debt.objects.get(rental=rental).pk) if scenario != 'active' else None} for scenario, rental in rentals.items()}}
with manifest_path.open('x', encoding='utf-8') as file:
    json.dump(manifest, file)
print('Created synthetic histories through issue/return/pricing/sandbox services; private manifest saved outside Git.')
