"""P5 privacy: reuse the existing connection-scoped SQL guard; redact GET queries.

No payment workflow is imported. This does not configure reverse proxies or
third-party HTTP loggers; operators must apply the same policy there.
"""
import logging
import re
from urllib.parse import unquote, urlsplit

from apps.payments.privacy import private_queries  # Existing generic cursor guard.


class IntegrationAccessFilter(logging.Filter):
    def filter(self, record):
        message = record.getMessage()
        def redact(match):
            raw_path = match.group(1)
            # WSGI resolves decoded paths; encoded segments must not bypass privacy.
            try:
                is_integration = unquote(urlsplit(raw_path).path).startswith("/api/integrations/")
            except ValueError:
                # Malformed request-targets must never crash the logging filter.
                # Conservatively omit their query string as well.
                is_integration = True
            if is_integration:
                return raw_path + "?[redacted]"
            return match.group(0)
        message = re.sub(r'(/[^?\s"]*)(?:\?[^\s"]*)', redact, message)
        record.msg, record.args = message, ()
        return True
