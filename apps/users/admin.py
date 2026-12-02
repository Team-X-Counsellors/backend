from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from apps.circle.models import AuditLog
from .models import CustomUser


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    list_display = ['username', 'email', 'role', 'university', 'is_active', 'consent_given', 'date_joined']
    list_filter = ['role', 'is_active', 'consent_given', 'university']
    search_fields = ['username', 'email', 'first_name', 'last_name', 'university']
    ordering = ['-date_joined']
    fieldsets = UserAdmin.fieldsets + (
        ('JaliMind Profile', {
            'fields': ('role', 'university', 'phone_number', 'preferred_language',
                       'consent_given', 'consent_given_at', 'is_anonymous_allowed', 'profile_photo'),
        }),
    )

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change:
            return
        entries = []
        if 'role' in form.changed_data:
            entries.append((AuditLog.Action.ROLE_CHANGED, {'from': form.initial.get('role'), 'to': obj.role}))
        if 'is_active' in form.changed_data:
            action = AuditLog.Action.USER_ACTIVATED if obj.is_active else AuditLog.Action.USER_DEACTIVATED
            entries.append((action, {}))
        for action, details in entries:
            AuditLog.objects.create(
                actor=request.user, action=action, target_model='CustomUser', target_id=str(obj.pk),
                metadata={**details, 'username': obj.username, 'via': 'django_admin'},
                ip_address=request.META.get('REMOTE_ADDR'),
            )
