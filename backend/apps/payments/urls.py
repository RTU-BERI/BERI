from django.urls import path
from .views import DebtViewSet, PaymentMethodViewSet

urlpatterns = [
    path("payment-methods/", PaymentMethodViewSet.as_view({"get": "list", "post": "create"}), name="payment-method-list"),
    path("payment-methods/<uuid:pk>/default/", PaymentMethodViewSet.as_view({"post": "set_default"}), name="payment-method-default"),
    path("payment-methods/<uuid:pk>/deactivate/", PaymentMethodViewSet.as_view({"post": "deactivate"}), name="payment-method-deactivate"),
    path("debts/", DebtViewSet.as_view({"get": "list"}), name="debt-list"),
    path("debts/<uuid:pk>/", DebtViewSet.as_view({"get": "retrieve"}), name="debt-detail"),
    path("debts/<uuid:pk>/settle/", DebtViewSet.as_view({"post": "settle"}), name="debt-settle"),
]
