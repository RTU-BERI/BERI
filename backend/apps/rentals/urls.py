from django.urls import path
from .views import InspectionReplacementView, PreIssueInspectionView, RentalReturnView, RentalStartView

urlpatterns = [
    path("employee/rentals/<uuid:pk>/return/", RentalReturnView.as_view(), name="rental-return"),
    path("employee/reservations/<uuid:pk>/issue/", RentalStartView.as_view(), name="rental-start"),
    path("employee/reservations/<uuid:pk>/inspections/", PreIssueInspectionView.as_view(), name="pre-issue-inspections"),
    path("employee/reservations/<uuid:pk>/replace/", InspectionReplacementView.as_view(), name="inspection-replacement"),
]
