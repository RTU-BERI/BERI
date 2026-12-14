from django.urls import path

from .views import EmployeeReservationListAPIView, ReservationViewSet

urlpatterns = [
    path("reservations/", ReservationViewSet.as_view({"get": "list", "post": "create"}),
         name="reservation-list-create"),
    path("reservations/<uuid:pk>/cancel/", ReservationViewSet.as_view({"post": "cancel"}),
         name="reservation-cancel"),
    path("employee/reservations/", EmployeeReservationListAPIView.as_view(), name="employee-reservation-list"),
]
