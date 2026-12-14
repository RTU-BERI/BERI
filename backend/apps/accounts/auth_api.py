import ipaddress
from threading import Lock

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.cache import caches
from django.db import IntegrityError, transaction
from django.utils.crypto import salted_hmac
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import Throttled
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Account
from .validators import normalize_phone

lock = Lock()


def demo_available(request):
    try:
        local = ipaddress.ip_address(request.META.get("REMOTE_ADDR")).is_loopback
    except ValueError:
        return False
    return (local and settings.DEBUG and settings.BERI_LOCAL_BIND_CONFIRMED and settings.BERI_DEMO_REGISTRATION_ENABLED
            and settings.ALLOWED_HOSTS and set(settings.ALLOWED_HOSTS) <= {"localhost", "127.0.0.1", "[::1]"})


def limit(kind, identity, count, seconds):
    key = salted_hmac(kind, identity).hexdigest()
    cache = caches["auth_demo"]
    with lock:
        if not cache.add(key, 1, seconds) and cache.incr(key) > count:
            raise Throttled(detail="Слишком много попыток. Попробуйте позже.")


def public_user(user):
    return {"id": str(user.pk), "phone": user.phone, "account_type": user.account_type,
            "phone_verified": user.phone_verified_at is not None}


class Credentials(serializers.Serializer):
    phone = serializers.CharField()
    password = serializers.CharField(trim_whitespace=False, write_only=True)

    def validate_phone(self, value):
        return normalize_phone(value)

    def validate(self, data):
        if any(not isinstance(value, str) for value in self.initial_data.values()):
            raise serializers.ValidationError("Укажите телефон и пароль текстом.")
        if set(self.initial_data) - set(self.fields):
            raise serializers.ValidationError("Переданы лишние поля.")
        return data


class Registration(Credentials):
    password_confirm = serializers.CharField(trim_whitespace=False, write_only=True)

    def validate(self, data):
        super().validate(data)
        if data["password"] != data["password_confirm"]:
            raise serializers.ValidationError("Пароли не совпадают.")
        validate_password(data["password"], Account(phone=data["phone"]))
        return data


class AuthAPIView(APIView):
    parser_classes = (JSONParser,)

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method == "POST":
            # Обычная проверка DRF пропускает анонимного пользователя.
            SessionAuthentication().enforce_csrf(request)

    def finalize_response(self, *args, **kwargs):
        response = super().finalize_response(*args, **kwargs)
        response["Cache-Control"] = "no-store"
        return response


class CsrfView(AuthAPIView):
    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        return Response({"detail": "csrf_ready"})


class RegisterView(AuthAPIView):
    def post(self, request):
        if not demo_available(request):
            return Response({"detail": "Локальная регистрация недоступна."}, status=503)
        limit("register", request.META["REMOTE_ADDR"], 3, 3600)
        form = Registration(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        try:
            with transaction.atomic():
                user = Account.objects.create_user(data["phone"], data["password"], "customer", "registered")
        except IntegrityError:
            return Response({"detail": "Этот номер уже зарегистрирован."}, status=409)
        return Response({"user": public_user(user)}, status=201)


class LoginView(AuthAPIView):
    def post(self, request):
        limit("login", request.META["REMOTE_ADDR"], 10, 60)
        form = Credentials(data=request.data)
        form.is_valid(raise_exception=True)
        limit("phone", form.validated_data["phone"], 10, 3600)
        user = authenticate(request=request._request, **form.validated_data)
        if not user:
            return Response({"detail": "Неверный номер или пароль."}, status=401)
        if user.account_type == "customer" and not user.phone_verified_at and not demo_available(request):
            return Response({"detail": "Телефон не подтверждён."}, status=403)
        login(request._request, user)
        return Response({"authenticated": True, "user": public_user(user)})


class LogoutView(AuthAPIView):
    def post(self, request):
        logout(request._request)
        return Response(status=204)


class MeView(AuthAPIView):
    def get(self, request):
        signed_in = request.user.is_authenticated
        return Response({"authenticated": signed_in, "user": public_user(request.user) if signed_in else None})
