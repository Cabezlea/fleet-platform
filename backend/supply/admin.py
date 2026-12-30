from django.contrib import admin
from django.core.exceptions import ValidationError
from django import forms
from .models import PortalAccess


class AccessForm(forms.ModelForm):
    class Meta:
        model = PortalAccess
        fields = ("user", "customer", "enabled")

    def clean_user(self):
        user = self.cleaned_data["user"]
        if user.is_staff or user.is_superuser:
            raise ValidationError("Choose a dedicated non-staff customer account.")
        return user


@admin.register(PortalAccess)
class AccessAdmin(admin.ModelAdmin):
    form = AccessForm
    autocomplete_fields = ("user", "customer")
    list_display = ("user", "customer", "enabled")

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    has_add_permission = has_view_permission
    has_change_permission = has_view_permission
    has_delete_permission = has_view_permission
