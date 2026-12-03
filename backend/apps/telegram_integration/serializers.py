from rest_framework import serializers
from apps.contracts.serializers import ContractInputSerializer


class EmptyInput(ContractInputSerializer):
    pass


class IdentityInput(ContractInputSerializer):
    telegram_user_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    chat_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)


class ConsumeInput(IdentityInput):
    token = serializers.RegexField(
        r"^[A-Za-z0-9_-]{43}$", min_length=43, max_length=43, trim_whitespace=False
    )


class ContractInput(IdentityInput):
    contract_id = serializers.UUIDField()


class ActionInput(IdentityInput):
    action_id = serializers.UUIDField()


class DocumentInput(IdentityInput):
    document_id = serializers.UUIDField()


class ClaimInput(ContractInputSerializer):
    limit = serializers.IntegerField(default=20, min_value=1, max_value=100)


class ResultInput(ContractInputSerializer):
    status = serializers.ChoiceField(choices=("sent", "failed", "unknown"))
    telegram_message_id = serializers.IntegerField(
        required=False, min_value=1, max_value=2**63 - 1
    )
    error_code = serializers.CharField(
        required=False, default="", allow_blank=True, max_length=32
    )
