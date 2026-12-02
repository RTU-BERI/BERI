from django.db import IntegrityError, OperationalError
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables
from rest_framework.authentication import SessionAuthentication
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsClient

from . import services
from .serializers import ContractInputSerializer, ContractSerializer, CreateContractSerializer, QuoteInputSerializer


ERRORS = {
    "invalid_input": (400, "Проверьте переданные данные."),
    "permission_denied": (403, "Доступ запрещён."),
    "not_found": (404, "Запрошенный объект не найден."),
    "conflict": (409, "Операция конфликтует с текущим состоянием. Обновите данные."),
    "stale_quote": (409, "Цена изменилась. Рассчитайте стоимость снова."),
    "payment_pending": (409, "Дождитесь результата оплаты."),
    "invalid_state": (409, "Операция недоступна в текущем состоянии."),
    "idempotency_conflict": (409, "Ключ уже использован для другого запроса."),
    "no_availability": (409, "В пункте выдачи нет свободного экземпляра."),
    "upstream_unavailable": (503, "Операция временно недоступна."),
}


class ContractView(APIView):
    authentication_classes = (SessionAuthentication,)
    permission_classes = (IsClient,)
    parser_classes = (JSONParser,)

    def handle_exception(self, exc):
        if isinstance(exc, services.ContractError):
            status, detail = ERRORS[exc.code]
            return Response({"code": exc.code, "detail": detail}, status=status)
        if isinstance(exc, (IntegrityError, OperationalError)):
            code = "conflict" if getattr(exc.__cause__, "sqlstate", None) in {"40P01", "55P03", "23505"} else "upstream_unavailable"
            status, detail = ERRORS[code]
            return Response({"code": code, "detail": detail}, status=status)
        response = super().handle_exception(exc)
        code = "permission_denied" if response.status_code == 403 else "invalid_input"
        response.data = {"code": code, "detail": ERRORS[code][1]}
        return response

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response


class ContractQuoteView(ContractView):
    def post(self, request):
        serializer = QuoteInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(services.quote_contract(**serializer.validated_data))


class ContractListCreateView(ContractView):
    def get(self, request):
        rows = services.list_contracts(customer_id=request.user.pk)
        return Response(ContractSerializer(rows, many=True, context={"now": timezone.now()}).data)

    @sensitive_variables("request", "serializer", "contract")
    def post(self, request):
        serializer = CreateContractSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        contract, created = services.create_contract(customer_id=request.user.pk, **serializer.validated_data)
        return Response(ContractSerializer(contract, context={"now": timezone.now()}).data, status=201 if created else 200)


class ContractDetailView(ContractView):
    def get(self, request, pk):
        contract = services.get_contract(customer_id=request.user.pk, contract_id=pk)
        return Response(ContractSerializer(contract, context={"now": timezone.now()}).data)


class ContractCancelView(ContractView):
    def post(self, request, pk):
        serializer = ContractInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        contract = services.cancel_contract(customer_id=request.user.pk, contract_id=pk)
        return Response(ContractSerializer(contract, context={"now": timezone.now()}).data)
