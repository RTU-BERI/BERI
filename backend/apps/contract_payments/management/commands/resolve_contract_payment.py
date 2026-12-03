"""Explicit administrator attestation of a synthetic demo outcome only."""
from uuid import UUID
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError
from apps.contracts.services import ContractError
from apps.payments.adapters import PaymentResult
from apps.contract_payments.models import ContractPayment
from apps.contract_payments.services import (
    ContractPaymentError, record_contract_payment_result, synthetic_external_id,
)


class Command(BaseCommand):
    help = "Resolve an existing synthetic sandbox payment; never charges."

    def add_arguments(self, parser):
        parser.add_argument("--payment-id", type=UUID, required=True)
        parser.add_argument("--result", choices=("succeeded", "failed"), required=True)
        parser.add_argument("--synthetic-evidence", required=True)
        parser.add_argument("--confirm-synthetic-result", action="store_true")

    def handle(self, *args, **options):
        if not settings.DEBUG or settings.PAYMENT_ADAPTER != "test":
            raise CommandError("Разрешено только в DEBUG с явно включённым test adapter.")
        if not options["confirm_synthetic_result"]:
            raise CommandError("Требуется явное подтверждение администратором синтетического результата.")
        payment = ContractPayment.objects.filter(pk=options["payment_id"]).first()
        if payment is None:
            raise CommandError("Операция не найдена.")
        evidence = options["synthetic_evidence"]
        if evidence != synthetic_external_id(payment):
            raise CommandError("Synthetic evidence не соответствует исходной операции.")
        result = PaymentResult(status=options["result"], external_id=evidence,
            failure_code="test_declined" if options["result"] == "failed" else None)
        try:
            payment = record_contract_payment_result(payment_id=payment.pk, result=result)
        except (ContractPaymentError, ContractError, DatabaseError):
            raise CommandError("Результат не сохранён: проверьте состояние исходной операции.") from None
        self.stdout.write(self.style.SUCCESS(f"{payment.pk}: {payment.status}"))
