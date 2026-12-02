from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.urls import path, reverse
from django.utils.html import format_html

from .applications import DOCUMENT_TYPES, approve_application, reject_application
from .models import CounselorApplication, CounselorProfile, CounselorAvailabilitySlot


class AvailabilitySlotInline(admin.TabularInline):
    model = CounselorAvailabilitySlot
    extra = 0


@admin.register(CounselorProfile)
class CounselorProfileAdmin(admin.ModelAdmin):
    list_display = ['user', 'is_available', 'rating', 'total_sessions', 'license_verified', 'accepts_anonymous']
    list_filter = ['is_available', 'license_verified', 'accepts_anonymous']
    search_fields = ['user__username', 'user__email', 'user__first_name', 'user__last_name']
    inlines = [AvailabilitySlotInline]
    readonly_fields = ['rating', 'total_sessions']


@admin.register(CounselorApplication)
class CounselorApplicationAdmin(admin.ModelAdmin):
    list_display = ['user', 'licensing_body', 'license_number', 'status', 'created_at']
    list_filter = ['status']
    search_fields = ['user__username', 'user__email', 'user__first_name', 'license_number']
    actions = ['approve', 'reject']
    # Reviewers read what was submitted; the outcome is only set through the actions.
    readonly_fields = [
        'user', 'licensing_body', 'license_number', 'years_experience', 'specialties',
        'languages', 'bio', 'licence_document', 'status', 'reviewed_by', 'reviewed_at', 'created_at',
    ]
    exclude = ['document_type']

    def get_urls(self):
        view = self.admin_site.admin_view(self.document_view)
        return [path('<uuid:pk>/document/', view, name='counselors_application_document'),
                *super().get_urls()]

    @admin.display(description='Licence document')
    def licence_document(self, obj):
        if not obj.document_type:
            return 'None uploaded'
        url = reverse('admin:counselors_application_document', args=[obj.pk])
        return format_html('<a href="{}">Download</a>', url)

    def document_view(self, request, pk):
        if not self.has_view_permission(request):
            raise PermissionDenied
        application = CounselorApplication.objects.filter(pk=pk).first()
        if not application or not application.document_data:
            raise Http404('No document.')
        extension = dict(DOCUMENT_TYPES.values()).get(application.document_type, 'bin')
        response = HttpResponse(bytes(application.document_data), content_type=application.document_type)
        # Download, never render in the admin's origin.
        response['Content-Disposition'] = f'attachment; filename="licence-{application.pk}.{extension}"'
        response['X-Content-Type-Options'] = 'nosniff'
        response['Cache-Control'] = 'no-store'
        return response

    def has_add_permission(self, request):
        return False

    @admin.action(description='Approve: licence checked, make counsellor', permissions=['change'])
    def approve(self, request, queryset):
        self._review(request, queryset, approve_application, 'approved')

    @admin.action(description='Reject selected applications', permissions=['change'])
    def reject(self, request, queryset):
        self._review(request, queryset, reject_application, 'rejected')

    def _review(self, request, queryset, decide, verb):
        results = [decide(a.id, request.user) for a in queryset]
        done = sum(results)
        message = f'{done} application(s) {verb}.'
        if done < len(results):
            message += f' {len(results) - done} skipped (already reviewed, or not an active student account).'
        self.message_user(request, message)
