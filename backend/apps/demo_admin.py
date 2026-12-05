"""Read-only inspection of business history; never an alternative writer."""
from functools import wraps

from django.contrib import admin
from django.core.exceptions import PermissionDenied

from apps.accounts.admin_access import TrustedAdminMixin


class HistoryReadOnlyAdmin(TrustedAdminMixin, admin.ModelAdmin):
    """Fresh active staff-superuser authorization and no mutation endpoints.

    Subclasses explicitly allowlist displayed fields. Tokens, provider identifiers,
    private storage paths and raw personal snapshots are deliberately omitted.
    Account/Employee/Group and catalog administration retain their own policies.
    """

    actions = None
    view_on_site = False
    list_per_page = 50
    show_full_result_count = False

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_actions(self, request):
        return {}

    def get_readonly_fields(self, request, obj=None):
        return self.fields

    def get_urls(self):
        urls = super().get_urls()
        for url in urls:
            original = url.callback

            @wraps(original)
            def read_only(request, *args, _original=original, **kwargs):
                if request.method not in {"GET", "HEAD", "OPTIONS"}:
                    raise PermissionDenied("История доступна только для просмотра.")
                return _original(request, *args, **kwargs)

            url.callback = read_only
        return urls

    def save_model(self, request, obj, form, change):
        raise PermissionDenied("История доступна только для просмотра.")

    def save_related(self, request, form, formsets, change):
        raise PermissionDenied("История доступна только для просмотра.")

    def delete_model(self, request, obj):
        raise PermissionDenied("История доступна только для просмотра.")

    def delete_queryset(self, request, queryset):
        raise PermissionDenied("История доступна только для просмотра.")
