"""Explicit public DTOs. Financial provider details never enter responses."""
from datetime import UTC
from django.utils.dateparse import parse_datetime
from rest_framework import serializers


class StrictInputSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) - set(self.fields):
            raise serializers.ValidationError({"non_field_errors": ["Недопустимые поля запроса."]})
        return super().to_internal_value(data)


class PaymentInputSerializer(StrictInputSerializer):
    idempotency_key = serializers.UUIDField()


class ExtensionInputSerializer(PaymentInputSerializer):
    expected_current_end_at = serializers.DateTimeField()

    def validate_expected_current_end_at(self, value):
        raw = self.initial_data.get("expected_current_end_at")
        try:
            parsed = parse_datetime(raw) if isinstance(raw, str) else None
        except ValueError:
            parsed = None
        if parsed is None or parsed.tzinfo is None or "T" not in raw:
            raise serializers.ValidationError("Нужно время ISO 8601 с часовым поясом.")
        return value


def _utc(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z") if value is not None else None


class ExtensionQuoteSerializer(serializers.BaseSerializer):
    def to_representation(self, quote):
        return {
            "contract_id": str(quote["contract_id"]),
            "expected_current_end_at": _utc(quote["expected_current_end_at"]),
            "new_end_at": _utc(quote["new_end_at"]), "duration_days": quote["duration_days"],
            "amount": format(quote["amount"], ".2f"), "currency": quote["currency"],
        }


class ExtensionSerializer(serializers.BaseSerializer):
    def to_representation(self, extension):
        return {
            "id": str(extension.pk), "contract_id": str(extension.contract_id),
            "old_end_at": _utc(extension.old_end_at), "new_end_at": _utc(extension.proposed_end_at),
            "duration_days": extension.duration_days, "amount": format(extension.amount, ".2f"),
            "currency": "RUB", "status": extension.status, "created_at": _utc(extension.created_at),
            "resolved_at": _utc(extension.resolved_at), "applied_at": _utc(extension.applied_at),
        }


class PaymentSerializer(serializers.BaseSerializer):
    def to_representation(self, payment):
        return {
            "id": str(payment.pk), "contract_id": str(payment.contract_id),
            "extension_id": str(payment.extension_id) if payment.extension_id else None,
            "purpose": payment.purpose, "amount": format(payment.amount, ".2f"),
            "currency": payment.currency, "status": payment.status,
            "created_at": _utc(payment.created_at), "resolved_at": _utc(payment.resolved_at),
            "extension": ExtensionSerializer(payment.extension).data if payment.extension_id else None,
            "contract_status": payment.contract.status, "current_end_at": _utc(payment.contract.current_end_at),
        }
