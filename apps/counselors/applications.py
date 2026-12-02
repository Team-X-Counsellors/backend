"""Counsellor sign-up: public application, admin review."""
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.exceptions import NotAuthenticated, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from apps.circle.models import AuditLog
from apps.users.models import CustomUser
from apps.users.serializers import RegisterSerializer, UserProfileSerializer
from . import notifications
from .models import CounselorApplication, CounselorProfile

MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
# The type comes from the file's first bytes; the name and browser-sent type are not trusted.
DOCUMENT_TYPES = {
    b'%PDF-': ('application/pdf', 'pdf'),
    b'\x89PNG\r\n\x1a\n': ('image/png', 'png'),
    b'\xff\xd8\xff': ('image/jpeg', 'jpg'),
}


class CounselorApplicationSerializer(serializers.ModelSerializer):
    specialties = serializers.ListField(
        child=serializers.CharField(max_length=60), min_length=1, max_length=10)
    languages = serializers.ListField(
        child=serializers.CharField(max_length=40), min_length=1, max_length=10)
    years_experience = serializers.IntegerField(min_value=0, max_value=60)
    document = serializers.FileField(write_only=True)

    class Meta:
        model = CounselorApplication
        fields = [
            'id', 'licensing_body', 'license_number', 'years_experience', 'specialties',
            'languages', 'bio', 'document', 'status', 'review_note', 'created_at',
        ]
        # SECURITY: the applicant never sets the review outcome.
        read_only_fields = ['id', 'status', 'review_note', 'created_at']

    def validate_document(self, upload):
        if upload.size > MAX_DOCUMENT_BYTES:
            raise serializers.ValidationError('The file must be 5 MB or smaller.')
        data = upload.read()
        for magic, (content_type, _) in DOCUMENT_TYPES.items():
            if data.startswith(magic):
                return data, content_type
        raise serializers.ValidationError('Upload a PDF, JPG or PNG file.')

    def create(self, validated_data):
        data, content_type = validated_data.pop('document')
        return super().create({**validated_data, 'document_data': data, 'document_type': content_type})


class CounselorApplyView(APIView):
    """
    GET  : the signed-in person's latest application.
    POST : apply. Signed out, it also creates the account; signed in, it uses that account.
    """
    permission_classes = [AllowAny]
    throttle_scope = 'auth'

    def get(self, request):
        if not request.user.is_authenticated:
            raise NotAuthenticated()
        latest = request.user.counselor_applications.first()
        return Response({
            'application': CounselorApplicationSerializer(latest).data if latest else None,
            'email_notifications': bool(settings.EMAIL_HOST),
        })

    def post(self, request):
        signed_in = request.user.is_authenticated
        if signed_in and request.user.role != CustomUser.Role.STUDENT:
            raise PermissionDenied('This account cannot apply to be a counsellor.')

        application = CounselorApplicationSerializer(data=request.data)
        account = None if signed_in else RegisterSerializer(data=request.data)
        # Validate both halves before saving either, so people see every error at once.
        errors = {}
        for part in (account, application):
            if part is not None and not part.is_valid():
                errors.update(part.errors)
        if errors:
            raise ValidationError(errors)

        pending_error = {'detail': 'You already have an application waiting for review.'}
        if signed_in and request.user.counselor_applications.filter(
                status=CounselorApplication.Status.PENDING).exists():
            raise ValidationError(pending_error)

        try:
            with transaction.atomic():
                user = request.user if signed_in else account.save()
                notifications.application_received(application.save(user=user))
        except IntegrityError:  # two submissions raced each other
            raise ValidationError(pending_error)

        body = {'application': application.data, 'email_notifications': bool(settings.EMAIL_HOST)}
        if not signed_in:
            refresh = RefreshToken.for_user(user)
            body.update(user=UserProfileSerializer(user).data,
                        access=str(refresh.access_token), refresh=str(refresh))
        return Response(body, status=status.HTTP_201_CREATED)


@transaction.atomic
def approve_application(application_id, reviewer):
    """Make the applicant a counsellor. Returns False if there is nothing safe to approve."""
    application = CounselorApplication.objects.select_for_update().get(id=application_id)
    user = application.user
    if (application.status != CounselorApplication.Status.PENDING
            or user.role != CustomUser.Role.STUDENT or not user.is_active):
        return False
    user.role = CustomUser.Role.COUNSELOR
    user.save(update_fields=['role', 'updated_at'])
    CounselorProfile.objects.update_or_create(user=user, defaults={
        'bio': application.bio,
        'specialties': application.specialties,
        'languages': application.languages,
        'years_experience': application.years_experience,
        'license_number': application.license_number,
        'license_verified': True,
    })
    _close(application, CounselorApplication.Status.APPROVED, reviewer)
    AuditLog.objects.create(
        actor=reviewer, action=AuditLog.Action.ROLE_CHANGED,
        target_model='CustomUser', target_id=str(user.pk),
        metadata={'from': 'student', 'to': 'counselor', 'username': user.username,
                  'application': str(application.id)},
    )
    return True


@transaction.atomic
def reject_application(application_id, reviewer):
    application = CounselorApplication.objects.select_for_update().get(id=application_id)
    if application.status != CounselorApplication.Status.PENDING:
        return False
    _close(application, CounselorApplication.Status.REJECTED, reviewer)
    return True


def _close(application, new_status, reviewer):
    application.status = new_status
    application.reviewed_by = reviewer
    application.reviewed_at = timezone.now()
    application.save(update_fields=['status', 'reviewed_by', 'reviewed_at'])
    notifications.application_decided(application)
