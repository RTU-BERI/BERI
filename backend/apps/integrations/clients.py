"""Fixed HTTPS destinations, bounded bodies, TLS verification and no retries.

The stdlib timeout is a socket-I/O timeout, not an overall execution deadline.
No provider bodies, headers, addresses or keys are logged by this module.
"""
import http.client
import json
import re
import urllib.error
import urllib.request
from datetime import datetime
from decimal import Decimal
from xml.etree import ElementTree

from django.db import connection
from django.views.decorators.debug import sensitive_variables

from .errors import IntegrationError

PARTY_URL = "https://suggestions.dadata.ru/suggestions/api/4_1/rs/findById/party"
ADDRESS_URL = "https://suggestions.dadata.ru/suggestions/api/4_1/rs/suggest/address"
CBR_URL = "https://www.cbr.ru/scripts/XML_daily.asp"
TIMEOUT = 5
MAX_RESPONSE_BYTES = 1024 * 1024


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never forward a DaData Authorization header, even to a redirect target.
        return None


def require_autocommit():
    if connection.in_atomic_block or not connection.get_autocommit():
        raise IntegrationError("upstream_unavailable")


@sensitive_variables()
def _request(url, *, payload=None, api_key=None):
    require_autocommit()
    if url not in {PARTY_URL, ADDRESS_URL, CBR_URL}:
        raise IntegrationError("upstream_unavailable")
    headers = {"User-Agent": "BERI-Academic/1.0", "Accept-Encoding": "identity"}
    if payload is not None:
        headers.update({"Content-Type": "application/json", "Accept": "application/json"})
    if api_key is not None:
        headers["Authorization"] = "Token " + api_key
    request = urllib.request.Request(
        url, data=None if payload is None else json.dumps(payload).encode("utf-8"),
        headers=headers,
    )
    failed = False
    try:
        with urllib.request.build_opener(_NoRedirects()).open(request, timeout=TIMEOUT) as response:
            if response.status != 200:
                failed = True
            else:
                length = response.headers.get("Content-Length")
                if length is not None and (not length.isdigit() or int(length) > MAX_RESPONSE_BYTES):
                    failed = True
                else:
                    body = response.read(MAX_RESPONSE_BYTES + 1)
                    if len(body) <= MAX_RESPONSE_BYTES:
                        return body
                    failed = True
    except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError):
        failed = True
    if failed:
        # Raise outside the provider exception handler: no raw chained exception.
        raise IntegrationError("upstream_unavailable")


@sensitive_variables("api_key", "body", "data")
def _dadata(url, payload, api_key):
    body = _request(url, payload=payload, api_key=api_key)
    invalid = False
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError):
        invalid = True
    if invalid or not isinstance(data, dict) or not isinstance(data.get("suggestions"), list):
        raise IntegrationError("upstream_unavailable")
    # Provider count is bounded independently of the input request's count.
    if len(data["suggestions"]) > 10:
        raise IntegrationError("upstream_unavailable")
    return data["suggestions"]


def fetch_organizations(inn, api_key):
    return _dadata(PARTY_URL, {"query": inn, "count": 10, "type": "LEGAL"}, api_key)


def fetch_addresses(query, api_key):
    return _dadata(ADDRESS_URL, {"query": query, "count": 10}, api_key)


class _NoDTDBuilder(ElementTree.TreeBuilder):
    def doctype(self, name, pubid, system):
        # Parser callback also catches UTF-16 and other XML encodings.
        raise ValueError("DTD is forbidden")


def parse_cbr(body):
    if not isinstance(body, bytes) or len(body) > MAX_RESPONSE_BYTES:
        raise IntegrationError("upstream_unavailable")
    invalid = False
    try:
        root = ElementTree.fromstring(body, parser=ElementTree.XMLParser(target=_NoDTDBuilder()))
        if root.tag != "ValCurs" or re.fullmatch(r"[0-9]{2}\.[0-9]{2}\.[0-9]{4}", root.attrib.get("Date", "")) is None:
            raise ValueError
        rate_date = datetime.strptime(root.attrib["Date"], "%d.%m.%Y").date()
        rates = {}
        for entry in root.findall("Valute"):
            codes = entry.findall("CharCode")
            # Reject ambiguous codes rather than selecting one silently.
            if len(codes) != 1:
                raise ValueError
            currency = codes[0].text
            if currency not in {"USD", "EUR"}:
                continue
            if currency in rates or len(entry.findall("Nominal")) != 1 or len(entry.findall("Value")) != 1:
                raise ValueError
            nominal_text = entry.findtext("Nominal", "").strip()
            value_text = entry.findtext("Value", "").strip()
            if re.fullmatch(r"[0-9]{1,10}", nominal_text) is None:
                raise ValueError
            if re.fullmatch(r"[0-9]{1,12}(?:[.,][0-9]{1,8})?", value_text) is None:
                raise ValueError
            nominal, value = int(nominal_text), Decimal(value_text.replace(",", "."))
            if not 1 <= nominal <= 2147483647 or not value.is_finite() or value <= 0:
                raise ValueError
            rates[currency] = {"currency": currency, "rate_date": rate_date, "nominal": nominal, "value_rub": value}
        if set(rates) != {"USD", "EUR"}:
            raise ValueError
    except (ElementTree.ParseError, ValueError, TypeError, OverflowError, RecursionError):
        invalid = True
    if invalid:
        raise IntegrationError("upstream_unavailable")
    return [rates[code] for code in ("USD", "EUR")]


def fetch_rates():
    return parse_cbr(_request(CBR_URL))
