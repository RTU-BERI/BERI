from django.urls import path
from .employee_reads import EmployeeRentalDetailView, EmployeeRentalListView
from .customer_reads import CustomerRentalDetailView, CustomerRentalListView
from .views import InspectionReplacementView, PreIssueInspectionView, RentalReturnView, RentalStartView

urlpatterns = [
    path("rentals/", CustomerRentalListView.as_view(), name="customer-rental-list"),
    path("rentals/<uuid:pk>/", CustomerRentalDetailView.as_view(), name="customer-rental-detail"),
    path("employee/rentals/", EmployeeRentalListView.as_view(), name="employee-rental-list"),
    path("employee/rentals/<uuid:pk>/", EmployeeRentalDetailView.as_view(), name="employee-rental-detail"),
    path("employee/rentals/<uuid:pk>/return/", RentalReturnView.as_view(), name="rental-return"),
    path("employee/reservations/<uuid:pk>/issue/", RentalStartView.as_view(), name="rental-start"),
    path("employee/reservations/<uuid:pk>/inspections/", PreIssueInspectionView.as_view(), name="pre-issue-inspections"),
    path("employee/reservations/<uuid:pk>/replace/", InspectionReplacementView.as_view(), name="inspection-replacement"),
]
