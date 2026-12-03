from django.urls import path
from .views import ContractExtensionsView, ContractPaymentsView, ContractPayView, ExtensionQuoteView

urlpatterns = [
    path("contracts/<str:pk>/pay/", ContractPayView.as_view(), name="contract-pay"),
    path("contracts/<str:pk>/extension-quote/", ExtensionQuoteView.as_view(), name="contract-extension-quote"),
    path("contracts/<str:pk>/extensions/", ContractExtensionsView.as_view(), name="contract-extensions"),
    path("contracts/<str:pk>/payments/", ContractPaymentsView.as_view(), name="contract-payments"),
]
