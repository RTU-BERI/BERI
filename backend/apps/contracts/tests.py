"""Foundation/storage contracts, not a simulated working contract lifecycle."""
import importlib
import inspect
import threading
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.apps import apps
from django.conf import settings
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import IntegrityError, close_old_connections, connection, models, transaction
from django.db.migrations.loader import MigrationLoader
from django.db.models.deletion import ProtectedError
from django.db.transaction import TransactionManagementError
from django.db.utils import NotSupportedError
from django.test import TestCase, TransactionTestCase
from django.urls import Resolver404, resolve

from .models import RentalContract
from .services import academic_mutation_lock
from apps.academic_test_support import AcademicFixtures, ACADEMIC_TABLES, insert_fact


class ContractFoundationTests(AcademicFixtures, TestCase):
    def test_academic_models_with_transition_journal_and_legacy_twenty_one(self):
        academic=[m for m in apps.get_models() if m._meta.db_table in ACADEMIC_TABLES]
        self.assertEqual(len(academic),11)
        self.assertEqual(len([m for m in apps.get_models() if m._meta.app_config.name.startswith("apps.")]),32)
        for model in academic:
            self.assertIsInstance(model._meta.pk,models.UUIDField)
            self.assertEqual(model._meta.base_manager_name,"objects")
            from apps.demo_admin import HistoryReadOnlyAdmin
            self.assertIsInstance(admin.site._registry[model], HistoryReadOnlyAdmin)
            for field in model._meta.fields:
                if field.is_relation:self.assertIs(field.remote_field.on_delete,models.PROTECT)

    def test_only_five_new_initial_migrations_and_no_cycles(self):
        loader=MigrationLoader(connection);loader.graph.ensure_not_cyclic()
        academic_labels={"integrations","contracts","contract_payments","documents","telegram_integration"}
        self.assertEqual({key for key in loader.disk_migrations if key[0] in academic_labels}, {(label,"0001_initial") for label in academic_labels} | {("integrations","0002_remove_organization_ac_org_kpp_valid"), ("contracts", "0002_p1_contract_history"), ("contract_payments", "0002_exact_extension_duration")})
        self.assertNotIn(("contract_payments","0001_initial"),loader.graph.forwards_plan(("contracts","0001_initial")))
        self.assertIn(("integrations","0001_initial"),loader.graph.forwards_plan(("contracts","0001_initial")))

    def test_public_instance_queryset_bulk_reverse_writers_closed(self):
        for model in [m for m in apps.get_models() if m._meta.db_table in ACADEMIC_TABLES]:
            with self.subTest(model=model.__name__):
                for call in (lambda:model().save(),lambda:model().delete(),lambda:model.objects.create(),
                             lambda:model._base_manager.all().update(),lambda:model.objects.all().delete(),
                             lambda:model.objects.bulk_create([]),lambda:model.objects.bulk_update([],[])):
                    with self.assertRaises(NotSupportedError):call()
        with self.assertRaises(NotSupportedError):self.customer.rental_contracts.create()
        with self.assertRaises(NotSupportedError):self.customer.rental_contracts.add(self.contract)

    def test_contract_has_no_reverse_dependency_fk(self):
        for field in RentalContract._meta.fields:
            if field.is_relation:self.assertNotIn(field.related_model._meta.app_label,{"contract_payments","documents","telegram_integration"})

    def test_invalid_duration_amount_currency_state_and_null_pending_rejected(self):
        for values in ({"original_duration_days":0},{"original_duration_days":366},
                       {"initial_amount":"0.99"},{"total_paid_amount":"-1"},{"currency":"USD"},{"status":"draft"},
                       {"pending_operation_ref":uuid.uuid4()},{"pending_kind":"initial"},{"party_type":"invalid"},
                       {"planned_end_at":self.contract.planned_start_at},{"status":"payment_pending","pending_operation_ref":uuid.uuid4(),"payment_method":self.method,"pending_kind":None}):
            with self.subTest(values=values),self.assertRaises(IntegrityError),transaction.atomic():
                self.make_contract(reservation=self.make_reservation(item=self.make_item()),**values)

    def test_postgresql_rejects_nan_even_through_direct_sql(self):
        for table, field, obj in (("rental_contract", "hourly_rate_applied", self.contract),
                                   ("rental_contract", "initial_amount", self.contract),
                                   ("rental_contract", "total_paid_amount", self.contract),
                                   ("exchange_rate", "value_rub", self.make_rate()),
                                   ("contract_payment", "amount", self.make_contract_payment())):
            with self.subTest(table=table,field=field),self.assertRaises(IntegrityError),transaction.atomic(),connection.cursor() as cursor:
                cursor.execute(f'UPDATE "{table}" SET "{field}"=%s::numeric WHERE id=%s',["NaN", obj.pk])

    def test_all_six_contract_states_have_valid_synthetic_facts(self):
        for status in RentalContract.Status.values:
            with self.subTest(status=status):
                reservation=self.make_reservation(item=self.make_item())
                obj=self.make_contract(status=status,reservation=reservation)
                self.assertEqual(obj.status,status)
                if status in {"paid","active","completed","payment_pending"}:
                    self.assertEqual(obj.payment_method.verification_status,"confirmed")
                if obj.rental_id:
                    self.assertEqual(obj.rental.payment_method_id,obj.payment_method_id)

    def test_creation_and_reservation_unique(self):
        with self.assertRaises(IntegrityError),transaction.atomic():self.make_contract()
        with self.assertRaises(IntegrityError),transaction.atomic():
            self.make_contract(reservation=self.make_reservation(item=self.make_item()),creation_key=self.contract.creation_key)

    def test_fk_protect(self):
        with self.assertRaises(ProtectedError):self.customer.delete()
        with self.assertRaises(ProtectedError):self.tariff.product.delete()

    def test_snapshots_are_independent_and_cannot_be_overwritten(self):
        before=dict(self.contract.item_snapshot)
        self.product.name="Renamed synthetic product";self.product.save()
        self.contract.refresh_from_db();self.assertEqual(self.contract.item_snapshot,before)
        self.contract.party_snapshot={}
        with self.assertRaises(NotSupportedError):self.contract.save(update_fields=["party_snapshot"])

    def test_aware_time_validation(self):
        self.contract.planned_start_at=self.now.replace(tzinfo=None)
        with self.assertRaises(ValidationError):self.contract.clean()

    def test_other_pool_routes_stay_unavailable(self):
        # P4 now owns the implemented Telegram routes; malformed document UUID is still unavailable.
        for route in ("/api/documents/123/download/",):
            with self.subTest(route=route),self.assertRaises(Resolver404):resolve(route)

    def test_approved_service_signatures_are_keyword_only(self):
        services=importlib.import_module("apps.contracts.services")
        for name in services.__all__:
            method = getattr(services, name)
            if not inspect.isfunction(method) or name == "academic_mutation_lock":
                continue
            parameters=inspect.signature(method).parameters
            self.assertTrue(parameters)
            self.assertTrue(all(p.kind==inspect.Parameter.KEYWORD_ONLY for p in parameters.values()))
        error=services.ContractError("conflict","Safe internal description")
        self.assertEqual(error.code,"conflict")

    def test_factory_refuses_primary_or_academic_runtime_database(self):
        for name in ("beri","beri_academic"):
            with self.subTest(name=name),patch.dict(connection.settings_dict,{"NAME":name}):
                with self.assertRaises(RuntimeError):insert_fact(RentalContract)

    def test_advisory_helper_uses_approved_key(self):
        with patch.object(connection,"cursor") as cursor:
            academic_mutation_lock()
            cursor.return_value.__enter__.return_value.execute.assert_called_once_with("SELECT pg_advisory_xact_lock(42612026, 1)")


class AcademicLockTests(TransactionTestCase):
    def test_requires_atomic(self):
        with self.assertRaises(TransactionManagementError):academic_mutation_lock()

    def test_real_advisory_lock_serializes_until_commit(self):
        started=threading.Event();acquired=threading.Event();errors=[]
        def worker():
            close_old_connections()
            try:
                with transaction.atomic():
                    started.set();academic_mutation_lock();acquired.set()
            except Exception as exc:errors.append(exc)
            finally:connection.close()
        thread=threading.Thread(target=worker)
        with transaction.atomic():
            academic_mutation_lock();thread.start();self.assertTrue(started.wait(3))
            self.assertFalse(acquired.wait(0.2))
        thread.join(5);self.assertFalse(thread.is_alive());self.assertFalse(errors);self.assertTrue(acquired.is_set())

    def test_rollback_releases_advisory_lock(self):
        try:
            with transaction.atomic():academic_mutation_lock();raise ValueError("rollback")
        except ValueError:pass
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND pid=pg_backend_pid() AND classid=42612026 AND objid=1")
            self.assertEqual(cursor.fetchone()[0],0)


class AcademicIsolationTests(TestCase):
    def test_bad_runtime_db_port_and_public_document_root_fail_closed(self):
        import os
        import subprocess
        import sys
        for override in ({"DB_NAME":"beri"},{"DB_PORT":"55432"},{"AC_PRIVATE_DOCUMENT_ROOT":str(settings.BASE_DIR.parent / "media" / "private")}):
            environment=os.environ.copy();environment.update(override)
            with self.subTest(override=override):
                result=subprocess.run([sys.executable,"-c","import django; django.setup()"],cwd=settings.BASE_DIR,env=environment,capture_output=True,text=True,timeout=20)
                self.assertNotEqual(result.returncode,0)
                self.assertIn("ImproperlyConfigured",result.stderr)

    def test_no_bot_token_or_public_private_media_setting(self):
        self.assertFalse(hasattr(settings,"TELEGRAM_BOT_TOKEN"))
        self.assertNotEqual(settings.AC_PRIVATE_DOCUMENT_ROOT,settings.BASE_DIR)
        self.assertNotIn(settings.BASE_DIR.parent,settings.AC_PRIVATE_DOCUMENT_ROOT.parents)


class FinancialConstraintRaceTests(AcademicFixtures, TransactionTestCase):
    def race(self, operation):
        barrier=threading.Barrier(2);outcomes=[];errors=[]
        def worker():
            close_old_connections()
            try:
                with transaction.atomic():
                    barrier.wait(timeout=5)
                    operation()
                outcomes.append("created")
            except IntegrityError:outcomes.append("conflict")
            except Exception as exc:errors.append(exc)
            finally:connection.close()
        threads=[threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:thread.start()
        for thread in threads:thread.join(10)
        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertFalse(errors)
        self.assertCountEqual(outcomes,["created","conflict"])

    def test_concurrent_contract_payment_pending_is_unique(self):
        self.race(lambda:self.make_contract_payment())
        self.assertEqual(self.contract.payments.count(),1)

    def test_concurrent_extension_pending_is_unique(self):
        self.race(lambda:self.make_extension())
        self.assertEqual(self.contract.extensions.count(),1)

    def test_concurrent_active_telegram_binding_is_unique(self):
        self.race(lambda:self.make_binding())
        self.assertEqual(self.customer.telegram_bindings.count(),1)
