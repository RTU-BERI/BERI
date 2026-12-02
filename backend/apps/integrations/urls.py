from django.urls import path
from .views import AddressesView, ExchangeRatesView, OrganizationsView

urlpatterns = [
    path("integrations/organizations/", OrganizationsView.as_view(), name="academic-organizations"),
    path("integrations/addresses/", AddressesView.as_view(), name="academic-addresses"),
    path("integrations/exchange-rates/", ExchangeRatesView.as_view(), name="academic-exchange-rates"),
]
