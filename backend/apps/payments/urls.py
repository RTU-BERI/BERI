from django.urls import path
from .views import DebtViewSet

urlpatterns = [
    path("debts/", DebtViewSet.as_view({"get": "list"}), name="debt-list"),
    path("debts/<uuid:pk>/", DebtViewSet.as_view({"get": "retrieve"}), name="debt-detail"),
    path("debts/<uuid:pk>/settle/", DebtViewSet.as_view({"post": "settle"}), name="debt-settle"),
]
