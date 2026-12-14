from django.db import IntegrityError, transaction
from apps.accounts.models import Account
from rest_framework.response import Response
from rest_framework.viewsets import ReadOnlyModelViewSet

from apps.accounts.permissions import ClientOwnedQuerysetMixin, IsClientOwner
from .models import Debt, PaymentMethod
from .serializers import DebtSerializer, DebtSettlementSerializer, SettlementPaymentSerializer, PaymentMethodSerializer
from .services import PaymentServiceError, manage_payment_method, settle_debt


class FinancialHistory(ClientOwnedQuerysetMixin, ReadOnlyModelViewSet):
    """Читаем несколько таблиц под той же блокировкой клиента, что и при оплате."""
    permission_classes = (IsClientOwner,)

    @transaction.atomic
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        Account.objects.select_for_update(no_key=True).get(pk=self.request.user.pk)
        return super().get_queryset()


class DebtViewSet(FinancialHistory):
    queryset = Debt.objects.order_by("-created_at", "pk")
    serializer_class = DebtSerializer
    owner_lookup = "rental__reservation__customer_account_id"

    def settle(self, request, pk=None):
        debt = self.get_object()
        data = DebtSettlementSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            payment = settle_debt(
                customer_account_id=request.user.pk, debt_id=debt.pk,
                **data.validated_data,
            )
        except (PaymentServiceError, IntegrityError):
            return Response({"detail": "Проверьте ключ и состояние долга."}, status=409)
        debt.refresh_from_db()
        return Response({
            "debt": DebtSerializer(debt).data,
            "payment": SettlementPaymentSerializer(payment).data,
        }, status=202 if payment.status == "pending" else 200)


class PaymentMethodViewSet(ClientOwnedQuerysetMixin, ReadOnlyModelViewSet):
    queryset = PaymentMethod.objects.order_by("-created_at", "pk")
    serializer_class = PaymentMethodSerializer
    permission_classes = (IsClientOwner,)
    owner_lookup = "customer_account_id"

    def create(self, request):
        return self._write(request, "create")

    def set_default(self, request, pk=None):
        return self._write(request, "default", self.get_object().pk)

    def deactivate(self, request, pk=None):
        return self._write(request, "deactivate", self.get_object().pk)

    def _write(self, request, action, method_id=None):
        if not isinstance(request.data, dict) or request.data:
            return Response({"detail": "Тело запроса должно быть пустым объектом."}, status=400)
        try:
            method = manage_payment_method(customer_account_id=request.user.pk,
                                           action=action, method_id=method_id)
        except PaymentServiceError:
            return Response({"detail": "Средство нельзя изменить: проверьте аренды и долги."}, status=409)
        return Response(self.get_serializer(method).data, status=201 if action == "create" else 200)
