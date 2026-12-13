"""Recover returns committed before their initial payment callback ran."""
from django.core.management.base import BaseCommand
from apps.rentals.models import Rental
from apps.payments.services import initial_payment


class Command(BaseCommand):
    help = "Prepare missing initial payments; never redispatch pending/failed attempts."

    def handle(self, *args, **options):
        prepared = review = 0
        for rental_id in Rental.objects.filter(status=Rental.Status.COMPLETED,
                final_amount__gt=0, payments__isnull=True).values_list("pk", flat=True).iterator():
            if initial_payment(rental_id) is None:
                review += 1
            else:
                prepared += 1
        self.stdout.write(f"Prepared={prepared}; requires_review={review}. Existing attempts are never redispatched.")
