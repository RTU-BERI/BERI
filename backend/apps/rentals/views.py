"""Session/CSRF-protected employee rental operations scoped to their pickup point."""

from django.core.exceptions import ValidationError as DomainValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.generics import GenericAPIView
from rest_framework.parsers import JSONParser
from rest_framework.response import Response

from apps.accounts.permissions import CanPerformPhysicalOperation, EmployeePickupPointQuerysetMixin
from apps.catalog.models import ProductComponent
from apps.reservations.models import Reservation, ReservationItemAssignment
from apps.reservations.services import ReservationConflict
from .issuance import ISSUE_PERMISSIONS, start_rental
from .models import Inspection, Rental
from .returns import RETURN_PERMISSIONS, complete_return, returned_item_status
from .serializers import (EmployeeRentalSummarySerializer, InspectionInputSerializer, InspectionSerializer, ReplacementInputSerializer,
                          RentalReturnSerializer, RentalSerializer, RentalStartInputSerializer,
                          ReturnInspectionInputSerializer)
from .services import INSPECT_PERMISSIONS, REPLACE_PERMISSIONS, record_pre_issue, replace_after_inspection


class PreIssueInspectionView(EmployeePickupPointQuerysetMixin, GenericAPIView):
    queryset = Reservation.objects.all()
    pickup_point_lookup = "pickup_point_id"
    permission_classes = (CanPerformPhysicalOperation,)
    serializer_class = InspectionInputSerializer

    @property
    def required_permissions(self):
        return ("rentals.view_inspection",) if self.request.method in ("GET", "HEAD", "OPTIONS") else INSPECT_PERMISSIONS

    def get_physical_pickup_point_id(self):
        return get_object_or_404(self.get_queryset(), pk=self.kwargs["pk"]).pickup_point_id

    def get(self, request, pk):
        # The UI needs the current assignment ID before its first inspection.
        # Only a reservation lock is taken by this read; no item/parent locks
        # follow it, so this does not invert the write-service lock order.
        with transaction.atomic():
            reservation = get_object_or_404(self.get_queryset().select_for_update(), pk=pk)
            assignment = ReservationItemAssignment.objects.filter(
                reservation=reservation, released_at__isnull=True).first()
            rows = Inspection.objects.filter(reservation=reservation).prefetch_related(
                "problems").order_by("inspected_at", "pk")
            return Response({
                "reservation_id": str(reservation.pk),
                "reservation_status": reservation.status,
                "initial_product_item_id": reservation.initial_product_item_id,
                "assigned_product_item_id": reservation.assigned_product_item_id,
                "expires_at": reservation.expires_at.isoformat(),
                "expected_assignment_id": assignment.pk if assignment else None,
                "inspections": InspectionSerializer(rows, many=True).data,
            })

    def perform(self, request, operation):
        reservation = self.get_object()
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            inspection, reservation, assignment = operation(
                actor_account_id=request.user.pk, reservation_id=reservation.pk, **data.validated_data)
        except DomainValidationError as error:
            raise serializers.ValidationError(
                error.message_dict if hasattr(error, "message_dict") else error.messages) from error
        except ReservationConflict as error:
            return Response({"detail": str(error)}, status=409)
        return Response({
            "inspection": InspectionSerializer(inspection).data,
            "reservation_id": str(reservation.pk), "reservation_status": reservation.status,
            "initial_product_item_id": reservation.initial_product_item_id,
            "assigned_product_item_id": reservation.assigned_product_item_id,
            "assignment_id": assignment.pk, "sequence_no": assignment.sequence_no,
        })

    def post(self, request, pk):
        return self.perform(request, record_pre_issue)


class InspectionReplacementView(PreIssueInspectionView):
    serializer_class = ReplacementInputSerializer
    http_method_names = ("post", "options")

    @property
    def required_permissions(self):
        return REPLACE_PERMISSIONS

    def post(self, request, pk):
        return self.perform(request, replace_after_inspection)


# Подтверждает выдачу через существующую проверку сотрудника и scope его ПВ.
class RentalStartView(EmployeePickupPointQuerysetMixin, GenericAPIView):
    queryset = Reservation.objects.all()
    pickup_point_lookup = "pickup_point_id"
    permission_classes = (CanPerformPhysicalOperation,)
    required_permissions = ISSUE_PERMISSIONS
    serializer_class = RentalStartInputSerializer
    http_method_names = ("post", "options")

    # Определяет ПВ из сохранённой брони, не из утверждений клиента.
    def get_physical_pickup_point_id(self):
        return get_object_or_404(self.get_queryset(), pk=self.kwargs["pk"]).pickup_point_id

    # Передаёт проверенный запрос сервису и различает новую выдачу и повтор.
    def post(self, request, pk):
        reservation = self.get_object()
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            rental, created = start_rental(actor_account_id=request.user.pk,
                reservation_id=reservation.pk, **data.validated_data)
        except DomainValidationError as error:
            raise serializers.ValidationError(
                error.message_dict if hasattr(error, "message_dict") else error.messages) from error
        except ReservationConflict as error:
            return Response({"detail": str(error)}, status=409)
        return Response(RentalSerializer(rental).data, status=201 if created else 200)


class RentalReturnView(EmployeePickupPointQuerysetMixin, GenericAPIView):
    queryset = Rental.objects.select_related("reservation")
    pickup_point_lookup = "reservation__pickup_point_id"
    permission_classes = (CanPerformPhysicalOperation,)
    required_permissions = RETURN_PERMISSIONS
    serializer_class = ReturnInspectionInputSerializer
    parser_classes = (JSONParser,)
    http_method_names = ("post", "options")

    def get_physical_pickup_point_id(self):
        rental = get_object_or_404(self.get_queryset(), pk=self.kwargs["pk"])
        return rental.reservation.pickup_point_id

    def post(self, request, pk):
        rental = self.get_object()
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            rental, inspection, created = complete_return(
                actor_account_id=request.user.pk, rental_id=rental.pk, **data.validated_data,
            )
        except DomainValidationError as error:
            raise serializers.ValidationError(
                error.message_dict if hasattr(error, "message_dict") else error.messages,
            ) from error
        except ReservationConflict as error:
            return Response({"detail": str(error)}, status=409)
        return Response({
            **RentalReturnSerializer(rental).data,
            "item_status": returned_item_status(inspection),
            "inspection": InspectionSerializer(inspection).data,
        }, status=201 if created else 200)


class EmployeeRentalListView(EmployeePickupPointQuerysetMixin, GenericAPIView):
    queryset = Rental.objects.select_related("reservation", "product_item__product")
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
            saved = RentalReturnSerializer(rental).data
            if rental.status == Rental.Status.COMPLETED:
                inspection = Inspection.objects.filter(
                    rental=rental, inspection_type=Inspection.Type.RETURN,
                ).prefetch_related("problems").first()
                if inspection is None:
                    return Response({"detail": "Сохранённый осмотр возврата не найден."}, status=409)
                result = {
                    **saved,
                    "inspection": InspectionSerializer(inspection).data,
                    "item_status": returned_item_status(inspection),
                }
            components = ProductComponent.objects.filter(
                product_id=rental.product_item.product_id,
            ).order_by("pk").values("id", "name", "quantity")
            return Response({
                **self.get_serializer(rental).data,
                "ended_at": saved["ended_at"],
                "final_amount": saved["final_amount"],
                "components": list(components),
                "return_result": result,
            })
