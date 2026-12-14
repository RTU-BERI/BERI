from rest_framework import serializers

from apps.payments.serializers import DebtSerializer, SettlementPaymentSerializer
from apps.payments.views import FinancialHistory
from .models import Rental


class CustomerRentalSerializer(serializers.ModelSerializer):
    product_id = serializers.IntegerField(source="product_item.product_id", read_only=True)
    pickup_point_id = serializers.IntegerField(source="reservation.pickup_point_id", read_only=True)
    payments = serializers.SerializerMethodField()

    def get_payments(self, rental):
        return SettlementPaymentSerializer(rental.payments.order_by("created_at", "pk"), many=True).data

    debt = DebtSerializer(read_only=True, allow_null=True)

    class Meta:
        model = Rental
        fields = ("id", "reservation_id", "product_id", "pickup_point_id", "status",
                  "started_at", "ended_at", "hourly_rate_applied", "final_amount", "payments", "debt")
        read_only_fields = fields


class CustomerRentalViewSet(FinancialHistory):
    queryset = Rental.objects.select_related("reservation", "product_item", "debt").order_by("-started_at", "pk")
    owner_lookup = "reservation__customer_account_id"
    serializer_class = CustomerRentalSerializer
