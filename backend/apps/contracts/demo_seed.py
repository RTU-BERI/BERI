"""Resumable academic demo. All lifecycle/financial writes use existing services."""
from collections import Counter
from contextlib import contextmanager
from datetime import time, timedelta
from decimal import Decimal
from io import StringIO
import json
import os
from pathlib import Path
import secrets
import tempfile

from django.apps import apps
from django.conf import settings
from django.contrib.auth.models import Permission
from django.core import signing
from django.core.management import call_command, CommandError
from django.db import connection, transaction
from django.test.utils import override_settings
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from apps.demo_private import ensure_private_directory, verify_private_file, secure_new_file, PrivatePathError
from apps.accounts.models import Account, Employee
from apps.catalog.models import (AttributeDefinition, CategoryAttribute, Product,
    ProductAttributeValue, ProductCategory, ProductComponent, ProductTariff)
from apps.contract_payments.models import ContractPayment, RentalExtension
from apps.contract_payments.services import pay_contract, extend_contract
from apps.documents.models import RentalDocument
from apps.integrations.errors import IntegrationError
from apps.integrations.models import Organization
from apps.integrations.services import ADDRESS_SALT, search_organizations
from apps.inventory.models import ProductItem
from apps.inventory.services import create_item
from apps.payments.models import PaymentMethod
from apps.pickup_points.models import PickupPoint, PickupPointWorkingHours
from apps.rentals.issuance import ISSUE_PERMISSIONS, start_rental
from apps.rentals.models import Inspection, Rental
from apps.rentals.returns import RETURN_PERMISSIONS, complete_return
from apps.rentals.services import INSPECT_PERMISSIONS, REPLACE_PERMISSIONS, record_pre_issue, replace_after_inspection
from .creation import create_contract, quote_contract
from .demo_data import CATEGORIES, PRODUCTS, POINTS, SCENARIOS, key
from .models import RentalContract
from .services import cancel_contract

MARKER = 'demo_ac_v1'
BASE = 8800000
LOCK = (42612026, 90)


def require_demo(*, confirmed=False, read_only=False):
    db = connection.settings_dict
    if (not settings.DEBUG or not getattr(settings, 'BERI_DEMO_DATA_ENABLED', False)
            or settings.PAYMENT_ADAPTER != 'test' or connection.vendor != 'postgresql'
            or db['NAME'] not in {'beri_academic', 'test_beri_academic'}
            or db['HOST'] not in {'127.0.0.1', 'localhost', '::1'}
            or str(db['PORT']) in {'', '5432', '55432'}
            or connection.in_atomic_block or not connection.get_autocommit()
            or (not read_only and not confirmed)):
        raise CommandError('Нужны явный demo-режим, DEBUG, test adapter, изолированная PostgreSQL и --confirm-demo; внешняя транзакция запрещена.')
    with connection.cursor() as cursor:
        cursor.execute('SELECT current_database(), current_user, current_setting(\'server_version_num\')::int')
        name, user, version = cursor.fetchone()
    if name != db['NAME'] or user != db['USER'] or not 170000 <= version < 180000:
        raise CommandError('Фактическая учебная БД, пользователь или PostgreSQL 17 не совпадают с настройками.')


@contextmanager
def seed_lock():
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_try_advisory_lock(%s,%s)', LOCK)
        acquired = cursor.fetchone()[0]
    if not acquired:
        raise CommandError('Другой seed_demo уже работает; повторный процесс ничего не изменил.')
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_unlock(%s,%s)', LOCK)


def private_directory():
    raw = getattr(settings, 'BERI_DEMO_PRIVATE_DIR', '')
    path = Path(raw) if raw else settings.AC_PRIVATE_DOCUMENT_ROOT.parent / 'demo-private'
    path = path.absolute()
    checkout = settings.BASE_DIR.parent.resolve()
    if path == checkout or checkout in path.parents or path.is_symlink():
        raise CommandError('Приватные demo-файлы должны находиться вне checkout, без symlink.')
    if path.resolve() != path:
        raise CommandError('Приватный путь не должен проходить через symlink/junction.')
    try:
        return ensure_private_directory(path)
    except PrivatePathError:
        raise CommandError('Приватная demo-директория небезопасна; проверьте owner/mode или Windows ACL.') from None


@sensitive_variables('data', 'raw')
def load_private(path):
    if path.is_symlink():
        raise CommandError('Symlink вместо приватного manifest запрещён.')
    if not path.exists():
        return {'version': 1, 'accounts': {}, 'generations': {}}
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
    try:
        verify_private_file(path, max_bytes=1000000)  # Reject FIFO/non-private paths before opening.
        fd = os.open(path, flags)
        with os.fdopen(fd, 'r', encoding='utf-8') as source:
            verify_private_file(path, descriptor=source.fileno(), max_bytes=1000000)
            data = json.load(source)
        if data.get('version') != 1 or not isinstance(data.get('accounts'), dict) or not isinstance(data.get('generations'), dict):
            raise ValueError
        return data
    except (OSError, ValueError, TypeError):
        raise CommandError('Приватный manifest недоступен или небезопасен; пароли не сбрасывались.') from None


@sensitive_variables('data')
def save_private(path, data):
    if path.is_symlink():
        raise CommandError('Symlink вместо приватного manifest запрещён.')
    fd, temporary = tempfile.mkstemp(prefix='.demo-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as target:
            secure_new_file(Path(temporary), descriptor=target.fileno())
            json.dump(data, target, ensure_ascii=False, indent=2)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, path)
    except PrivatePathError:
        raise CommandError('Новый приватный manifest не защищён; публикация отменена.') from None
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def refresh_eligible(contract, target, now, *, label=None):
    if target == 'awaiting_payment':
        return (contract.status == target and contract.reservation.status == 'active'
                and now < contract.reservation.expires_at)
    if label == 'telegram-reserve':
        from apps.telegram_integration.models import RentalNotification
        if RentalNotification.objects.filter(contract=contract,deadline_at=contract.current_end_at,
                type='reminder_10d',status='sent').exists():
            return False  # A new reserve, never a reset/re-send of an old notification.
    return (contract.status == target and now < contract.current_end_at
            and not contract.requires_attention and contract.pending_operation_ref is None)


class DemoSeed:
    def __init__(self, output, *, refresh=False):
        self.output = output
        self.refresh = refresh
        self.path = private_directory() / 'credentials.json'
        self.private = load_private(self.path)
        self.created = Counter()
        self.reused = Counter()
        self.warnings = []
        self.products = []
        self.points = []
        self.customers = []
        self.employees = []

    def ensure(self, model, pk, identity, **values):
        record = model.objects.filter(pk=pk).first()
        if record is not None:
            if any(getattr(record, name) != value for name, value in identity.items()):
                raise CommandError(f'Коллизия demo-ID в {model._meta.label}; существующая запись не изменялась.')
            self.reused[model._meta.label] += 1
            return record
        record = model(pk=pk, **identity, **values)
        record.full_clean()
        record.save(force_insert=True)
        self.created[model._meta.label] += 1
        return record

    @sensitive_variables('password', 'stored')
    def account(self, label, phone, role, *, administrator=False):
        ident = key('account/' + label)
        account = Account.objects.filter(pk=ident).first()
        if account is not None:
            if account.phone != phone or account.account_type != role or account.status != MARKER:
                raise CommandError('Коллизия demo-аккаунта; изменения и сброс пароля запрещены.')
            self.reused['accounts.Account'] += 1
            stored = self.private['accounts'].get(label)
            if stored is None:
                self.warnings.append(f'Для {label} утрачен локальный пароль; существующий пароль сохранён.')
            return account
        if Account.objects.filter(phone=phone).exists():
            raise CommandError('Demo-номер уже принадлежит другой записи; она не изменялась.')
        stored = self.private['accounts'].get(label)
        if stored is None:
            stored = dict(id=str(ident), phone=phone, password=secrets.token_urlsafe(24), role=role,
                          purpose='Django Admin' if administrator else label)
            self.private['accounts'][label] = stored
            save_private(self.path, self.private)  # Durable before Account creation: interrupted seed resumes.
        if stored.get('id') != str(ident) or stored.get('phone') != phone:
            raise CommandError('Приватный manifest не соответствует demo-аккаунту.')
        create = Account.objects.create_superuser if administrator else Account.objects.create_user
        account = create(id=ident, phone=phone, password=stored['password'], account_type=role,
                         status=MARKER, phone_verified_at=timezone.now())
        self.created['accounts.Account'] += 1
        return account

    def catalogue(self):
        # Short DB transaction only. No HTTP or payment adapter runs here.
        with transaction.atomic():
            categories = [self.ensure(ProductCategory, BASE + 1000 + i, {'name': name}) for i, name in enumerate(CATEGORIES)]
            for i, (district, address, latitude, longitude) in enumerate(POINTS):
                point = self.ensure(PickupPoint, BASE + 3000 + i,
                    {'name': f'БЕРИ · учебный ПВ {district}'}, address=address,
                    latitude=Decimal(latitude), longitude=Decimal(longitude), status='demo')
                self.points.append(point)
                for weekday in range(1, 8):
                    self.ensure(PickupPointWorkingHours, BASE + 4000 + i * 10 + weekday,
                        {'pickup_point_id': point.pk, 'weekday': weekday}, opens_at=time(9), closes_at=time(21))
            definition = self.ensure(AttributeDefinition, BASE + 5000,
                {'code': 'demo_ac_v1_specification'}, name='Технические особенности', data_type='text')
            attrs = [self.ensure(CategoryAttribute, BASE + 5100 + i,
                {'category_id': category.pk, 'attribute_definition_id': definition.pk}, unit=None, is_filterable=False)
                for i, category in enumerate(categories)]
            for i, (slug, name, rate, specification, kit) in enumerate(PRODUCTS):
                product = self.ensure(Product, BASE + 2000 + i,
                    {'category_id': categories[i // 5].pk, 'model': f'demo:v1:{slug}'},
                    name=name, description=f'{specification}. Учебный товар для демонстрации аренды; не предложение реального проката.',
                    brand='БЕРИ · учебная коллекция', image_url=f'/demo-products/{slug}.svg', status='demo')
                self.products.append(product)
                self.ensure(ProductAttributeValue, BASE + 6000 + i,
                    {'product_id': product.pk, 'category_attribute_id': attrs[i // 5].pk}, value_text=specification)
                self.ensure(ProductComponent, BASE + 7000 + i * 2,
                    {'product_id': product.pk, 'name': kit}, quantity=1)
                self.ensure(ProductComponent, BASE + 7001 + i * 2,
                    {'product_id': product.pk, 'name': 'Учебная инструкция и упаковка'}, quantity=1)
                # Past versions are factual demo catalogue periods, not backdated contracts/payments.
                self.ensure(ProductTariff, BASE + 8000 + i, {'product_id': product.pk},
                    hourly_rate=(Decimal(rate) * Decimal('0.90')).quantize(Decimal('0.01')), valid_from=timezone.now()-timedelta(days=60),
                    valid_to=timezone.now()-timedelta(days=31))
                self.ensure(ProductTariff, BASE + 8100 + i, {'product_id': product.pk},
                    hourly_rate=Decimal(rate), valid_from=timezone.now()-timedelta(days=30))
                for number in range(4 if i < 10 else 3):
                    code = f'AC-DEMO-V1-{slug}-{number+1:02}'
                    item = ProductItem.objects.filter(inventory_code=code).first()
                    if item is not None:
                        if item.product_id != product.pk:
                            raise CommandError('Коллизия demo inventory_code.')
                        self.reused['inventory.ProductItem'] += 1
                        continue
                    location = self.points[0] if number == 0 or (number == 1 and i < 10) else self.points[(i + number) % 4 + 1]
                    unavailable = i == 28 or (i in (27, 29) and number > 0)
                    create_item(product=product, inventory_code=code, status='unavailable' if unavailable else 'available',
                                pickup_point=location, status_reason='Учебная проверка состояния' if unavailable else None)
                    self.created['inventory.ProductItem'] += 1

    def accounts(self):
        for i in range(10):
            customer = self.account(f'customer-{i+1}', f'+12025551{i+1:03}', 'customer')
            self.customers.append(customer)
            if not PaymentMethod.objects.filter(customer_account=customer, is_default=True).exists():
                from io import StringIO
                call_command('create_test_payment_method', str(customer.pk), stdout=StringIO())
        perms = set(ISSUE_PERMISSIONS + RETURN_PERMISSIONS + INSPECT_PERMISSIONS + REPLACE_PERMISSIONS)
        perms |= {'accounts.view_employee', 'rentals.view_inspection', 'rentals.view_rental'}
        for i in range(10):
            actor = self.account(f'employee-{i+1}', f'+12025552{i+1:03}', 'employee')
            employee = self.ensure(Employee, BASE + 9000 + i,
                {'account_id': actor.pk, 'pickup_point_id': self.points[i // 2].pk})
            # Never replace permissions on a reused account; add only required demo permissions.
            for label in perms:
                app, codename = label.split('.')
                actor.user_permissions.add(Permission.objects.get(content_type__app_label=app, codename=codename))
            self.employees.append(employee)
        self.account('administrator', '+12025553001', 'employee', administrator=True)

    def organization(self):
        organization = Organization.objects.filter(inn='7707083893', source='dadata').order_by('kpp').first()
        if organization is not None:
            return organization
        try:
            rows = search_organizations(customer_id=self.customers[0].pk, inn='7707083893')
            return Organization.objects.get(pk=rows[0]['id']) if rows else None
        except IntegrationError:
            self.warnings.append('DaData ЮЛ недоступна: сценарий ЮЛ отложен; вымышленные реквизиты не сохранялись.')
            return None

    def contract(self, label, product, customer, days, organization=None, generation=0):
        creation_key = key(f'contract/{label}/{generation}')
        previous = RentalContract.objects.filter(customer=customer, creation_key=creation_key).first()
        if previous is not None:
            if (previous.reservation.initial_product_item.product_id != product.pk
                    or previous.reservation.pickup_point_id != self.points[0].pk
                    or previous.original_duration_days != days):
                raise CommandError('Сохранённый demo-договор не соответствует стабильному сценарию.')
            self.reused['contracts.RentalContract'] += 1
            return previous
        party_type = 'organization' if organization is not None else 'individual'
        if organization is None:
            # Trusted synthetic provenance, explicitly NOT a live DaData result.
            token = signing.dumps({'value': 'СИНТЕТИЧЕСКИЙ УЧЕБНЫЙ АДРЕС: Москва, демонстрационный клиент',
                                   'fias_id': None}, salt=ADDRESS_SALT)
            party = {'full_name': 'Учебный Клиент БЕРИ', 'address_token': token}
        else:
            party = {'organization_id': str(organization.pk), 'representative_name': 'Учебный Представитель БЕРИ', 'confirmed': True}
        quote = quote_contract(product_id=product.pk, pickup_point_id=self.points[0].pk, duration_days=days)
        contract, created = create_contract(customer_id=customer.pk, product_id=product.pk,
            pickup_point_id=self.points[0].pk, duration_days=days, party_type=party_type, party_input=party,
            creation_key=creation_key, expected_initial_amount=Decimal(quote['initial_amount']))
        self.created['contracts.RentalContract'] += int(created)
        return contract

    def payment(self, contract, label, scenario='succeeded', *, extension=0, generation=0):
        op_key = key(f'payment/{label}/{generation}/' + (f'extension/{extension}' if extension else 'initial'))
        previous = ContractPayment.objects.select_related('extension').filter(idempotency_key=op_key).first()
        if previous is not None:
            if (previous.contract_id != contract.pk or previous.purpose != ('extension' if extension else 'initial')
                    or previous.amount != contract.initial_amount or previous.currency != 'RUB'
                    or previous.payment_method.customer_account_id != contract.customer_id
                    or (extension and (previous.extension_id is None
                        or previous.extension.duration_days != contract.original_duration_days))):
                raise CommandError('Коллизия платёжного demo-ключа.')
            if previous.status != scenario:
                self.warnings.append(f'{label}: сохранён фактический результат {previous.status}; новая попытка не запускалась.')
            self.reused['contract_payments.ContractPayment'] += 1
            return previous
        with override_settings(PAYMENT_TEST_SCENARIO=scenario):
            if extension:
                contract.refresh_from_db()
                result = extend_contract(customer_id=contract.customer_id, contract_id=contract.pk,
                    expected_current_end_at=contract.current_end_at, idempotency_key=op_key)
            else:
                result = pay_contract(customer_id=contract.customer_id, contract_id=contract.pk, idempotency_key=op_key)
        self.created['contract_payments.ContractPayment'] += 1
        if result.status != scenario:
            raise CommandError('Неожиданный результат адаптера; повторное списание не выполнялось.')
        return result

    def issue(self, contract):
        contract.refresh_from_db()
        if contract.status != 'paid' or contract.requires_attention:
            return
        assignment = contract.reservation.assignments.get(released_at__isnull=True)
        args = dict(actor_account_id=self.employees[0].account_id, reservation_id=contract.reservation_id,
                    expected_assignment_id=assignment.pk)
        record_pre_issue(**args, condition_ok=True, completeness_ok=True)
        start_rental(**args)
        contract.refresh_from_db()

    def replace(self, contract, *, decline=False):
        contract.refresh_from_db()
        if contract.status != 'paid' or contract.requires_attention:
            return
        assignments = contract.reservation.assignments
        if assignments.count() > 1:
            return
        assignment = assignments.get(released_at__isnull=True)
        replace_after_inspection(actor_account_id=self.employees[0].account_id,
            reservation_id=contract.reservation_id, expected_assignment_id=assignment.pk,
            condition_ok=False, completeness_ok=True,
            problems=[{'problem_type': 'damage', 'description': 'Учебное повреждение корпуса; реальный товар не повреждён.'}],
            reason='Учебное повреждение', decline_replacement=decline)
        contract.refresh_from_db()

    def scenario(self, row, organization):
        label, target, index, owner, days, extensions, initial = row
        if label == 'completed-02' and organization is None:
            self.warnings.append('completed-02 (ЮЛ) пропущен до настоящих реквизитов DaData.')
            return
        generation = self.private['generations'].get(label, 0)
        customer, product = self.customers[owner], self.products[index]
        contract = self.contract(label, product, customer, days,
            organization=organization if label == 'completed-02' else None, generation=generation)
        if self.refresh and label in {'await-pay', 'await-cancel', 'paid-ready', 'telegram-live', 'telegram-reserve'}:
            now = timezone.now()
            if not refresh_eligible(contract, target, now, label=label):
                if contract.status == 'awaiting_payment' and now >= contract.reservation.expires_at:
                    from apps.reservations.services import expire_reservation
                    expire_reservation(contract.reservation_id)  # Normal owned demo expiry, never a date rewrite.
                generation += 1
                self.private['generations'][label] = generation
                save_private(self.path, self.private)
                contract = self.contract(label, product, customer, days, generation=generation)
        if contract.status in {'completed', 'cancelled'}:
            return
        if initial is not None:
            existing_initial = ContractPayment.objects.filter(contract=contract, purpose='initial').exists()
            if contract.status == 'awaiting_payment' and not existing_initial and timezone.now() >= contract.reservation.expires_at:
                self.warnings.append(f'{label}: бронь естественно истекла; история не переписывалась.')
                return
            self.payment(contract, label, initial, generation=generation)
        contract.refresh_from_db()
        if target == 'cancelled':
            cancel_contract(customer_id=customer.pk, contract_id=contract.pk)
            return
        if label == 'paid-attention':
            self.replace(contract, decline=True)
        if label == 'paid-replacement':
            self.replace(contract)
        if target not in {'active', 'completed'}:
            return
        self.issue(contract)
        if contract.status != 'active':
            self.warnings.append(f'{label}: выдача не выполнена; состояние сохранено.')
            return
        for number in range(1, extensions + 1):
            self.payment(contract, label, extension=number, generation=generation)
        if label in {'extension-failed', 'extension-pending'}:
            self.payment(contract, label, 'failed' if label == 'extension-failed' else 'pending', extension=1, generation=generation)
        if target == 'completed':
            complete_return(actor_account_id=self.employees[0].account_id, rental_id=contract.rental_id,
                            condition_ok=True, completeness_ok=True)

    def update_example_tariff(self):
        old = ProductTariff.objects.get(pk=BASE + 8100)
        new_id = BASE + 8200
        existing = ProductTariff.objects.filter(pk=new_id).first()
        if existing is not None:
            if (existing.product_id != old.product_id or existing.valid_from != old.valid_to
                    or existing.hourly_rate != (old.hourly_rate * Decimal('1.10')).quantize(Decimal('0.01'))):
                raise CommandError('Коллизия исторической demo-версии тарифа; записи не изменялись.')
            return
        with transaction.atomic():
            old.refresh_from_db()
            boundary = old.valid_to or timezone.now()
            if old.valid_to is None:
                old.valid_to = boundary
                old.save(update_fields=('valid_to',))
            self.ensure(ProductTariff, new_id, {'product_id': old.product_id},
                        hourly_rate=(old.hourly_rate * Decimal('1.10')).quantize(Decimal('0.01')),
                        valid_from=boundary)

    def run(self):
        before = self.database_totals()
        self.catalogue()
        self.accounts()
        organization = self.organization()
        for row in SCENARIOS:
            self.scenario(row, organization)
        self.update_example_tariff()
        generation_output = StringIO()
        call_command('generate_contract_documents', stdout=generation_output)
        self.private['scenarios'] = self.scenario_ids()
        save_private(self.path, self.private)
        result = self.summary()
        result['document_generation'] = generation_output.getvalue().strip()
        result['created_db_counts'] = {label: count-before[label] for label,count in result['database_totals'].items() if count>before[label]}
        return result

    @staticmethod
    def database_totals():
        return {model._meta.label: model.objects.count() for model in apps.get_models()
                if model._meta.app_label not in {'auth','admin','sessions','contenttypes'}}

    def scenario_ids(self):
        ids = {}
        for label, _, _, owner, *_ in SCENARIOS:
            generation = self.private['generations'].get(label, 0)
            contract = RentalContract.objects.filter(customer_id=key(f'account/customer-{owner+1}'),
                creation_key=key(f'contract/{label}/{generation}')).first()
            if contract is not None:
                ids[label] = str(contract.pk)
        return ids

    def summary(self):
        scenarios = self.scenario_ids()
        contracts = RentalContract.objects.filter(pk__in=scenarios.values())
        statuses = dict(Counter(contracts.values_list('status', flat=True)))
        now = timezone.now()
        readiness = {}
        for label, ident in scenarios.items():
            c = contracts.get(pk=ident)
            owner_ready = Account.objects.filter(pk=c.customer_id,is_active=True,account_type='customer').exists()
            method_ready = PaymentMethod.objects.filter(pk=c.payment_method_id,customer_account_id=c.customer_id,
                status='active',verification_status='confirmed').exists()
            ready = (c.status == 'active' and not c.requires_attention and c.pending_operation_ref is None
                     and now < c.current_end_at and owner_ready and method_ready)
            readiness[label] = {'id': ident, 'status': c.status,
                'expires_at': c.reservation.expires_at.isoformat(), 'current_end_at': c.current_end_at.isoformat(),
                'can_extend': ready, 'requires_attention': c.requires_attention}
        items = ProductItem.objects.filter(inventory_code__startswith='AC-DEMO-V1-')
        return {'database_totals': self.database_totals(), 'created': dict(self.created), 'reused': dict(self.reused),
            'skipped': len(self.warnings), 'warnings': self.warnings,
            'demo_counts': {'categories': ProductCategory.objects.filter(pk__gte=BASE+1000, pk__lt=BASE+1006).count(),
                'products': Product.objects.filter(model__startswith='demo:v1:').count(),
                'images': Product.objects.filter(model__startswith='demo:v1:').exclude(image_url__isnull=True).count(),
                'items': items.count(), 'points': PickupPoint.objects.filter(pk__gte=BASE+3000,pk__lt=BASE+3005).count(),
                'customers': Account.objects.filter(pk__in=[key(f'account/customer-{i+1}') for i in range(10)]).count(),
                'employees': Employee.objects.filter(pk__gte=BASE+9000,pk__lt=BASE+9010).count(),
                'administrators': Account.objects.filter(pk=key('account/administrator'),is_superuser=True).count(),
                'contracts': contracts.count(), 'rentals_completed': Rental.objects.filter(contract__in=contracts,status='completed').count(),
                'payments': ContractPayment.objects.filter(contract__in=contracts).count(),
                'extensions': RentalExtension.objects.filter(contract__in=contracts).count(),
                'documents': RentalDocument.objects.filter(contract__in=contracts).count()},
            'contract_statuses': statuses, 'item_statuses': dict(Counter(items.values_list('status',flat=True))),
            'scenarios': readiness, 'credentials_path': str(self.path)}
