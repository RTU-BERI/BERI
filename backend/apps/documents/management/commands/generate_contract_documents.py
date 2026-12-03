"""Run once manually or every 60 seconds; never retry a financial charge."""
from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError
from apps.contract_payments.models import ContractPayment
from apps.documents.errors import DocumentError
from apps.documents.events import expected_types
from apps.documents.generation import generate_document


class Command(BaseCommand):
    help = "Generate missing private PDFs for committed successful contract payments."

    def add_arguments(self, parser):
        parser.add_argument("--payment-id", type=str, help="Restrict to a saved payment UUID.")
        parser.add_argument("--repair-files", action="store_true", help="Restore registered files only if regenerated SHA-256 matches.")

    def handle(self, *args, **options):
        payments = ContractPayment.objects.filter(status="succeeded").select_related("extension").order_by("created_at", "id")
        if options["payment_id"]:
            try:
                payments = payments.filter(pk=options["payment_id"])
            except (ValueError, ValidationError):
                raise CommandError("invalid_payment_id") from None
        created = existing = busy = errors = 0
        for payment in payments.iterator(chunk_size=100):
            kinds = expected_types(payment)
            if not kinds:
                errors += 1
                self.stderr.write(f"payment={payment.pk} code=invalid_event")
            for kind in kinds:
                try:
                    _, new = generate_document(payment_id=payment.pk, document_type=kind, repair_files=options["repair_files"])
                    created += int(new)
                    existing += int(not new)
                except DocumentError as exc:
                    if exc.code == "event_busy":
                        busy += 1
                    else:
                        errors += 1
                        self.stderr.write(f"payment={payment.pk} type={kind} code={exc.code}")
                except Exception:
                    # Isolate unexpected renderer errors too; never log raw PII,
                    # adapter information, paths or exceptions. Exit nonzero below.
                    errors += 1
                    self.stderr.write(f"payment={payment.pk} type={kind} code=generation_failed")
        self.stdout.write(f"created={created} existing={existing} busy={busy} errors={errors}")
        if errors:
            raise CommandError("document_generation_incomplete")
