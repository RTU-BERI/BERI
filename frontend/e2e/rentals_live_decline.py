"""Trusted synthetic initial sandbox attempt after the real UI return."""
import json
import os
from pathlib import Path
from django.conf import settings
from django.test import override_settings
from apps.rentals.models import Rental
from apps.payments.services import create_payment_attempt

database = settings.DATABASES['default']
manifest_path = Path(os.environ['BERI_RENTALS_LIVE_FIXTURE']).resolve()
if (os.environ.get('BERI_LIVE_ISOLATED') != '1' or not settings.DEBUG
        or database['ENGINE'] != 'django.db.backends.postgresql'
        or not database['NAME'].startswith('beri_s3p6_')
        or database['HOST'] not in ('localhost', '127.0.0.1')
        or manifest_path.is_relative_to(Path.cwd().parent)):
    raise RuntimeError('Only a private local S3-P6 synthetic environment is allowed.')
fixture = json.loads(manifest_path.read_text(encoding='utf-8'))
rental = Rental.objects.get(pk=fixture['rentals']['active']['id'], status='completed',
    reservation__customer_account__phone=fixture['users']['customer'])
with override_settings(PAYMENT_TEST_SCENARIO='failed'):
    create_payment_attempt(rental_id=rental.pk, idempotency_key='s3p6-live-return-initial')
print('Recorded the synthetic initial decline through the existing trusted service.')
