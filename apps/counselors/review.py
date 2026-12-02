"""Admin API for reviewing counsellor applications (used by the web app's /admin/applications)."""
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from api.permissions import IsAdmin
from .applications import DOCUMENT_TYPES, approve_application, reject_application
from .models import CounselorApplication


class ApplicationReviewSerializer(serializers.ModelSerializer):
    applicant = serializers.SerializerMethodField()
    has_document = serializers.SerializerMethodField()

    class Meta:
        model = CounselorApplication
        fields = [
            'id', 'applicant', 'licensing_body', 'license_number', 'years_experience',
            'specialties', 'languages', 'bio', 'has_document', 'status', 'review_note',
            'reviewed_at', 'created_at',
        ]

    def get_applicant(self, obj):
        u = obj.user
        return {'id': u.pk, 'name': u.get_full_name() or u.username, 'email': u.email,
                'role': u.role, 'is_active': u.is_active}

    def get_has_document(self, obj):
        return bool(obj.document_data)


class ApplicationListView(APIView):
    permission_classes = [IsAdmin]

    def get(self, request):
        qs = CounselorApplication.objects.select_related('user').defer('document_data')
        wanted = request.query_params.get('status')
        if wanted in dict(CounselorApplication.Status.choices):
            qs = qs.filter(status=wanted)
        return Response(ApplicationReviewSerializer(qs[:200], many=True).data)


class ApplicationDocumentView(APIView):
    """Licence file, only for admins; never a public URL."""
    permission_classes = [IsAdmin]

    def get(self, request, pk):
        application = get_object_or_404(CounselorApplication, pk=pk)
        if not application.document_data:
            return Response({'error': 'No document.'}, status=status.HTTP_404_NOT_FOUND)
        extension = dict(DOCUMENT_TYPES.values()).get(application.document_type, 'bin')
        response = HttpResponse(bytes(application.document_data), content_type=application.document_type)
        response['Content-Disposition'] = f'inline; filename="licence-{application.pk}.{extension}"'
        response['X-Content-Type-Options'] = 'nosniff'
        response['Cache-Control'] = 'no-store'
        return response


class ApplicationDecisionView(APIView):
    permission_classes = [IsAdmin]
    approve = True

    def post(self, request, pk):
        get_object_or_404(CounselorApplication, pk=pk)
        if self.approve:
            done = approve_application(pk, request.user)
        else:
            note = str(request.data.get('note', ''))[:500]
            done = reject_application(pk, request.user)
            if done and note:
                CounselorApplication.objects.filter(pk=pk).update(review_note=note)
        if not done:
            raise ValidationError({'detail': 'Already reviewed, or the account is not an active student.'})
        application = CounselorApplication.objects.select_related('user').get(pk=pk)
        return Response(ApplicationReviewSerializer(application).data)


class ApplicationRejectView(ApplicationDecisionView):
    approve = False
