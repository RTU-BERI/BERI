"""Маршруты Django Admin и API предметных приложений."""
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', include('apps.accounts.urls')),
    path('api/', include('apps.catalog.urls')),
    path("api/", include("apps.pickup_points.urls")),
    path("api/", include("apps.inventory.urls")),
    path("api/", include("apps.reservations.urls")),
    path("api/", include("apps.rentals.urls")),
    path("api/", include("apps.payments.urls")),
    path("api/", include("apps.notifications.urls")),
]
