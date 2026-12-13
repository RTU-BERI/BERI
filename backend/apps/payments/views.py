"""Owned customer debts; trusted payment results have no public write endpoint."""

from django.db.models import OuterRef, Subquery
from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.viewsets import ReadOnlyModelViewSet

from apps.accounts.permissions import ClientOwnedQuerysetMixin, IsClientOwner
from .models import Debt, Payment, PaymentMethod
from .serializers import DebtSerializer, DebtSettlementSerializer, SettlementPaymentSerializer, PaymentMethodSerializer
from .services import PaymentServiceError, settle_debt


class DebtViewSet(ClientOwnedQuerysetMixin, ReadOnlyModelViewSet):
    queryset = Debt.objects.annotate(payment_status=Subquery(
        Payment.objects.filter(rental_id=OuterRef("rental_id"))
        .order_by("-created_at", "-pk").values("status")[:1],
    )).order_by("-created_at", "pk")
    serializer_class = DebtSerializer
    permission_classes = (IsClientOwner,)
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
        except PaymentServiceError:
            return Response({"detail": "Оплата не выполнена либо уже обрабатывается. Проверьте состояние долга."}, status=409)
        except (RuntimeError, TimeoutError):
            # The attempt remains pending; don't expose adapter internals or retry.
            return Response({"detail": "Результат оплаты неизвестен. Обновите состояние долга."}, status=503)
        # One SQL snapshot: a concurrently finalized retry must not report a
        # paid debt together with its stale in-memory pending Payment.
        payment = get_object_or_404(
            Payment.objects.filter(rental__debt__in=self.get_queryset())
            .select_related("rental__debt").annotate(latest_status=Subquery(
                Payment.objects.filter(rental_id=OuterRef("rental_id"))
                .order_by("-created_at", "-pk").values("status")[:1],
            )), pk=payment.pk,
        )
        current = payment.rental.debt
        current.payment_status = payment.latest_status
        return Response({
            "debt": DebtSerializer(current).data,
            "payment": SettlementPaymentSerializer(payment).data,
        }, status=202 if payment.status == Payment.Status.PENDING else 200)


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
        from .services import manage_payment_method
        if not isinstance(request.data, dict) or request.data:
            return Response({"detail": "Тело запроса должно быть пустым объектом."}, status=400)
        try:
            method = manage_payment_method(customer_account_id=request.user.pk,
                                           action=action, method_id=method_id)
        except PaymentServiceError:
            return Response({"detail": "Средство нельзя изменить: проверьте аренды и долги."}, status=409)
        return Response(self.get_serializer(method).data, status=201 if action == "create" else 200)
