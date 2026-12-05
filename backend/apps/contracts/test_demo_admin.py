"""Read-only Admin is a viewer, never a writer of business history."""
from django.contrib import admin
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.accounts.models import Account
from apps.academic_test_support import AcademicFixtures
from apps.catalog.models import ProductCategory
from apps.contracts.models import RentalContract
from apps.demo_admin import HistoryReadOnlyAdmin
from apps.documents.models import RentalDocument
from apps.payments.models import PaymentMethod
from apps.telegram_integration.models import TelegramAction, TelegramLinkToken


class DemoReadOnlyAdminTests(AcademicFixtures, TestCase):
    def setUp(self):
        super().setUp()
        self.admin_actor = Account.objects.create_superuser(
            phone="+15559990001", password="Synthetic-demo-admin-43!", account_type="customer",
            status="synthetic_demo",
        )
        self.staff_actor = Account.objects.create_user(
            phone="+15559990002", password=None, account_type="employee",
            status="synthetic_demo",
        )
        self.staff_actor.is_staff = True
        self.staff_actor.save(update_fields=("is_staff",))
        self.staff_actor.user_permissions.add(*Permission.objects.all())
        self.viewers = {
            model: model_admin for model, model_admin in admin.site._registry.items()
            if isinstance(model_admin, HistoryReadOnlyAdmin)
        }

    def url(self, model, operation="changelist", pk=None):
        return reverse(
            f"admin:{model._meta.app_label}_{model._meta.model_name}_{operation}",
            args=[pk] if pk is not None else None,
        )

    def test_all_history_viewers_are_registered_with_explicit_allowlists(self):
        self.assertEqual(len(self.viewers), 23)
        request = RequestFactory().get("/admin/")
        request.user = self.admin_actor
        private = {
            "external_id", "idempotency_key", "creation_key", "creation_fingerprint",
            "token_hash", "payment_key", "storage_path", "event_key",
            "party_snapshot", "lessor_snapshot", "item_snapshot",
            "telegram_user_id", "chat_id", "telegram_message_id", "failure_message",
        }
        for model, model_admin in self.viewers.items():
            with self.subTest(model=model.__name__):
                self.assertTrue(model_admin.fields)
                self.assertFalse(private.intersection(model_admin.fields))
                self.assertEqual(model_admin.get_readonly_fields(request), model_admin.fields)
                self.assertEqual(model_admin.get_actions(request), {})
                self.assertTrue(model_admin.has_view_permission(request))
                self.assertFalse(model_admin.has_add_permission(request))
                self.assertFalse(model_admin.has_change_permission(request))
                self.assertFalse(model_admin.has_delete_permission(request))

    def test_superuser_can_view_every_new_changelist(self):
        self.client.force_login(self.admin_actor)
        for model in self.viewers:
            with self.subTest(model=model.__name__):
                self.assertEqual(self.client.get(self.url(model)).status_code, 200)

    def test_contract_and_private_metadata_are_read_only_and_not_disclosed(self):
        token = self.make_link_token()
        binding = self.make_binding()
        action = self.make_action(binding=binding)
        document = self.make_document()
        self.client.force_login(self.admin_actor)
        objects = [self.contract, self.method, token, action, document]
        hidden = [str(token.token_hash), str(action.payment_key), document.storage_path,
                  self.method.external_id, "Синтетический адрес"]
        for obj in objects:
            with self.subTest(model=type(obj).__name__):
                response = self.client.get(self.url(type(obj), "change", obj.pk))
                self.assertEqual(response.status_code, 200)
                html = response.content.decode()
                for marker in hidden:
                    self.assertNotIn(marker, html)
                self.assertNotIn('name="_save"', html)
                self.assertNotIn('class="deletelink"', html)

    def test_forged_superuser_posts_cannot_write_or_delete_history(self):
        self.client.force_login(self.admin_actor)
        original = RentalContract.objects.get(pk=self.contract.pk)
        for operation in ("change", "delete"):
            response = self.client.post(self.url(RentalContract, operation, original.pk), {
                "status": "completed", "total_paid_amount": "0.00", "post": "yes", "_save": "Save",
            })
            self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.post(self.url(RentalContract), {
            "action": "delete_selected", "_selected_action": [str(original.pk)], "post": "yes",
        }).status_code, 403)
        original.refresh_from_db()
        self.assertEqual(original.status, "awaiting_payment")
        self.assertEqual(original.total_paid_amount, 0)
        self.assertEqual(self.client.get(self.url(RentalContract, "add")).status_code, 403)
        self.assertEqual(self.client.get(self.url(RentalContract, "delete", original.pk)).status_code, 403)

    def test_regular_staff_with_every_permission_has_no_history_access(self):
        self.client.force_login(self.staff_actor)
        for model in self.viewers:
            with self.subTest(model=model.__name__):
                self.assertEqual(self.client.get(self.url(model)).status_code, 403)
                self.assertEqual(self.client.post(self.url(model), {
                    "action": "delete_selected", "_selected_action": ["1"], "post": "yes",
                }).status_code, 403)

    def test_stale_or_inactive_superuser_does_not_keep_view_access(self):
        request = RequestFactory().get("/admin/")
        request.user = self.admin_actor
        Account.objects.filter(pk=self.admin_actor.pk).update(is_superuser=False)
        for model_admin in self.viewers.values():
            self.assertFalse(model_admin.has_view_permission(request))
            self.assertFalse(model_admin.get_queryset(request).exists())
        Account.objects.filter(pk=self.admin_actor.pk).update(is_superuser=True, is_active=False)
        for model_admin in self.viewers.values():
            self.assertFalse(model_admin.has_view_permission(request))
        Account.objects.filter(pk=self.admin_actor.pk).update(is_active=True, is_staff=False)
        for model_admin in self.viewers.values():
            self.assertFalse(model_admin.has_view_permission(request))

    def test_even_direct_admin_mutation_hooks_refuse_writes(self):
        request = RequestFactory().post("/admin/")
        request.user = self.admin_actor
        model_admin = self.viewers[RentalContract]
        calls = [
            lambda: model_admin.save_model(request, self.contract, None, True),
            lambda: model_admin.save_related(request, None, [], True),
            lambda: model_admin.delete_model(request, self.contract),
            lambda: model_admin.delete_queryset(request, RentalContract.objects.all()),
        ]
        for callback in calls:
            with self.assertRaises(PermissionDenied):
                callback()
        self.assertTrue(RentalContract.objects.filter(pk=self.contract.pk).exists())

    def test_anonymous_history_requests_preserve_admin_login_redirect(self):
        self.assertEqual(self.client.get(self.url(RentalContract)).status_code, 302)
        self.assertEqual(self.client.get(self.url(RentalContract, "change", self.contract.pk)).status_code, 302)

    def test_catalog_permissions_policy_is_not_replaced_by_history_policy(self):
        self.assertNotIsInstance(admin.site._registry[ProductCategory], HistoryReadOnlyAdmin)
        self.client.force_login(self.staff_actor)
        self.assertEqual(self.client.get(self.url(ProductCategory)).status_code, 200)

    def test_tokens_and_paths_are_not_queryable_through_admin_to_field(self):
        token = self.make_link_token()
        document = self.make_document()
        self.client.force_login(self.admin_actor)
        for obj, name in ((token, "token_hash"), (document, "storage_path")):
            response = self.client.get(self.url(type(obj), "change", obj.pk), {"_to_field": name})
            self.assertEqual(response.status_code, 400)
