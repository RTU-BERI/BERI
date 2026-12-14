"""Client debt fields; no provider identifiers or partial-payment input."""

from rest_framework import serializers
from .models import Debt, Payment, PaymentMethod


class DebtSerializer(serializers.ModelSerializer):
    payment_status = serializers.SerializerMethodField()

    def get_payment_status(self, debt):
        latest = debt.rental.payments.order_by("-created_at", "-pk").first()
        return latest.status if latest else None

    class Meta:
        model = Debt
        fields = ("id", "rental_id", "amount", "status", "created_at", "settled_at", "payment_status")
        read_only_fields = fields


class DebtSettlementSerializer(serializers.Serializer):
    idempotency_key = serializers.CharField(max_length=255, trim_whitespace=False)

    def to_internal_value(self, data):
        if isinstance(data, dict) and set(data) - {"idempotency_key"}:
            raise serializers.ValidationError({"non_field_errors": ["Допустим только ключ идемпотентности."]})
        return super().to_internal_value(data)

    def validate_idempotency_key(self, value):
        if not value.strip():
            raise serializers.ValidationError("Укажите непустой ключ идемпотентности.")
        return value


class SettlementPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ("id", "amount", "status", "created_at", "resolved_at")
        read_only_fields = fields


class PaymentMethodSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentMethod
        fields = ("id", "brand", "last4", "is_default", "status", "verification_status", "created_at")
        read_only_fields = fields
