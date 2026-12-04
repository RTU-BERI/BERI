"""Owned customer rentals. Each financial history is read in one SQL snapshot."""

from django.contrib.postgres.aggregates import JSONBAgg
from django.db.models import CharField, F, OuterRef, Subquery
from django.db.models.functions import Cast, JSONObject
from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.accounts.permissions import ClientOwnedQuerysetMixin, IsClientOwner
from apps.payments.models import Debt, Payment
from .models import Rental


def customer_rentals():
    # Correlated JSON subqueries keep Rental, Payment and Debt in the same
    # PostgreSQL statement snapshot without taking physical/financial write locks.
    payments = Payment.objects.filter(rental_id=OuterRef("pk")).values("rental_id").annotate(
        rows=JSONBAgg(JSONObject(
            id=Cast("id", CharField()), amount=Cast("amount", CharField()),
            status=F("status"), created_at=F("created_at"), resolved_at=F("resolved_at"),
        ), order_by=("created_at", "pk")),
    ).values("rows")
    latest = Payment.objects.filter(rental_id=OuterRef("rental_id")).order_by("-created_at", "-pk").values("status")[:1]
    debts = Debt.objects.filter(rental_id=OuterRef("pk")).annotate(latest_status=Subquery(latest)).annotate(
        row=JSONObject(
            id=Cast("id", CharField()), rental_id=Cast("rental_id", CharField()),
            amount=Cast("amount", CharField()), status=F("status"), created_at=F("created_at"),
            settled_at=F("settled_at"), payment_status=F("latest_status"),
        ),
    ).values("row")[:1]
    return Rental.objects.select_related("reservation", "product_item", "contract").annotate(
        payment_rows=Subquery(payments), debt_row=Subquery(debts),
    ).order_by("-started_at", "pk")


class CustomerRentalSerializer(serializers.ModelSerializer):
    contract_id = serializers.UUIDField(source="contract.id", read_only=True, allow_null=True)
    product_id = serializers.IntegerField(source="product_item.product_id", read_only=True)
    pickup_point_id = serializers.IntegerField(source="reservation.pickup_point_id", read_only=True)
    payments = serializers.SerializerMethodField()
    debt = serializers.JSONField(source="debt_row", read_only=True, allow_null=True)

    class Meta:
        model = Rental
        fields = ("id", "contract_id", "reservation_id", "product_id", "pickup_point_id", "status",
                  "started_at", "ended_at", "hourly_rate_applied", "final_amount", "payments", "debt")
        read_only_fields = fields

    def get_payments(self, obj):
        return obj.payment_rows or []


class CustomerRentalListView(ClientOwnedQuerysetMixin, GenericAPIView):
    queryset = customer_rentals()
    owner_lookup = "reservation__customer_account_id"
    permission_classes = (IsClientOwner,)
    authentication_classes = (SessionAuthentication,)
    serializer_class = CustomerRentalSerializer
    http_method_names = ("get", "head", "options")

    def get(self, request):
        return Response(self.get_serializer(self.get_queryset(), many=True).data)


class CustomerRentalDetailView(CustomerRentalListView):
    def get(self, request, pk):
        return Response(self.get_serializer(self.get_object()).data)
