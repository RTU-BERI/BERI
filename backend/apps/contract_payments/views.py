from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import DatabaseError
from rest_framework.authentication import SessionAuthentication
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsClient
from apps.contracts.services import ContractError

from . import services
from .serializers import (
    ExtensionInputSerializer, ExtensionQuoteSerializer, ExtensionSerializer,
    PaymentInputSerializer, PaymentSerializer,
)


ERRORS = {
    "invalid_input": (400, "Проверьте переданные данные."),
    "permission_denied": (403, "Доступ запрещён."),
    "not_found": (404, "Договор не найден."),
    "conflict": (409, "Операция конфликтует с сохранённым состоянием."),
    "stale_quote": (409, "Срок договора изменился. Получите актуальные условия продления."),
    "payment_pending": (409, "Дождитесь результата текущей оплаты."),
    "invalid_state": (409, "Операция недоступна в текущем состоянии."),
    "idempotency_conflict": (409, "Ключ уже использован для другого запроса."),
    "no_availability": (409, "Нет доступного экземпляра."),
    "upstream_unavailable": (503, "Операция временно недоступна. Проверьте историю платежей."),
}


class PaymentView(APIView):
    authentication_classes = (SessionAuthentication,)
    permission_classes = (IsClient,)
    parser_classes = (JSONParser,)

    def handle_exception(self, exc):
        if isinstance(exc, (services.ContractPaymentError, ContractError)):
            code = exc.code if exc.code in ERRORS else "upstream_unavailable"
        elif isinstance(exc, ValidationError):
            code = "conflict"
        elif isinstance(exc, DatabaseError):
            code = "conflict" if getattr(exc.__cause__, "sqlstate", None) in {"40P01", "55P03", "23505"} else "upstream_unavailable"
        else:
            response = super().handle_exception(exc)
            code = "permission_denied" if response.status_code == 403 else "invalid_input"
            response.data = {"code": code, "detail": ERRORS[code][1]}
            return response
        status, detail = ERRORS[code]
        return Response({"code": code, "detail": detail}, status=status)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def contract_id(self, pk):
        try:
            return UUID(pk)
        except ValueError:
            raise services.ContractPaymentError("invalid_input", "Нужен UUID договора.") from None

    def payment_response(self, payment):
        return Response(PaymentSerializer(payment).data, status=202 if payment.status == "pending" else 200)


class ContractPayView(PaymentView):
    def post(self, request, pk):
        data = PaymentInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return self.payment_response(services.pay_contract(customer_id=request.user.pk,
            contract_id=self.contract_id(pk), **data.validated_data))


class ExtensionQuoteView(PaymentView):
    def get(self, request, pk):
        quote = services.quote_extension(customer_id=request.user.pk, contract_id=self.contract_id(pk))
        return Response(ExtensionQuoteSerializer(quote).data)


class ContractExtensionsView(PaymentView):
    def get(self, request, pk):
        rows = services.list_contract_extensions(customer_id=request.user.pk, contract_id=self.contract_id(pk))
        return Response(ExtensionSerializer(rows, many=True).data)

    def post(self, request, pk):
        data = ExtensionInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return self.payment_response(services.extend_contract(customer_id=request.user.pk,
            contract_id=self.contract_id(pk), **data.validated_data))


class ContractPaymentsView(PaymentView):
    def get(self, request, pk):
        rows = services.list_contract_payments(customer_id=request.user.pk, contract_id=self.contract_id(pk))
        return Response(PaymentSerializer(rows, many=True).data)
