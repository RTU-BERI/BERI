"""Exact wire DTOs, independent of P1/P2/P3/P4."""
from rest_framework import serializers
from .models import Organization


class OrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = ("id", "inn", "kpp", "ogrn", "name", "legal_address", "fetched_at", "source")
        read_only_fields = fields
