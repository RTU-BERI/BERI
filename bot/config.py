"""Bot-only configuration. Never load a Django .env or connect to its database."""

from dataclasses import dataclass, field
from ipaddress import ip_address
import os
from pathlib import Path
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Settings:
    telegram_token: str = field(repr=False)
    service_token: str = field(repr=False)
    backend_url: str

    def __post_init__(self):
        value = urlsplit(self.backend_url)
        try:
            local = (
                value.hostname == "localhost" or ip_address(value.hostname).is_loopback
            )
        except ValueError:
            local = False
        if (
            value.scheme not in {"http", "https"}
            or not value.hostname
            or value.username
            or value.password
            or value.query
            or value.fragment
            or value.path not in {"", "/"}
            or (value.scheme == "http" and not local)
        ):
            raise ValueError("backend_url_invalid")
        if (
            not self.telegram_token
            or ":" not in self.telegram_token
            or not 43 <= len(self.service_token) <= 256
            or not self.service_token.isascii()
            or not self.service_token.isprintable()
            or " " in self.service_token
            or self.telegram_token == self.service_token
        ):
            raise ValueError("bot_credentials_invalid")


def load_settings(path=None):
    values = {}
    path = Path(path) if path else Path(__file__).with_name(".env")
    names = {"TELEGRAM_BOT_TOKEN", "AC_BOT_SERVICE_TOKEN", "AC_BACKEND_URL"}
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, separator, value = line.partition("=")
            if separator and key.strip() in names:
                values[key.strip()] = value.strip().strip("\"'")
    values.update({key: os.environ[key] for key in names if key in os.environ})
    return Settings(
        values.get("TELEGRAM_BOT_TOKEN", ""),
        values.get("AC_BOT_SERVICE_TOKEN", ""),
        values.get("AC_BACKEND_URL", "http://127.0.0.1:8000").rstrip("/"),
    )
