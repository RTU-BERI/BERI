from django.db import DatabaseError
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsClient
from .errors import IntegrationError
from . import services


class IntegrationView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsClient]
    http_method_names = ["get", "head", "options"]

    def handle_exception(self, exc):
        if isinstance(exc, DatabaseError):
            exc = IntegrationError("upstream_unavailable")
        if isinstance(exc, IntegrationError):
            return Response({"code": exc.code, "detail": exc.detail}, status=exc.status)
        response = super().handle_exception(exc)
        # Sanitize DRF authentication/permission/method errors to the same shape.
        code = "permission_denied" if response.status_code == 403 else "invalid_input"
        response.data = {"code": code, "detail": "Доступ запрещён." if response.status_code == 403 else "Недопустимый запрос."}
        return response

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def parameter(self, request, name, *, required=True):
        if set(request.query_params) - {name} or len(request.query_params.getlist(name)) > 1:
            raise IntegrationError("invalid_input")
        value = request.query_params.get(name)
        if required and value is None:
            raise IntegrationError("invalid_input")
        return value


class OrganizationsView(IntegrationView):
    def get(self, request):
        result = services.search_organizations(customer_id=request.user.pk, inn=self.parameter(request, "inn"))
        return Response({"organizations": result})


class AddressesView(IntegrationView):
    def get(self, request):
        result = services.suggest_addresses(customer_id=request.user.pk, query=self.parameter(request, "query"))
        return Response({"suggestions": result})


class ExchangeRatesView(IntegrationView):
    def get(self, request):
        return Response(services.get_exchange_rates(amount=self.parameter(request, "amount", required=False)))
