import logging

SAFE_CODES = {
    "handler_failed",
    "notification_ack_unconfirmed",
    "invalid_notification_identity",
    "notification_claim_failed",
}


class SafeFormatter(logging.Formatter):
    def format(self, record):
        # Never format Updates, tokens, HTTP request URLs, headers, args or tracebacks.
        code = record.msg if isinstance(record.msg, str) and not record.args else ""
        if record.name.startswith("bot.") and code in SAFE_CODES:
            return f"{record.levelname} {code}"
        return f"{record.levelname} external_event"


def configure_logging():
    handler = logging.StreamHandler()
    handler.setFormatter(SafeFormatter())
    logging.basicConfig(level=logging.WARNING, handlers=[handler], force=True)
