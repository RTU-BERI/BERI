from django.urls import path
from . import views, serializers as inputs, services, notifications


def internal(schema, operation):
    return views.InternalView.as_view(schema=schema, operation=staticmethod(operation))


urlpatterns = [
    path("telegram/link-token/", views.LinkTokenView.as_view()),
    path("telegram/binding/", views.BindingView.as_view()),
    path("telegram/unlink/", views.UnlinkView.as_view()),
    path(
        "internal/telegram/link/consume/",
        internal(inputs.ConsumeInput, services.consume_link),
    ),
    path(
        "internal/telegram/contracts/",
        internal(inputs.IdentityInput, services.list_contracts),
    ),
    path(
        "internal/telegram/extension-quote/",
        internal(inputs.ContractInput, services.quote_extension),
    ),
    path("internal/telegram/extend/", internal(inputs.ActionInput, services.extend)),
    path(
        "internal/telegram/payments/",
        internal(inputs.ContractInput, services.list_payments),
    ),
    path(
        "internal/telegram/documents/",
        internal(inputs.ContractInput, services.list_documents),
    ),
    path(
        "internal/telegram/documents/download/",
        internal(inputs.DocumentInput, services.download_document),
    ),
    path(
        "internal/telegram/notifications/claim/",
        internal(inputs.ClaimInput, notifications.claim),
    ),
    path(
        "internal/telegram/notifications/<uuid:notification_id>/result/",
        internal(inputs.ResultInput, notifications.record_result),
    ),
]
