"""Read-only rental context for the employee return screen."""

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.accounts.permissions import CanPerformPhysicalOperation, EmployeePickupPointQuerysetMixin
from apps.catalog.models import ProductComponent
from apps.contracts.serializers import employee_contract_fields
from .models import Inspection, Rental
from .returns import returned_item_status
from .serializers import InspectionSerializer, RentalReturnSerializer


class EmployeeRentalSummarySerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product_item.product.name", read_only=True)
    pickup_point_id = serializers.IntegerField(source="reservation.pickup_point_id", read_only=True)

    class Meta:
        model = Rental
        fields = ("id", "product_item_id", "product_name", "pickup_point_id", "status", "started_at")
        read_only_fields = fields

    def to_representation(self, rental):
        return {**super().to_representation(rental), **employee_contract_fields(rental)}


class EmployeeRentalListView(EmployeePickupPointQuerysetMixin, GenericAPIView):
    queryset = Rental.objects.select_related("reservation", "product_item__product", "contract")
    pickup_point_lookup = "reservation__pickup_point_id"
    permission_classes = (CanPerformPhysicalOperation,)
    required_permissions = ("rentals.view_rental",)
    serializer_class = EmployeeRentalSummarySerializer
    http_method_names = ("get", "head", "options")

    def get(self, request):
        rentals = self.get_queryset().filter(status=Rental.Status.ACTIVE).order_by("-started_at", "pk")
        return Response(self.get_serializer(rentals, many=True).data)


class EmployeeRentalDetailView(EmployeeRentalListView):
    required_permissions = ("rentals.view_rental", "rentals.view_inspection")

    def get(self, request, pk):
        # Lock only Rental so status and its saved inspection come from the same
        # completed transaction. No Product/Item/Reservation locks follow this
        # read, preserving the existing write services' lock order.
        with transaction.atomic():
            rental = get_object_or_404(self.get_queryset().select_for_update(of=("self",)), pk=pk)
            self.check_object_permissions(request, rental)
            result = None
            if rental.status == Rental.Status.COMPLETED:
                inspection = Inspection.objects.filter(
                    rental=rental, inspection_type=Inspection.Type.RETURN,
                ).prefetch_related("problems").first()
                if inspection is None:
                    return Response({"detail": "Сохранённый осмотр возврата не найден."}, status=409)
                result = {
                    **RentalReturnSerializer(rental).data,
                    **employee_contract_fields(rental),
                    "inspection": InspectionSerializer(inspection).data,
                    "item_status": returned_item_status(inspection),
                }
            components = ProductComponent.objects.filter(
                product_id=rental.product_item.product_id,
            ).order_by("pk").values("id", "name", "quantity")
            saved = RentalReturnSerializer(rental).data
            return Response({
                **self.get_serializer(rental).data,
                "ended_at": saved["ended_at"],
                "final_amount": saved["final_amount"],
                "components": list(components),
                "return_result": result,
            })
