from datetime import UTC

from django.utils import timezone
from rest_framework import serializers

from apps.reservations.models import Reservation
from apps.reservations.services import MAX_BIGINT_ID

from .domain import can_extend, can_issue, can_start_payment
from .models import RentalContract


class ContractInputSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) - set(self.fields):
            raise serializers.ValidationError({"non_field_errors": ["Недопустимые поля запроса."]})
        if any(name in data and type(data[name]) is not int for name, field in self.fields.items()
               if isinstance(field, serializers.IntegerField)):
            raise serializers.ValidationError({"non_field_errors": ["Идентификаторы и срок должны быть целыми числами."]})
        return super().to_internal_value(data)


class QuoteInputSerializer(ContractInputSerializer):
    product_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT_ID)
    pickup_point_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT_ID)
    duration_days = serializers.IntegerField(min_value=1, max_value=365)


class CreateContractSerializer(QuoteInputSerializer):
    party_type = serializers.ChoiceField(choices=RentalContract.PartyType.choices)
    party_input = serializers.DictField()
    creation_key = serializers.UUIDField()
    expected_initial_amount = serializers.DecimalField(max_digits=12, decimal_places=2)


def _utc(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class ContractSerializer(serializers.BaseSerializer):
    def to_representation(self, contract):
        now = self.context["now"]
        reservation = contract.reservation
        awaiting = can_start_payment(contract, reservation, now)
        return {
            "id": str(contract.pk), "number": contract.number, "status": contract.status,
            "product_id": contract.item_snapshot["product_id"], "pickup_point_id": reservation.pickup_point_id,
            "reservation_id": str(reservation.pk), "rental_id": str(contract.rental_id) if contract.rental_id else None,
            "original_duration_days": contract.original_duration_days,
            "planned_start_at": _utc(contract.planned_start_at), "planned_end_at": _utc(contract.planned_end_at),
            "current_end_at": _utc(contract.current_end_at), "hourly_rate_applied": format(contract.hourly_rate_applied, ".2f"),
            "initial_amount": format(contract.initial_amount, ".2f"), "total_paid_amount": format(contract.total_paid_amount, ".2f"),
            "currency": contract.currency, "party_type": contract.party_type, "party_snapshot": contract.party_snapshot,
            "lessor_snapshot": contract.lessor_snapshot, "item_snapshot": contract.item_snapshot,
            "requires_attention": contract.requires_attention, "attention_reason": contract.attention_reason,
            "pending_kind": contract.pending_kind, "can_pay": awaiting, "can_extend": can_extend(contract, now),
            "can_cancel": awaiting, "is_overdue": contract.status in (RentalContract.Status.ACTIVE, RentalContract.Status.PAID)
            and now >= contract.current_end_at, "created_at": _utc(contract.created_at),
        }


def employee_contract_fields(record):
    contract = getattr(record, "contract", None)
    if contract is None:
        return dict.fromkeys(("contract_id", "contract_status", "contract_current_end_at", "contract_can_issue",
                              "contract_requires_attention"))
    return {
        "contract_id": str(contract.pk), "contract_status": contract.status,
        "contract_current_end_at": _utc(contract.current_end_at),
        "contract_can_issue": (isinstance(record, Reservation) and record.status == Reservation.Status.ACTIVE
                               and can_issue(contract, timezone.now())),
        "contract_requires_attention": contract.requires_attention,
    }
