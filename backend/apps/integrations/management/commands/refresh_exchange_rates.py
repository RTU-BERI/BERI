from django.db import DatabaseError
from django.core.management.base import BaseCommand, CommandError
from apps.integrations.errors import IntegrationError
from apps.integrations.services import refresh_exchange_rates


class Command(BaseCommand):
    help = "Fetch and atomically save the official CBR USD/EUR pair (academic DB only)."

    def handle(self, *args, **options):
        try:
            pair = refresh_exchange_rates()
        except (IntegrationError, DatabaseError):
            raise CommandError("CBR refresh unavailable; previous rates retained.") from None
        self.stdout.write(self.style.SUCCESS(f"CBR USD/EUR saved: {pair[0].rate_date.isoformat()}"))
