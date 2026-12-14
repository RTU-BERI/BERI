from django.utils import timezone
from rest_framework.response import Response
from rest_framework.viewsets import ReadOnlyModelViewSet

from apps.accounts.permissions import ClientOwnedQuerysetMixin, IsClientOwner

from .models import Notification
from .serializers import NotificationSerializer


class NotificationViewSet(ClientOwnedQuerysetMixin, ReadOnlyModelViewSet):
    queryset = Notification.objects.order_by("-created_at")
    serializer_class = NotificationSerializer
    permission_classes = (IsClientOwner,)
    owner_lookup = "account_id"

    def unread_count(self, request):
        return Response({"unread_count": self.get_queryset().filter(read_at__isnull=True).count()})

    def mark_read(self, request, pk):
        notification = self.get_object()
        if notification.read_at is None:
            notification.read_at = timezone.now()
            notification.save(update_fields=["read_at"])
        return Response(self.get_serializer(notification).data)
