from django.urls import path
from .views import ContractDocumentListView, DocumentDownloadView

urlpatterns = [
    path("contracts/<uuid:pk>/documents/", ContractDocumentListView.as_view(), name="contract-documents"),
    path("documents/<uuid:pk>/download/", DocumentDownloadView.as_view(), name="document-download"),
]
