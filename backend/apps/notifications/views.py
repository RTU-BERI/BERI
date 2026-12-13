from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from django.utils import timezone

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.access import get_active_account
from apps.accounts.models import Account

from .models import Notification
from .serializers import NotificationSerializer


class ClientNotificationAPIView(APIView):
    permission_classes = (IsAuthenticated,)

    def get_account(self, request):
        account = get_active_account(request.user)
        if account is None or account.account_type != Account.AccountType.CUSTOMER:
            raise PermissionDenied()
        return account

    def get(self, request):
        account = self.get_account(request)
        notifications = Notification.objects.filter(
            account_id=account.pk
        ).order_by("-created_at")

        return Response(
            NotificationSerializer(notifications, many=True).data
        )


class UnreadNotificationCountAPIView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        account = get_active_account(request.user)
        if account is None or account.account_type != Account.AccountType.CUSTOMER:
            raise PermissionDenied()

        count = Notification.objects.filter(
            account_id=account.pk,
            read_at__isnull=True,
        ).count()

        return Response({"unread_count": count})


class NotificationReadAPIView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request, pk):
        account = get_active_account(request.user)
        if account is None or account.account_type != Account.AccountType.CUSTOMER:
            raise PermissionDenied()

        notification = get_object_or_404(
            Notification,
            pk=pk,
            account_id=account.pk,
        )

        if notification.read_at is None:
            notification.read_at = timezone.now()
            notification.save(update_fields=["read_at"])

        return Response(NotificationSerializer(notification).data)
