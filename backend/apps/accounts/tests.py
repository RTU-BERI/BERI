"""Real registration, session, CSRF and administrative permissions."""
from django.contrib.auth.models import Group, Permission
from django.core.cache import caches
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Account

PASSWORD = "Synthetic-local-passphrase9!Guitar"


@override_settings(DEBUG=True, ALLOWED_HOSTS=["localhost", "127.0.0.1"],
                   BERI_DEMO_REGISTRATION_ENABLED=True, BERI_LOCAL_BIND_CONFIRMED=True,
                   PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AuthTests(TestCase):
    def setUp(self):
        caches["auth_demo"].clear()
        self.browser = Client(enforce_csrf_checks=True, HTTP_HOST="localhost",
                              SERVER_NAME="localhost", REMOTE_ADDR="127.0.0.1")
        self.registration = {"phone": "+1 (202) 555-0101", "password": PASSWORD,
                             "password_confirm": PASSWORD}

    def post(self, endpoint, data, **headers):
        self.browser.get("/api/auth/csrf/")
        return self.browser.post(
            f"/api/auth/{endpoint}/", data, content_type="application/json",
            HTTP_X_CSRFTOKEN=self.browser.cookies["csrftoken"].value, **headers,
        )

    def test_registration_login_logout_and_csrf_rotation(self):
        self.assertEqual(self.post("register", self.registration).status_code, 201)
        account = Account.objects.get(phone="+12025550101")
        self.assertEqual(account.account_type, "customer")
        self.assertFalse(account.is_staff or account.is_superuser)
        self.assertIsNone(account.phone_verified_at)
        self.assertTrue(account.check_password(PASSWORD))
        self.assertNotEqual(account.password, PASSWORD)
        self.assertFalse(self.browser.get("/api/auth/me/").json()["authenticated"])
        old_csrf = self.browser.cookies["csrftoken"].value
        login = self.post("login", {"phone": account.phone, "password": PASSWORD})
        self.assertEqual(login.status_code, 200)
        self.assertTrue(login.cookies["sessionid"]["httponly"])
        self.assertNotEqual(old_csrf, self.browser.cookies["csrftoken"].value)
        self.assertEqual(self.browser.get("/api/auth/me/").json(), login.json())
        self.assertEqual(self.post("logout", {}).status_code, 204)
        self.assertFalse(self.browser.get("/api/auth/me/").json()["authenticated"])

    def test_missing_csrf_bad_origin_and_forged_roles_are_rejected(self):
        denied = self.browser.post("/api/auth/register/", self.registration,
                                   content_type="application/json")
        self.assertEqual(denied.status_code, 403)
        denied = self.post("register", self.registration, HTTP_ORIGIN="https://invalid.test")
        self.assertEqual(denied.status_code, 403)
        forged = dict(self.registration, is_superuser=True, account_type="employee")
        self.assertEqual(self.post("register", forged).status_code, 400)
        self.assertFalse(Account.objects.exists())

    def test_unverified_phone_and_demo_bind_are_checked(self):
        with override_settings(BERI_LOCAL_BIND_CONFIRMED=False):
            self.assertEqual(self.post("register", self.registration).status_code, 503)
        self.assertEqual(self.post("register", self.registration).status_code, 201)
        credentials = {"phone": "+12025550101", "password": PASSWORD}
        with override_settings(BERI_DEMO_REGISTRATION_ENABLED=False):
            self.assertEqual(self.post("login", credentials).status_code, 403)
            account = Account.objects.get(phone=credentials["phone"])
            account.phone_verified_at = timezone.now()
            account.save(update_fields=["phone_verified_at"])
            self.assertEqual(self.post("login", credentials).status_code, 200)
        account.is_active = False
        account.save(update_fields=["is_active"])
        self.assertFalse(self.browser.get("/api/auth/me/").json()["authenticated"])

    def test_staff_permissions_do_not_grant_group_administration(self):
        group = Group.objects.create(name="Staff cannot change this")
        staff = Account.objects.create_user(phone="+12025550102", password=None,
                                            account_type="employee", status="demo")
        staff.is_staff = True
        staff.save(update_fields=["is_staff"])
        staff.user_permissions.add(Permission.objects.get(codename="change_group"))
        self.browser.force_login(staff)
        url = reverse("admin:auth_group_change", args=[group.pk])
        self.assertEqual(self.browser.get(url).status_code, 403)
        group.refresh_from_db()
        self.assertEqual(group.name, "Staff cannot change this")
