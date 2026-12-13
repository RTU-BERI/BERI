from django.urls import path

from .views import (
    ClientNotificationAPIView,
    NotificationReadAPIView,
    UnreadNotificationCountAPIView,
)

urlpatterns = [
    path("notifications/", ClientNotificationAPIView.as_view(), name="notification-list"),
    path(
        "notifications/unread-count/",
        UnreadNotificationCountAPIView.as_view(),
        name="notification-unread-count",
    ),
    path(
        "notifications/<uuid:pk>/read/",
        NotificationReadAPIView.as_view(),
        name="notification-mark-read",
    ),
]
