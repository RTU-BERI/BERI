"""Demo population tested only in Django's disposable PostgreSQL database."""
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command, CommandError
from django.db import close_old_connections, connection
from django.test import TransactionTestCase, override_settings

from apps.accounts.models import Account
from apps.catalog.models import Product, ProductCategory
from apps.contract_payments.models import ContractPayment
from apps.contract_payments.services import extend_contract
from apps.documents.models import RentalDocument
from apps.inventory.models import ProductItem
from .demo_data import key
from .demo_seed import DemoSeed, LOCK, MARKER, load_private, require_demo, save_private, seed_lock, refresh_eligible
from .models import RentalContract

ORG = [{'data': {'type': 'LEGAL', 'inn': '7707083893', 'kpp': '000001001',
    'ogrn': '1000000000000', 'name': {'full_with_opf': 'СИНТЕТИЧЕСКАЯ ОРГАНИЗАЦИЯ ТОЛЬКО ДЛЯ ТЕСТА'},
    'address': {'value': 'Синтетический тестовый адрес'}}}]


@override_settings(DEBUG=True, BERI_DEMO_DATA_ENABLED=True, PAYMENT_ADAPTER='test', PAYMENT_TEST_SCENARIO='succeeded',
    DADATA_API_KEY='synthetic-test-key', AC_LESSOR_NAME='Учебный арендодатель',
    AC_LESSOR_ADDRESS='Учебный адрес', AC_LESSOR_INN='0000000000',
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class DemoSeedTests(TransactionTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.settings_override = override_settings(BERI_DEMO_PRIVATE_DIR=str(self.root/'private'),
            AC_PRIVATE_DOCUMENT_ROOT=self.root/'pdf')
        self.settings_override.enable()
        self.fetch = patch('apps.integrations.clients.fetch_organizations', return_value=ORG)
        self.fetch.start()

    def tearDown(self):
        self.fetch.stop()
        self.settings_override.disable()
        self.temp.cleanup()

    def seed(self, **kwargs):
        output = StringIO()
        call_command('seed_demo', confirm_demo=True, json=True, stdout=output, **kwargs)
        return json.loads(output.getvalue())

    def test_full_seed_exact_distribution_and_repeat_preserves_data_passwords_and_pdf(self):
        sentinel = Account.objects.create_user(phone='+12025559901', password='original', account_type='customer', status='existing')
        sentinel_password = sentinel.password
        first = self.seed()
        self.assertEqual(first['contract_statuses'], {'awaiting_payment':3,'payment_pending':1,'paid':3,'active':7,'completed':10,'cancelled':2})
        counts = first['demo_counts']
        for name, number in [('products',30),('items',100),('points',5),('customers',10),('employees',10),('administrators',1),('contracts',26),('rentals_completed',10)]:
            self.assertEqual(counts[name], number)
        self.assertTrue(first['scenarios']['telegram-live']['can_extend'])
        self.assertTrue(first['scenarios']['telegram-reserve']['can_extend'])
        hashes = dict(RentalDocument.objects.values_list('id','sha256'))
        accounts = dict(Account.objects.values_list('pk','password'))
        payments = list(ContractPayment.objects.order_by('id').values())
        second = self.seed()
        self.assertEqual(second['created'], {})
        self.assertEqual(second['demo_counts'], counts)
        self.assertEqual(hashes, dict(RentalDocument.objects.values_list('id','sha256')))
        self.assertEqual(accounts, dict(Account.objects.values_list('pk','password')))
        self.assertEqual(payments, list(ContractPayment.objects.order_by('id').values()))
        sentinel.refresh_from_db();self.assertEqual(sentinel.password,sentinel_password)
        self.assertFalse(Account.objects.get(pk=key('account/employee-1')).is_staff)

    def test_interrupted_catalogue_resumes_without_duplicates(self):
        with patch.object(DemoSeed, 'accounts', side_effect=RuntimeError('synthetic interruption')):
            with self.assertRaises(RuntimeError): self.seed()
        self.assertEqual(Product.objects.count(),30)
        self.assertEqual(ProductItem.objects.count(),100)
        self.assertEqual(self.seed()['demo_counts']['contracts'],26)
        self.assertEqual(Product.objects.count(),30)

    def test_explicit_confirmation_and_environment_required(self):
        for changes in ({'DEBUG':False},{'BERI_DEMO_DATA_ENABLED':False},{'PAYMENT_ADAPTER':'disabled'}):
            with override_settings(**changes), self.assertRaises(CommandError): self.seed()
        with self.assertRaises(CommandError): call_command('seed_demo',stdout=StringIO())
        self.assertFalse(Product.objects.exists())
        with connection.cursor() as cursor:
            cursor.execute('SELECT current_database()');actual=cursor.fetchone()[0]
        self.assertEqual(actual,'test_beri_academic')

    def test_account_collision_does_not_reset_or_elevate_existing_account(self):
        account = Account.objects.create_user(id=key('account/customer-1'),phone='+12025559902',password='existing',account_type='customer',status='existing')
        previous=account.password
        with self.assertRaises(CommandError):self.seed()
        account.refresh_from_db();self.assertEqual(account.password,previous);self.assertFalse(account.is_staff)

    def test_reserved_catalogue_id_collision_never_overwrites(self):
        ProductCategory.objects.create(pk=8801000,name='Existing unrelated category')
        with self.assertRaises(CommandError):self.seed()
        self.assertEqual(ProductCategory.objects.get(pk=8801000).name,'Existing unrelated category')
        self.assertFalse(Product.objects.exists())

    def test_session_lock_rejects_parallel_seed_without_writes(self):
        def contender():
            close_old_connections()
            try:
                with self.assertRaises(CommandError):
                    call_command('seed_demo',confirm_demo=True,stdout=StringIO())
            finally:close_old_connections()
        with seed_lock():
            with ThreadPoolExecutor(max_workers=1) as pool:pool.submit(contender).result(timeout=5)
        self.assertFalse(Product.objects.exists())

    def test_check_has_no_db_writes_and_no_account_credentials_created(self):
        output=StringIO();call_command('seed_demo',check=True,stdout=output)
        self.assertEqual(json.loads(output.getvalue())['demo_counts']['contracts'],0)
        self.assertFalse(Account.objects.exists())
        self.assertFalse((self.root/'private/credentials.json').exists())

    def test_manifest_symlink_and_public_permissions_rejected(self):
        demo=DemoSeed(StringIO());target=self.root/'other.json';target.write_text('{}')
        demo.path.symlink_to(target)
        with self.assertRaises(CommandError):load_private(demo.path)
        with self.assertRaises(CommandError):save_private(demo.path,{})
        self.assertEqual(target.read_text(),'{}')
        demo.path.unlink()  # Only this test's temporary symlink.
        import os
        if hasattr(os,'mkfifo'):
            os.mkfifo(demo.path,0o600)
            with self.assertRaises(CommandError):load_private(demo.path)

    def test_missing_dadata_does_not_fabricate_organization(self):
        with patch.object(DemoSeed,'organization',return_value=None):result=self.seed()
        self.assertEqual(result['demo_counts']['contracts'],25)
        self.assertIn('completed-02',result['warnings'][0])

    def test_reseed_preserves_independently_extended_reserve(self):
        self.seed()
        contract=RentalContract.objects.get(creation_key=key('contract/telegram-reserve/0'))
        extend_contract(customer_id=contract.customer_id,contract_id=contract.pk,
            expected_current_end_at=contract.current_end_at,idempotency_key=key('independent-extension'))
        contract.refresh_from_db();end=contract.current_end_at;amount=contract.total_paid_amount
        self.seed();contract.refresh_from_db()
        self.assertEqual(contract.current_end_at,end);self.assertEqual(contract.total_paid_amount,amount)

    def test_refresh_requires_live_reservation_not_only_unexpired_contract(self):
        from types import SimpleNamespace
        from datetime import timedelta
        from django.utils import timezone
        now=timezone.now()
        contract=SimpleNamespace(status='awaiting_payment',current_end_at=now+timedelta(days=2),
            reservation=SimpleNamespace(status='active',expires_at=now-timedelta(seconds=1)))
        self.assertFalse(refresh_eligible(contract,'awaiting_payment',now))
        contract.reservation.expires_at=now+timedelta(minutes=5)
        self.assertTrue(refresh_eligible(contract,'awaiting_payment',now))

    def test_financial_interruption_resumes_without_repeating_adapter_charge(self):
        from collections import Counter
        from apps.payments.adapters import TestPaymentAdapter
        calls=Counter();original=TestPaymentAdapter.charge
        def charge(adapter,**kwargs):
            calls[kwargs['operation_id']]+=1
            return original(adapter,**kwargs)
        with patch.object(TestPaymentAdapter,'charge',new=charge):
            with patch.object(DemoSeed,'issue',side_effect=RuntimeError('synthetic after payment')):
                with self.assertRaises(RuntimeError):self.seed()
            contract=RentalContract.objects.get(creation_key=key('contract/active-basic/0'))
            self.assertEqual(contract.status,'paid')
            self.seed()
        self.assertTrue(calls);self.assertEqual(set(calls.values()),{1})
        self.assertEqual(ContractPayment.objects.filter(contract=contract,purpose='initial').count(),1)

    def test_private_credentials_are_mode600_and_not_returned_in_safe_summary(self):
        self.seed()
        demo=DemoSeed(StringIO());data=load_private(demo.path)
        self.assertEqual(demo.path.stat().st_mode & 0o777,0o600)
        result=json.dumps(demo.summary())
        for account in data['accounts'].values():self.assertNotIn(account['password'],result)

    def test_used_current_deadline_reserve_requires_fresh_generation_without_resetting_notice(self):
        from types import SimpleNamespace
        from datetime import timedelta
        from django.utils import timezone
        now=timezone.now();end=now+timedelta(days=2)
        contract=SimpleNamespace(status='active',current_end_at=end,requires_attention=False,pending_operation_ref=None)
        with patch('apps.telegram_integration.models.RentalNotification.objects.filter') as query:
            query.return_value.exists.return_value=True
            self.assertFalse(refresh_eligible(contract,'active',now,label='telegram-reserve'))
            query.assert_called_once_with(contract=contract,deadline_at=end,type='reminder_10d',status='sent')
        with patch('apps.telegram_integration.models.RentalNotification.objects.filter') as query:
            query.return_value.exists.return_value=False
            self.assertTrue(refresh_eligible(contract,'active',now,label='telegram-reserve'))
