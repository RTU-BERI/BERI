"""P5: synthetic providers, real PostgreSQL persistence and concurrent requests.

No external requests are made by these tests. Live smoke is run separately.
"""
import io
import json
import threading
import time
import urllib.error
import uuid
from datetime import timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.core import signing
from django.core.cache import cache
from django.core.management import call_command, CommandError
from django.db import close_old_connections, connection, transaction
from django.db.utils import NotSupportedError
from django.test import SimpleTestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Account
from . import clients, services
from .errors import IntegrationError
from .models import ExchangeRate, Organization
from .persistence import _save_organizations, _save_rates

INN = "0000000000"  # Deliberately synthetic; not an actual organization's INN.
TEST_KEY = "synthetic-test-key-not-a-credential"


def party(kpp="", **overrides):
    data = {"type": "LEGAL", "inn": INN, "kpp": kpp, "ogrn": "0000000000000",
            "name": {"full_with_opf": "Синтетическое учебное ЮЛ"},
            "address": {"value": "Синтетический адрес"}}
    data.update(overrides)
    return {"value": "Synthetic organization", "data": data}


def xml(*, date="02.12.2026", nominal="1", usd="90,0000", eur="100,0000"):
    return (f'<?xml version="1.0" encoding="windows-1251"?><ValCurs Date="{date}" name="Курсы">'
            f'<Valute><CharCode>USD</CharCode><Nominal>{nominal}</Nominal><Value>{usd}</Value></Valute>'
            f'<Valute><CharCode>EUR</CharCode><Nominal>1</Nominal><Value>{eur}</Value></Valute>'
            '</ValCurs>').encode("cp1251")


def organization_values(**overrides):
    values = dict(inn=INN, kpp="", ogrn="0000000000000", name="Синтетическое ЮЛ",
                  legal_address="Синтетический адрес", source="dadata", fetched_at=timezone.now())
    values.update(overrides)
    return values


class HTTPClientTests(SimpleTestCase):
    def setUp(self):
        self.autocommit = patch.object(clients, "require_autocommit")
        self.autocommit.start()
        self.addCleanup(self.autocommit.stop)
        self.opener_patch = patch.object(clients.urllib.request, "build_opener")
        self.opener = self.opener_patch.start().return_value
        self.addCleanup(self.opener_patch.stop)
        self.response = self.opener.open.return_value.__enter__.return_value
        self.response.status = 200
        self.response.headers = {}
        self.response.read.return_value = b'{"suggestions": []}'

    def test_fixed_https_post_token_header_timeout_and_body_limit(self):
        self.assertEqual(clients.fetch_organizations(INN, TEST_KEY), [])
        request = self.opener.open.call_args.args[0]
        self.assertEqual(request.full_url, clients.PARTY_URL)
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "Token " + TEST_KEY)
        self.assertEqual(json.loads(request.data), {"query": INN, "count": 10, "type": "LEGAL"})
        self.assertEqual(self.opener.open.call_args.kwargs, {"timeout": 5})
        self.response.read.assert_called_once_with(clients.MAX_RESPONSE_BYTES + 1)

    def test_addresses_use_only_fixed_destination(self):
        clients.fetch_addresses("Учебный адрес", TEST_KEY)
        self.assertEqual(self.opener.open.call_args.args[0].full_url, clients.ADDRESS_URL)
        self.assertEqual(clients._NoRedirects().redirect_request(None, None, 302, "", {}, "https://evil.invalid"), None)
        with self.assertRaises(IntegrationError):clients._request("https://evil.invalid")
        self.assertEqual(self.opener.open.call_count, 1)

    def test_network_errors_are_safe_and_not_retried(self):
        for error in (TimeoutError(TEST_KEY), OSError(TEST_KEY), urllib.error.URLError(TEST_KEY)):
            with self.subTest(error=type(error).__name__):
                self.opener.open.reset_mock();self.opener.open.side_effect = error
                with self.assertRaises(IntegrationError) as caught:clients.fetch_addresses("Адрес", TEST_KEY)
                self.assertNotIn(TEST_KEY, str(caught.exception))
                self.assertEqual(self.opener.open.call_count, 1)

    def test_http_errors_are_sanitized(self):
        for status in (301, 401, 403, 429, 500, 503):
            with self.subTest(status=status):
                self.opener.open.side_effect = urllib.error.HTTPError(clients.PARTY_URL, status, TEST_KEY, {}, None)
                with self.assertRaises(IntegrationError) as caught:clients.fetch_organizations(INN, TEST_KEY)
                self.assertEqual(caught.exception.code, "upstream_unavailable")
                self.assertNotIn(TEST_KEY, str(caught.exception))

    def test_non_200_response_and_large_declared_or_actual_body(self):
        self.response.status=204
        with self.assertRaises(IntegrationError):clients.fetch_organizations(INN, TEST_KEY)
        self.response.status=200;self.response.headers={"Content-Length": str(clients.MAX_RESPONSE_BYTES+1)}
        with self.assertRaises(IntegrationError):clients.fetch_organizations(INN, TEST_KEY)
        self.response.headers={};self.response.read.return_value=b"x"*(clients.MAX_RESPONSE_BYTES+1)
        with self.assertRaises(IntegrationError):clients.fetch_organizations(INN, TEST_KEY)

    def test_json_encoding_and_envelope_validation(self):
        for body in (b'not json', b'\xff', b'[]', b'{}', b'{"suggestions":{}}', json.dumps({"suggestions":[{}]*11}).encode()):
            with self.subTest(body=body[:25]):
                self.response.read.return_value=body
                with self.assertRaises(IntegrationError):clients.fetch_organizations(INN, TEST_KEY)

    def test_valid_empty_response_is_not_an_error(self):
        self.assertEqual(clients.fetch_addresses("Учебный адрес", TEST_KEY), [])


class XMLTests(SimpleTestCase):
    def test_valid_cp1251_date_comma_and_nonunit_nominal(self):
        pair=clients.parse_cbr(xml(nominal="10", usd="900,12345678"))
        self.assertEqual(pair[0]["nominal"],10)
        self.assertEqual(pair[0]["value_rub"],Decimal("900.12345678"))
        self.assertEqual(pair[0]["rate_date"].isoformat(),"2026-12-02")
        self.assertEqual([r["currency"] for r in pair],["USD","EUR"])

    def test_rejects_missing_duplicate_currency_and_ambiguous_children(self):
        body=xml()
        for changed in (body.replace(b'<CharCode>EUR</CharCode>',b'<CharCode>GBP</CharCode>'),
                        body.replace(b'<CharCode>EUR</CharCode>',b'<CharCode>USD</CharCode>'),
                        body.replace(b'<Nominal>1</Nominal>',b'<Nominal>1</Nominal><Nominal>2</Nominal>',1),
                        body.replace(b'<CharCode>USD</CharCode>',b'<CharCode>USD</CharCode><CharCode>EUR</CharCode>',1)):
            with self.subTest(body=changed),self.assertRaises(IntegrationError):clients.parse_cbr(changed)

    def test_invalid_xml_date_nominal_value_and_size(self):
        for body in (b'<broken',xml(date="31.02.2026"),xml(date="2.12.2026"),xml(nominal="0"),xml(nominal="2147483648"),
                     xml(nominal="1.0"),xml(usd="0"),xml(usd="-1"),xml(usd="NaN"),xml(usd="Infinity"),xml(usd="1,123456789"),b'x'*(clients.MAX_RESPONSE_BYTES+1)):
            with self.subTest(body=body[:30]),self.assertRaises(IntegrationError):clients.parse_cbr(body)

    def test_dtd_internal_external_entities_and_utf16_dtd_are_forbidden(self):
        for declaration in ('<!DOCTYPE ValCurs [<!ENTITY x "boom">]>',
                            '<!DOCTYPE ValCurs SYSTEM "file:///etc/passwd">',
                            '<!DOCTYPE ValCurs [<!ENTITY x SYSTEM "https://evil.invalid">]>'):
            for encoding in ("utf-8","utf-16"):
                body=(f'<?xml version="1.0" encoding="{encoding}"?>'+declaration+'<ValCurs Date="02.12.2026"/>').encode(encoding)
                with self.subTest(declaration=declaration,encoding=encoding),self.assertRaises(IntegrationError):clients.parse_cbr(body)


@override_settings(DADATA_API_KEY=TEST_KEY)
class IntegrationCase(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.customer=Account.objects.create_user(phone="+12025550101",password=None,account_type="customer",status="synthetic_p5")
        self.other=Account.objects.create_user(phone="+12025550102",password=None,account_type="employee",status="synthetic_p5")
        self.api=APIClient();self.api.force_authenticate(self.customer)

    def search(self, inn=INN):
        return services.search_organizations(customer_id=self.customer.pk,inn=inn)

    def addresses(self, query="Учебный адрес"):
        return services.suggest_addresses(customer_id=self.customer.pk,query=query)

    def save_rates(self, *, days=0, age=0, usd="90", eur="100"):
        pair=clients.parse_cbr(xml(usd=usd,eur=eur))
        for row in pair:row["rate_date"]+=timedelta(days=days)
        return _save_rates(pair,timezone.now()-timedelta(hours=age))


class OrganizationTests(IntegrationCase):
    @patch.object(clients,"fetch_organizations",return_value=[party()])
    def test_valid_organization_exact_dto_and_snapshot_without_network(self, fetch):
        result=self.search();self.assertEqual(len(result),1)
        self.assertEqual(set(result[0]),{"id","inn","kpp","ogrn","name","legal_address","source","fetched_at"})
        self.assertTrue(result[0]["fetched_at"].endswith("Z"))
        snapshot=services.get_organization_snapshot(result[0]["id"])
        self.assertEqual(snapshot["organization_id"],result[0]["id"])
        self.assertEqual(set(snapshot),{"organization_id","inn","kpp","ogrn","name","legal_address","fetched_at"})
        self.assertEqual(fetch.call_count,1)

    @patch.object(clients,"fetch_organizations",return_value=[party("AB1234567"),party("000000001")])
    def test_multiple_branches_and_string_kpp_not_first_auto_selection(self, fetch):
        result=self.search();self.assertEqual(len(result),2);self.assertEqual(Organization.objects.count(),2)
        self.assertCountEqual([r["kpp"] for r in result],["AB1234567","000000001"])

    @patch.object(clients,"fetch_organizations",return_value=[])
    def test_not_found_is_empty_success(self, fetch):self.assertEqual(self.search(),[])

    @patch.object(clients,"fetch_organizations")
    def test_invalid_inn_rejected_before_provider(self, fetch):
        for inn in (None,"","123","0"*12,"０"*10," "+INN,INN+" ",1234567890):
            with self.subTest(inn=inn),self.assertRaises(IntegrationError) as caught:self.search(inn)
            self.assertEqual(caught.exception.code,"invalid_input")
        fetch.assert_not_called()

    @patch.object(clients,"fetch_organizations",return_value=[party(type="INDIVIDUAL"),party(inn="1111111111")])
    def test_ip_and_wrong_inn_are_not_persisted(self, fetch):
        self.assertEqual(self.search(),[]);self.assertFalse(Organization.objects.exists())

    @patch.object(clients,"fetch_organizations",return_value=[party(kpp=None)])
    def test_absent_kpp_normalized_to_empty(self, fetch):self.assertEqual(self.search()[0]["kpp"],"")

    @patch.object(clients,"fetch_organizations")
    def test_invalid_mandatory_fields_fail_without_fabricating_data(self, fetch):
        for values in ({"ogrn":None},{"name":{}},{"address":None},{"kpp":"x"*10},{"name":{"full_with_opf":" "}}):
            with self.subTest(values=values):
                fetch.return_value=[party(**values)]
                with self.assertRaises(IntegrationError):self.search()
                self.assertFalse(Organization.objects.exists())

    @patch.object(clients,"fetch_organizations")
    def test_repeat_updates_same_uuid_but_preexisting_snapshot_does_not_change(self, fetch):
        fetch.return_value=[party()];first=self.search()[0];snapshot=services.get_organization_snapshot(first["id"])
        fetch.return_value=[party(name={"full_with_opf":"Новое синтетическое название"})]
        second=self.search()[0]
        self.assertEqual(first["id"],second["id"]);self.assertEqual(Organization.objects.count(),1)
        self.assertNotEqual(snapshot["name"],second["name"])

    @patch.object(clients,"fetch_organizations")
    def test_identical_provider_duplicates_deduplicated_conflicting_duplicates_rejected(self, fetch):
        fetch.return_value=[party(),party()];self.assertEqual(len(self.search()),1)
        fetch.return_value=[party(),party(ogrn="1111111111111")]
        with self.assertRaises(IntegrationError):self.search()
        self.assertEqual(Organization.objects.count(),1)

    def test_snapshot_bad_uuid_and_missing_saved_organization(self):
        for pk,code in (("bad","invalid_input"),(uuid.uuid4(),"not_found")):
            with self.subTest(pk=pk),self.assertRaises(IntegrationError) as caught:services.get_organization_snapshot(pk)
            self.assertEqual(caught.exception.code,code)

    @override_settings(DADATA_API_KEY="")
    @patch.object(clients,"fetch_organizations")
    def test_missing_key_safe_and_does_not_consume_budget(self, fetch):
        with self.assertRaises(IntegrationError):self.search()
        fetch.assert_not_called()
        with override_settings(DADATA_API_KEY=TEST_KEY):
            fetch.return_value=[]
            for _ in range(30):self.search()
        self.assertEqual(fetch.call_count,30)

    @patch.object(clients,"fetch_organizations",return_value=[])
    @patch.object(clients,"fetch_addresses",return_value=[])
    @patch.object(services.time,"time",return_value=120)
    def test_shared_thirty_attempt_budget_per_account_per_minute(self, clock, addresses, organizations):
        for _ in range(15):self.search();self.addresses()
        with self.assertRaises(IntegrationError) as caught:self.search()
        self.assertEqual(caught.exception.code,"rate_limited")
        self.assertEqual(organizations.call_count+addresses.call_count,30)
        customer=Account.objects.create_user(phone="+12025550103",password=None,account_type="customer",status="synthetic_p5")
        services.search_organizations(customer_id=customer.pk,inn=INN)
        clock.return_value=180;self.search()
        self.assertEqual(organizations.call_count+addresses.call_count,32)

    @patch.object(clients,"fetch_organizations",side_effect=IntegrationError("upstream_unavailable"))
    @patch.object(services.time,"time",return_value=120)
    def test_failed_provider_attempts_also_count_toward_budget(self, clock, fetch):
        for _ in range(30):
            with self.assertRaises(IntegrationError):self.search()
        with self.assertRaises(IntegrationError) as caught:self.search()
        self.assertEqual(caught.exception.code,"rate_limited");self.assertEqual(fetch.call_count,30)

    @patch.object(clients,"fetch_organizations",return_value=[])
    def test_no_external_provider_call_from_inside_atomic(self, fetch):
        with transaction.atomic(),self.assertRaises(IntegrationError):self.search()
        fetch.assert_not_called()


class AddressTests(IntegrationCase):
    @patch.object(clients,"fetch_addresses",return_value=[{"value":"Учебный адрес","data":{"fias_id":None}}])
    def test_address_signed_payload_no_repeat_network_and_null_fias(self, fetch):
        row=self.addresses()[0];self.assertEqual(set(row),{"value","fias_id","address_token"})
        self.assertIsNone(row["fias_id"])
        self.assertEqual(services.verify_address_token(row["address_token"]),{"value":"Учебный адрес","fias_id":None})
        self.assertEqual(fetch.call_count,1)

    @patch.object(clients,"fetch_addresses",return_value=[])
    def test_empty_suggestions(self, fetch):self.assertEqual(self.addresses(),[])

    @patch.object(clients,"fetch_addresses")
    def test_query_length_and_controls_validated_before_network(self, fetch):
        for query in ("ab","x"*201,None,"foo\nbar"):
            with self.subTest(query=query),self.assertRaises(IntegrationError):self.addresses(query)
        fetch.assert_not_called()

    def test_tampered_expired_wrong_salt_invalid_structure_and_oversized_tokens(self):
        good=signing.dumps({"value":"Учебный адрес","fias_id":None},salt=services.ADDRESS_SALT)
        with patch("django.core.signing.time.time",return_value=time.time()+901):
            with self.assertRaises(IntegrationError):services.verify_address_token(good)
        invalid=[good+"x",signing.dumps({"value":"Адрес","fias_id":None},salt="wrong"),"x"*8193,None]
        for payload in ([],{"value":"Адрес"},{"value":"Адрес","fias_id":"bad"},{"value":"Адрес","fias_id":None,"owner":"forged"}):
            invalid.append(signing.dumps(payload,salt=services.ADDRESS_SALT))
        for token in invalid:
            with self.subTest(token=str(token)[:15]),self.assertRaises(IntegrationError):services.verify_address_token(token)

    @patch.object(clients,"fetch_addresses",return_value=[{"value":"Учебный адрес","data":{"fias_id":"00000000-0000-4000-8000-000000000001"}}]*10)
    def test_ten_addresses_and_valid_fias_uuid(self, fetch):
        rows=self.addresses();self.assertEqual(len(rows),10)
        self.assertEqual(services.verify_address_token(rows[0]["address_token"])["fias_id"],"00000000-0000-4000-8000-000000000001")

    @patch.object(clients,"fetch_addresses")
    def test_bad_provider_address_shape_not_signed(self, fetch):
        for row in ({}, {"value":"Адрес","data":None},{"value":"Адрес","data":{"fias_id":"bad"}}, {"value":"","data":{}}):
            fetch.return_value=[row]
            with self.assertRaises(IntegrationError):self.addresses()


class RateTests(IntegrationCase):
    @patch.object(clients,"fetch_rates",side_effect=lambda:clients.parse_cbr(xml()))
    def test_refresh_command_and_idempotent_upsert(self, fetch):
        out=io.StringIO();call_command("refresh_exchange_rates",stdout=out)
        first={r.currency:r.pk for r in ExchangeRate.objects.all()}
        services.refresh_exchange_rates();self.assertEqual(ExchangeRate.objects.count(),2)
        self.assertEqual(first,{r.currency:r.pk for r in ExchangeRate.objects.all()})
        self.assertIn("2026-12-02",out.getvalue())

    @patch.object(clients,"fetch_rates",side_effect=IntegrationError("upstream_unavailable"))
    def test_command_failure_retains_history(self, fetch):
        self.save_rates()
        with self.assertRaises(CommandError):call_command("refresh_exchange_rates",stdout=io.StringIO())
        self.assertEqual(ExchangeRate.objects.count(),2)

    def test_decimal_conversion_nominal_rounding_and_optional_amount(self):
        pair=clients.parse_cbr(xml(nominal="10",usd="900",eur="32"))
        _save_rates(pair,timezone.now())
        dto=services.get_exchange_rates(amount="3600.00")
        self.assertEqual(dto["equivalents"],{"USD":"40.00","EUR":"112.50"})
        self.assertEqual(services.get_exchange_rates(amount="1")["equivalents"]["EUR"],"0.03")
        self.assertIsNone(services.get_exchange_rates()["amount_rub"])
        self.assertIsNone(services.get_exchange_rates()["equivalents"])
        self.assertFalse(dto["stale"])
        self.assertTrue(all(r["fetched_at"].endswith("Z") for r in dto["rates"]))

    def test_round_half_up_not_bankers_rounding(self):
        self.save_rates(usd="8",eur="8")
        self.assertEqual(services.get_exchange_rates(amount="1")["equivalents"],{"USD":"0.13","EUR":"0.13"})

    @patch.object(clients,"fetch_rates")
    def test_invalid_amount_never_fetches_rates(self, fetch):
        for amount in ("", "-1","NaN","Infinity","1e2","1,00","1.001","10000000000.00",1.0,"０"):
            with self.subTest(amount=amount),self.assertRaises(IntegrationError) as caught:services.get_exchange_rates(amount=amount)
            self.assertEqual(caught.exception.code,"invalid_input")
        fetch.assert_not_called()

    def test_zero_and_maximum_amount(self):
        self.save_rates()
        self.assertEqual(services.get_exchange_rates(amount="0")["amount_rub"],"0.00")
        self.assertEqual(services.get_exchange_rates(amount="9999999999.99")["amount_rub"],"9999999999.99")

    @patch.object(clients,"fetch_rates",side_effect=IntegrationError("upstream_unavailable"))
    def test_stale_fallback_and_cooldown_limit(self, fetch):
        self.save_rates(age=37)
        for _ in range(10):self.assertTrue(services.get_exchange_rates(amount="3600")["stale"])
        self.assertEqual(fetch.call_count,1)
        self.assertEqual(ExchangeRate.objects.count(),2)

    @patch.object(clients,"fetch_rates",side_effect=IntegrationError("upstream_unavailable"))
    def test_no_cache_returns_503(self, fetch):
        with self.assertRaises(IntegrationError) as caught:services.get_exchange_rates()
        self.assertEqual(caught.exception.status,503)

    def test_history_retained_and_latest_complete_date_selected_without_mixing(self):
        self.save_rates(days=-1);self.save_rates()
        latest=ExchangeRate(currency="USD",rate_date=timezone.now().date()+timedelta(days=1),nominal=1,value_rub="99",fetched_at=timezone.now())
        from django.db import models
        models.Model.save(latest,force_insert=True)  # Explicit synthetic incomplete cache, not a runtime writer.
        dto=services.get_exchange_rates()
        self.assertEqual(dto["rate_date"],"2026-12-02")
        self.assertEqual({r["rate_date"] for r in dto["rates"]},{"2026-12-02"})
        self.assertEqual(ExchangeRate.objects.count(),5)

    @patch.object(clients,"fetch_rates",side_effect=IntegrationError("upstream_unavailable"))
    def test_incomplete_pairs_on_different_dates_are_not_cache(self, fetch):
        from django.db import models
        for currency,days in (("USD",0),("EUR",1)):
            row=ExchangeRate(currency=currency,rate_date=timezone.now().date()+timedelta(days=days),nominal=1,value_rub="99",fetched_at=timezone.now())
            models.Model.save(row,force_insert=True)
        with self.assertRaises(IntegrationError):services.get_exchange_rates()

    def test_incomplete_upstream_pair_not_partially_saved(self):
        values=clients.parse_cbr(xml())[:1]
        with self.assertRaises(IntegrationError):_save_rates(values,timezone.now())
        self.assertFalse(ExchangeRate.objects.exists())

    def test_second_write_failure_rolls_back_first_currency(self):
        self.save_rates();before=list(ExchangeRate.objects.order_by("currency").values())
        def fail_second(execute,sql,params,many,context):
            if sql.startswith("INSERT INTO exchange_rate") and params[1]=="USD":raise RuntimeError("Synthetic DB failure")
            return execute(sql,params,many,context)
        with connection.execute_wrapper(fail_second),self.assertRaises(RuntimeError):_save_rates(clients.parse_cbr(xml(usd="91",eur="101")),timezone.now())
        self.assertEqual(before,list(ExchangeRate.objects.order_by("currency").values()))

    @patch.object(clients,"fetch_rates")
    def test_no_refresh_http_inside_atomic(self, fetch):
        with transaction.atomic(),self.assertRaises(IntegrationError):services.refresh_exchange_rates()
        fetch.assert_not_called()


class APITests(IntegrationCase):
    paths=("/api/integrations/organizations/?inn="+INN,"/api/integrations/addresses/?query=abc","/api/integrations/exchange-rates/")

    def test_anonymous_employee_inactive_and_stale_session_role_denied(self):
        for user in (None,self.other):
            self.api.force_authenticate(user)
            for path in self.paths:
                response=self.api.get(path);self.assertEqual(response.status_code,403)
                self.assertEqual(set(response.data),{"code","detail"})
        self.api.force_authenticate(self.customer)
        Account.objects.filter(pk=self.customer.pk).update(is_active=False)
        for path in self.paths:self.assertEqual(self.api.get(path).status_code,403)
        Account.objects.filter(pk=self.customer.pk).update(is_active=True,account_type="employee")
        for path in self.paths:self.assertEqual(self.api.get(path).status_code,403)

    @patch.object(clients,"fetch_organizations",return_value=[party()])
    @patch.object(clients,"fetch_addresses",return_value=[])
    def test_active_customer_all_three_exact_contracts(self, addresses, organizations):
        self.save_rates()
        for path,key in zip(self.paths,("organizations","suggestions","rates")):
            response=self.api.get(path);self.assertEqual(response.status_code,200);self.assertIn(key,response.data)
            self.assertEqual(response["Cache-Control"],"private, no-store")
            self.assertNotIn(TEST_KEY,json.dumps(response.data))
        self.assertEqual(set(self.api.get(self.paths[-1]).data),{"rates","rate_date","stale","amount_rub","equivalents"})

    def test_real_session_auth_without_new_auth_backend(self):
        client=APIClient();client.force_login(self.customer,backend="apps.accounts.backends.AccountBackend")
        self.save_rates();self.assertEqual(client.get(self.paths[-1]).status_code,200)
        client.logout();self.assertEqual(client.get(self.paths[-1]).status_code,403)

    def test_bad_and_duplicate_unknown_params_safe_400(self):
        for path in ("/api/integrations/organizations/","/api/integrations/organizations/?inn=abc",self.paths[0]+"&inn="+INN,
                     self.paths[1]+"&url=https://evil.invalid","/api/integrations/exchange-rates/?amount=NaN"):
            response=self.api.get(path);self.assertEqual(response.status_code,400)
            self.assertEqual(set(response.data),{"code","detail"});self.assertEqual(response.data["code"],"invalid_input")

    @override_settings(DADATA_API_KEY="")
    def test_missing_key_returns_safe_503(self):
        response=self.api.get(self.paths[0]);self.assertEqual(response.status_code,503)
        self.assertEqual(response.data["code"],"upstream_unavailable")

    @patch.object(clients,"fetch_organizations",return_value=[])
    @patch.object(services.time,"time",return_value=120)
    def test_http_429_after_thirty_requests(self, clock, fetch):
        for _ in range(30):self.assertEqual(self.api.get(self.paths[0]).status_code,200)
        response=self.api.get(self.paths[0]);self.assertEqual(response.status_code,429)
        self.assertEqual(response.data["code"],"rate_limited")

    def test_mutations_are_not_exposed(self):
        for path in self.paths:
            self.assertEqual(self.api.post(path,{},format="json").status_code,405)

    def test_public_orm_guards_preserved(self):
        for model in (Organization,ExchangeRate):
            for call in (lambda:model().save(),lambda:model.objects.update(name="forged"),lambda:model.objects.bulk_create([]),lambda:model.objects.bulk_update([],[]),lambda:model.objects.all().delete()):
                with self.assertRaises(NotSupportedError):call()


class PrivacyTests(IntegrationCase):
    @override_settings(DEBUG=True)
    def test_sql_debug_does_not_record_dadata_requisites(self):
        from django.db import reset_queries
        marker="Synthetic private address not for SQL logs"
        reset_queries()
        _save_organizations([organization_values(legal_address=marker)])
        self.assertNotIn(marker,str(connection.queries))

    def test_access_log_redacts_address_query_but_preserves_other_routes(self):
        import logging
        from .privacy import IntegrationAccessFilter
        record=logging.LogRecord("django.server",logging.INFO,"",0,'"%s" %s %s',('GET /api/integrations/addresses/?query=SensitiveAddress HTTP/1.1',200,12),None)
        IntegrationAccessFilter().filter(record)
        self.assertNotIn("SensitiveAddress",record.getMessage());self.assertIn("?[redacted]",record.getMessage())
        for path in ("/api/%69ntegrations/addresses/", "/%61pi/integrations/addresses/", "/api%2fintegrations%2faddresses/", "//[", "//[invalid/path"):
            encoded=logging.LogRecord("django.server",logging.INFO,"",0,'"GET %s?query=SensitiveAddress HTTP/1.1"',(path,),None)
            IntegrationAccessFilter().filter(encoded)
            self.assertNotIn("SensitiveAddress",encoded.getMessage())
        other=logging.LogRecord("django.server",logging.INFO,"",0,'GET /api/products/?search=drill',(),None)
        IntegrationAccessFilter().filter(other);self.assertIn("search=drill",other.getMessage())

    @patch.object(clients,"fetch_addresses",return_value=[{"value":"\U0001f3e0"*1000,"data":{"fias_id":None}}])
    def test_maximum_unicode_address_token_always_round_trips(self, fetch):
        row=self.addresses()[0]
        self.assertLessEqual(len(row["address_token"]),services.MAX_ADDRESS_TOKEN_LENGTH)
        self.assertEqual(services.verify_address_token(row["address_token"])["value"],"\U0001f3e0"*1000)

    @patch.object(clients,"fetch_addresses",return_value=[{"value":"Address\ud800","data":{}}])
    def test_unpaired_unicode_surrogate_not_returned_to_renderer(self, fetch):
        with self.assertRaises(IntegrationError):self.addresses()
