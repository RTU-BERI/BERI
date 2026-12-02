"""Real PostgreSQL concurrency. HTTP providers are mocked, database locks are not."""
import threading
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.db import close_old_connections, connection
from django.test import TransactionTestCase
from django.utils import timezone

from . import clients, services
from .errors import IntegrationError
from .models import ExchangeRate, Organization
from .persistence import _save_organizations, _save_rates
from .test_integrations import organization_values, xml


class IntegrationConcurrencyTests(TransactionTestCase):
    def setUp(self):cache.clear()

    def run_parallel(self, operation):
        barrier=threading.Barrier(2);results=[];errors=[]
        def worker():
            close_old_connections()
            try:
                barrier.wait(timeout=5);results.append(operation())
            except Exception as exc:errors.append(exc)
            finally:connection.close()
        threads=[threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:thread.start()
        for thread in threads:thread.join(10)
        self.assertTrue(all(not t.is_alive() for t in threads));self.assertFalse(errors)
        return results

    def test_concurrent_organization_upsert_preserves_one_uuid(self):
        results=self.run_parallel(lambda:_save_organizations([organization_values()])[0].pk)
        self.assertEqual(Organization.objects.count(),1)
        self.assertEqual(results[0],results[1])

    def test_older_inflight_organization_result_does_not_overwrite_newer_snapshot(self):
        old=organization_values(fetched_at=timezone.now()-timedelta(seconds=1),name="Older synthetic")
        new=organization_values(name="Newer synthetic")
        _save_organizations([new]);result=_save_organizations([old])
        self.assertEqual(result[0].name,"Newer synthetic")

    def test_concurrent_rate_upsert_keeps_exactly_two_records(self):
        pair=clients.parse_cbr(xml())
        self.run_parallel(lambda:_save_rates(pair,timezone.now()))
        self.assertEqual(ExchangeRate.objects.count(),2)

    def test_reader_sees_old_pair_until_atomic_refresh_commits(self):
        _save_rates(clients.parse_cbr(xml()),timezone.now()-timedelta(seconds=1))
        first_written=threading.Event();release=threading.Event();errors=[]
        def writer():
            close_old_connections()
            try:
                def pause(execute,sql,params,many,context):
                    result=execute(sql,params,many,context)
                    if sql.startswith("INSERT INTO exchange_rate") and params[1]=="EUR":
                        first_written.set()
                        if not release.wait(5):raise RuntimeError("Reader did not release writer")
                    return result
                with connection.execute_wrapper(pause):
                    _save_rates(clients.parse_cbr(xml(usd="91",eur="101")),timezone.now())
            except Exception as exc:errors.append(exc)
            finally:connection.close()
        thread=threading.Thread(target=writer);thread.start()
        try:
            self.assertTrue(first_written.wait(5))
            old={r.currency:str(r.value_rub) for r in services._cached_pair()}
            self.assertEqual(old,{"USD":"90.00000000","EUR":"100.00000000"})
        finally:release.set();thread.join(10)
        self.assertFalse(thread.is_alive());self.assertFalse(errors)
        self.assertEqual({r.currency:str(r.value_rub) for r in services._cached_pair()}, {"USD":"91.00000000","EUR":"101.00000000"})

    def test_session_lock_allows_only_one_inflight_provider_call_and_is_released(self):
        started=threading.Event();release=threading.Event();errors=[]
        def provider():
            self.assertFalse(connection.in_atomic_block)
            started.set()
            if not release.wait(5):raise RuntimeError("Provider was not released")
            return clients.parse_cbr(xml())
        def worker():
            close_old_connections()
            try:services.refresh_exchange_rates()
            except Exception as exc:errors.append(exc)
            finally:connection.close()
        with patch.object(clients,"fetch_rates",side_effect=provider) as fetch:
            thread=threading.Thread(target=worker);thread.start()
            try:
                self.assertTrue(started.wait(5))
                with self.assertRaises(IntegrationError):services.refresh_exchange_rates()
                self.assertEqual(fetch.call_count,1)
            finally:release.set();thread.join(10)
        self.assertFalse(errors);self.assertFalse(thread.is_alive())
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s,%s)",services.CBR_LOCK);self.assertTrue(cursor.fetchone()[0])
            cursor.execute("SELECT pg_advisory_unlock(%s,%s)",services.CBR_LOCK)

    def test_network_error_releases_session_lock(self):
        with patch.object(clients,"fetch_rates",side_effect=IntegrationError("upstream_unavailable")):
            with self.assertRaises(IntegrationError):services.refresh_exchange_rates()
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND pid=pg_backend_pid() AND classid=%s AND objid=%s",services.CBR_LOCK)
            self.assertEqual(cursor.fetchone()[0],0)
