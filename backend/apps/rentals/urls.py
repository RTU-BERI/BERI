from django.urls import path
from .customer_reads import CustomerRentalViewSet
from .views import (
    EmployeeRentalDetailView, EmployeeRentalListView, InspectionReplacementView,
    PreIssueInspectionView, RentalReturnView, RentalStartView,
)

urlpatterns = [
    path("rentals/", CustomerRentalViewSet.as_view({"get": "list"}), name="customer-rental-list"),
    path("rentals/<uuid:pk>/", CustomerRentalViewSet.as_view({"get": "retrieve"}), name="customer-rental-detail"),
    path("employee/rentals/", EmployeeRentalListView.as_view(), name="employee-rental-list"),
    path("employee/rentals/<uuid:pk>/", EmployeeRentalDetailView.as_view(), name="employee-rental-detail"),
    path("employee/rentals/<uuid:pk>/return/", RentalReturnView.as_view(), name="rental-return"),
    path("employee/reservations/<uuid:pk>/issue/", RentalStartView.as_view(), name="rental-start"),
    path("employee/reservations/<uuid:pk>/inspections/", PreIssueInspectionView.as_view(), name="pre-issue-inspections"),
    path("employee/reservations/<uuid:pk>/replace/", InspectionReplacementView.as_view(), name="inspection-replacement"),
]
