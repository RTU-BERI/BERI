"""Scoped bearer authentication, only on the dedicated internal Telegram views."""

from dataclasses import dataclass
import hmac
from ipaddress import ip_address
import os
from django.conf import settings
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed


@dataclass(frozen=True)
class BotPrincipal:
    is_authenticated: bool = True


class BotAuthentication(BaseAuthentication):
    def authenticate_header(self, request):
        return "Bearer"

    def authenticate(self, request):
        expected = settings.AC_BOT_SERVICE_TOKEN
        if (
            not isinstance(expected, str)
            or not 43 <= len(expected) <= 256
            or not expected.isascii()
            or not expected.isprintable()
            or " " in expected
            or expected == os.environ.get("TELEGRAM_BOT_TOKEN")
        ):
            raise AuthenticationFailed("unauthorized")
        parts = get_authorization_header(request).split()
        if (
            len(parts) != 2
            or parts[0] != b"Bearer"
            or not hmac.compare_digest(parts[1], expected.encode("ascii"))
        ):
            raise AuthenticationFailed("unauthorized")
        try:
            local = ip_address(request.META.get("REMOTE_ADDR", "")).is_loopback
        except ValueError:
            local = False
        if not request.is_secure() and not local:
            raise AuthenticationFailed("unauthorized")
        return BotPrincipal(), None
