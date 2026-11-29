from django.urls import path
from .employee_reads import EmployeeRentalDetailView, EmployeeRentalListView
from .views import InspectionReplacementView, PreIssueInspectionView, RentalReturnView, RentalStartView

urlpatterns = [
    path("employee/rentals/", EmployeeRentalListView.as_view(), name="employee-rental-list"),
    path("employee/rentals/<uuid:pk>/", EmployeeRentalDetailView.as_view(), name="employee-rental-detail"),
    path("employee/rentals/<uuid:pk>/return/", RentalReturnView.as_view(), name="rental-return"),
    path("employee/reservations/<uuid:pk>/issue/", RentalStartView.as_view(), name="rental-start"),
    path("employee/reservations/<uuid:pk>/inspections/", PreIssueInspectionView.as_view(), name="pre-issue-inspections"),
    path("employee/reservations/<uuid:pk>/replace/", InspectionReplacementView.as_view(), name="inspection-replacement"),
]
