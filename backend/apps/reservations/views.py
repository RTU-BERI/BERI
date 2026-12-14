from django.core.exceptions import ValidationError
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.viewsets import ReadOnlyModelViewSet

from apps.accounts.permissions import (
    CanPerformPhysicalOperation,
    ClientOwnedQuerysetMixin,
    EmployeePickupPointQuerysetMixin,
    IsClientOwner,
)
from .models import Reservation
from .serializers import CreateReservationSerializer, ReservationSerializer
from .services import ReservationConflict, ReservationEligibilityError, cancel_reservation, create_reservation


class ReservationConflictAPI(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "reservation_conflict"


class ReservationViewSet(ClientOwnedQuerysetMixin, ReadOnlyModelViewSet):
    queryset = Reservation.objects.select_related("initial_product_item", "customer_account").order_by("-created_at")
    serializer_class = ReservationSerializer
    permission_classes = (IsClientOwner,)
    owner_lookup = "customer_account_id"

    def create(self, request):
        serializer = CreateReservationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            reservation = create_reservation(
                customer_account_id=request.user.pk, **serializer.validated_data,
            )
        except ReservationEligibilityError as error:
            return Response({"error": {"code": error.code, "message": str(error)}}, status=409)
        except (ReservationConflict, ValidationError) as error:
            raise ReservationConflictAPI(str(error)) from error
        return Response(self.get_serializer(reservation).data, status=201)

    def cancel(self, request, pk):
        reservation = self.get_object()
        try:
            cancelled = cancel_reservation(reservation.pk)
        except (ReservationConflict, ValidationError) as error:
            raise ReservationConflictAPI(str(error)) from error
        if not cancelled:
            raise ReservationConflictAPI("Бронирование уже завершено или отменено.")
        return Response(status=204)


class EmployeeReservationListAPIView(EmployeePickupPointQuerysetMixin, ListAPIView):
    queryset = Reservation.objects.select_related(
        "initial_product_item", "assigned_product_item", "customer_account",
    ).order_by("-created_at")
    serializer_class = ReservationSerializer
    permission_classes = (CanPerformPhysicalOperation,)
    pickup_point_lookup = "pickup_point_id"
    required_permissions = ("accounts.view_employee",)
