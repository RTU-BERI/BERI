from django.urls import path

from .views import NotificationViewSet

urlpatterns = [
    path("notifications/", NotificationViewSet.as_view({"get": "list"}), name="notification-list"),
    path("notifications/unread-count/", NotificationViewSet.as_view({"get": "unread_count"}),
         name="notification-unread-count"),
    path("notifications/<uuid:pk>/read/", NotificationViewSet.as_view({"post": "mark_read"}),
         name="notification-mark-read"),
]
