"""Reserved for the owning pool; no unfinished public operations."""

from django.urls import path

from .views import ContractCancelView, ContractDetailView, ContractListCreateView, ContractQuoteView

urlpatterns = [
    path("contracts/quote/", ContractQuoteView.as_view(), name="contract-quote"),
    path("contracts/", ContractListCreateView.as_view(), name="contract-list-create"),
    path("contracts/<uuid:pk>/", ContractDetailView.as_view(), name="contract-detail"),
    path("contracts/<uuid:pk>/cancel/", ContractCancelView.as_view(), name="contract-cancel"),
]
