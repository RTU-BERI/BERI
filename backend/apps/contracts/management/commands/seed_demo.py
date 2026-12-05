"""Explicit, resumable demo-only seeding; never clears or resets existing data."""
import json
from django.core.management.base import BaseCommand
from apps.contracts.demo_seed import DemoSeed, require_demo, seed_lock


class Command(BaseCommand):
    help = 'Prepare academic demo using business services (DEBUG/test/isolated PG only).'

    def add_arguments(self, parser):
        parser.add_argument('--confirm-demo', action='store_true')
        parser.add_argument('--check', action='store_true', help='Read-only readiness report.')
        parser.add_argument('--refresh-scenarios', action='store_true', help='Create fresh eligible scenarios after predecessors expired/completed; retain history.')
        parser.add_argument('--json', action='store_true', help='Safe machine-readable report; no passwords/tokens.')

    def handle(self, *args, **options):
        require_demo(confirmed=options['confirm_demo'], read_only=options['check'])
        with seed_lock():
            demo = DemoSeed(self.stdout, refresh=options['refresh_scenarios'])
            result = demo.summary() if options['check'] else demo.run()
            self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
