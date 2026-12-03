from django.core.exceptions import ValidationError
from django.db import DatabaseError
from django.http import FileResponse
from django.views.decorators.debug import sensitive_variables
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import (
    APIException,
    AuthenticationFailed,
    NotAuthenticated,
)
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.accounts.permissions import IsClient
from apps.contracts.services import ContractError
from apps.contract_payments.services import ContractPaymentError
from apps.documents.errors import DocumentError
from .authentication import BotAuthentication
from .domain import TelegramError
from . import services, notifications, serializers as inputs

ERRORS = {
    "invalid_input": (400, "Проверьте переданные данные."),
    "unauthorized": (401, "Служебная аутентификация не пройдена."),
    "permission_denied": (403, "Доступ запрещён."),
    "not_found": (404, "Запрошенный объект не найден."),
    "conflict": (409, "Операция конфликтует с сохранённым состоянием."),
    "invalid_state": (409, "Операция недоступна или срок действия истёк."),
    "stale_quote": (409, "Условия изменились. Получите новое предложение."),
    "payment_pending": (409, "Дождитесь результата оплаты."),
    "idempotency_conflict": (409, "Параметры ранее принятой операции не совпадают."),
    "rate_limited": (429, "Слишком много запросов. Повторите позднее."),
    "upstream_unavailable": (
        503,
        "Сервис временно недоступен. Проверьте состояние операции.",
    ),
    "file_unavailable": (503, "Документ временно недоступен."),
    "method_not_allowed": (405, "Метод не поддерживается."),
}


class TelegramView(APIView):
    authentication_classes = (SessionAuthentication,)
    permission_classes = (IsClient,)
    parser_classes = (JSONParser,)

    def handle_exception(self, exc):
        if isinstance(
            exc, (TelegramError, ContractError, ContractPaymentError, DocumentError)
        ):
            code = exc.code if exc.code in ERRORS else "upstream_unavailable"
        elif isinstance(exc, APIException):
            code = {
                401: "unauthorized",
                403: "permission_denied",
                404: "not_found",
                405: "method_not_allowed",
                429: "rate_limited",
            }.get(exc.status_code, "invalid_input")
            if isinstance(
                exc, (NotAuthenticated, AuthenticationFailed)
            ) and self.authentication_classes == (SessionAuthentication,):
                code = "permission_denied"
        elif isinstance(exc, ValidationError):
            code = "invalid_input"
        else:
            code = "upstream_unavailable"
        status, detail = ERRORS[code]
        return Response({"code": code, "detail": detail}, status=status)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        if response.status_code == 429:
            response["Retry-After"] = "60"
        if response.status_code == 401:
            response["WWW-Authenticate"] = "Bearer"
        return response

    def parse(self, request, schema):
        data = schema(data=request.data)
        data.is_valid(raise_exception=True)
        return data.validated_data


class LinkTokenView(TelegramView):
    @sensitive_variables("request")
    def post(self, request):
        self.parse(request, inputs.EmptyInput)
        return Response(services.issue_link(customer_id=request.user.pk))


class BindingView(TelegramView):
    def get(self, request):
        return Response(services.binding_status(customer_id=request.user.pk))


class UnlinkView(TelegramView):
    def post(self, request):
        self.parse(request, inputs.EmptyInput)
        return Response(services.unlink(customer_id=request.user.pk))


class InternalView(TelegramView):
    authentication_classes = (BotAuthentication,)
    permission_classes = (IsAuthenticated,)
    schema = inputs.IdentityInput
    operation = None

    @sensitive_variables("request", "values", "result")
    def post(self, request, **kwargs):
        values = self.parse(request, self.schema)
        result = self.operation(**values, **kwargs)
        if self.schema is inputs.DocumentInput:
            dto, stream = result
            return FileResponse(
                stream,
                as_attachment=True,
                filename=f"{dto['number']}.pdf",
                content_type="application/pdf",
            )
        return Response(
            result,
            status=(
                202
                if isinstance(result, dict) and result.get("status") == "pending"
                else 200
            ),
        )
