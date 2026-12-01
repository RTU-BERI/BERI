"""Run with manage.py shell on a NEW private local PostgreSQL database only."""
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
from django.db import transaction
from django.utils import timezone
from apps.accounts.models import Account, Employee
from apps.catalog.models import Product, ProductCategory, ProductComponent, ProductTariff
from apps.inventory.services import create_item
from apps.pickup_points.models import PickupPoint
from apps.reservations.services import create_reservation
from apps.rentals.issuance import ISSUE_PERMISSIONS, start_rental
from apps.rentals.services import REPLACE_PERMISSIONS, record_pre_issue
from apps.rentals.returns import RETURN_PERMISSIONS

database = settings.DATABASES['default']
if (os.environ.get('BERI_LIVE_ISOLATED') != '1' or not settings.DEBUG
        or database['ENGINE'] != 'django.db.backends.postgresql'
        or not database['NAME'].startswith('beri_s3p5')
        or database['HOST'] not in ('localhost', '127.0.0.1')):
    raise RuntimeError('Use DEBUG, BERI_LIVE_ISOLATED=1 and your new local beri_s3p5* database.')
if Path.cwd().name != 'backend':
    raise RuntimeError('Run from the backend directory.')
fixture_path = Path(os.environ['BERI_RETURN_LIVE_FIXTURE']).resolve()
if fixture_path.is_relative_to(Path.cwd().parent) or fixture_path.exists():
    raise RuntimeError('Choose a NEW private fixture path outside the repository.')
if Account.objects.exists() or Product.objects.exists() or PickupPoint.objects.exists():
    raise RuntimeError('The disposable database must be empty. Existing records are never cleared.')

password = secrets.token_urlsafe(24)
with transaction.atomic():
    accounts = {}
    for number, role in enumerate(['customer', 'employee', 'colleague', 'restricted'], 1):
        accounts[role] = Account.objects.create_user(
            phone=f'+1555444{number:06d}', password=password, status='synthetic_demo',
            account_type='customer' if role == 'customer' else 'employee',
            phone_verified_at=timezone.now(),
        )
    points = [PickupPoint.objects.create(name=f'Учебный ПВ возврата {index}', address='Учебный адрес',
        latitude='55.750000', longitude='37.610000', status='demo') for index in [1, 2]]
    permissions = set(ISSUE_PERMISSIONS) | set(REPLACE_PERMISSIONS) | set(RETURN_PERMISSIONS) | {
        'accounts.view_employee', 'rentals.view_rental', 'rentals.view_inspection', 'rentals.add_inspectionproblem',
    }
    for role in ['employee', 'colleague', 'restricted']:
        Employee.objects.create(account=accounts[role], pickup_point=points[0])
        if role != 'restricted':
            for name in permissions:
                app, code = name.split('.')
                accounts[role].user_permissions.add(Permission.objects.get(content_type__app_label=app, codename=code))
    foreign_actor = Account.objects.create_user(phone='+1555444999999', password=password,
        status='synthetic_demo', account_type='employee')
    Employee.objects.create(account=foreign_actor, pickup_point=points[1])
    foreign_actor.user_permissions.set(accounts['employee'].user_permissions.all())
    call_command('create_test_payment_method', str(accounts['customer'].pk), stdout=StringIO())
    category = ProductCategory.objects.create(name='Учебный возврат S3-P5')
    rentals = {}
    for scenario in ['healthy', 'damage', 'missing', 'foreign', 'conflict', 'lost_response', 's2_issue']:
        point = points[1] if scenario == 'foreign' else points[0]
        actor = foreign_actor if scenario == 'foreign' else accounts['employee']
        product = Product.objects.create(name=f'Учебная дрель {scenario}', category=category,
            description='Синтетические данные возврата', status='demo')
        ProductComponent.objects.create(product=product, name='Кейс', quantity=1)
        ProductComponent.objects.create(product=product, name='Кабель', quantity=2)
        ProductTariff.objects.create(product=product, hourly_rate='125.50', valid_from=timezone.now() - timedelta(days=1))
        create_item(product=product, pickup_point=point, inventory_code=f'S3P5-{scenario}', status='available')
        booking = create_reservation(customer_account_id=accounts['customer'].pk,
            product_id=product.pk, pickup_point_id=point.pk, request_id=uuid4())
        assignment = booking.assignments.get()
        if scenario == 's2_issue':
            rentals[scenario] = {'booking_id': str(booking.pk)}
            continue
        record_pre_issue(actor_account_id=actor.pk, reservation_id=booking.pk,
            expected_assignment_id=assignment.pk, condition_ok=True, completeness_ok=True)
        rental, _ = start_rental(actor_account_id=actor.pk, reservation_id=booking.pk, expected_assignment_id=assignment.pk)
        rentals[scenario] = {'id': str(rental.pk)}

manifest = {'users': {role: account.phone for role, account in accounts.items()}, 'password': password, 'rentals': rentals}
with fixture_path.open('x', encoding='utf-8') as target:
    json.dump(manifest, target)
print('Created disposable return fixtures; credentials saved outside the repository.')
