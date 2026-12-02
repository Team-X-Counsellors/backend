from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from .models import Appointment, AppointmentReview
from .scheduling import SESSION_MINUTES, free_times, listed_counselors

NOT_FREE = 'That time is not free. Pick another one.'


class AppointmentCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Appointment
        fields = ['counselor', 'scheduled_at', 'duration_minutes', 'session_type', 'notes']

    def validate_scheduled_at(self, value):
        if value <= timezone.now():
            raise serializers.ValidationError('Appointment must be scheduled in the future.')
        return value

    def validate_duration_minutes(self, value):
        if value != SESSION_MINUTES:
            raise serializers.ValidationError(f'Sessions are {SESSION_MINUTES} minutes long.')
        return value

    @transaction.atomic
    def create(self, validated_data):
        counselor = validated_data.get('counselor')
        if counselor is None:
            raise serializers.ValidationError({'counselor': 'Choose a counsellor.'})
        # Lock this counsellor's row so two requests for one slot are checked one at a time.
        counselor = listed_counselors().select_for_update().filter(pk=counselor.pk).first()
        if counselor is None:
            raise serializers.ValidationError({'counselor': 'This counsellor cannot be booked.'})
        start = validated_data['scheduled_at']
        if start not in free_times(counselor, timezone.localtime(start).date()):
            raise serializers.ValidationError({'scheduled_at': NOT_FREE})
        validated_data.update(
            counselor=counselor, duration_minutes=SESSION_MINUTES,
            student=self.context['request'].user, status=Appointment.Status.PENDING)
        return super().create(validated_data)


class AppointmentDetailSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source='student.get_full_name', read_only=True)
    counselor_name = serializers.SerializerMethodField()

    class Meta:
        model = Appointment
        fields = [
            'id', 'student_id', 'student_name', 'counselor', 'counselor_name',
            'scheduled_at', 'duration_minutes', 'status', 'session_type',
            'notes', 'counselor_notes', 'meeting_link', 'created_at', 'updated_at',
        ]
        # Who and when are fixed once booked; changing them would bypass the clash check.
        read_only_fields = [
            'id', 'student_id', 'student_name', 'counselor', 'counselor_name', 'scheduled_at',
            'duration_minutes', 'counselor_notes', 'meeting_link', 'created_at',
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Clinical notes are for the counsellor (and admins) only. Never leak them to the student,
        # and fail closed when there is no request context.
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        allowed = bool(user and user.is_authenticated and user.role in ('counselor', 'admin', 'superadmin'))
        if not allowed:
            data.pop('counselor_notes', None)
        return data

    def get_counselor_name(self, obj):
        if obj.counselor:
            return obj.counselor.user.get_full_name()
        return None


class AppointmentReviewSerializer(serializers.ModelSerializer):
    class Meta:
        model = AppointmentReview
        fields = ['id', 'appointment', 'rating', 'comment', 'created_at']
        read_only_fields = ['id', 'created_at']

    def validate_rating(self, value):
        if not (1 <= value <= 5):
            raise serializers.ValidationError('Rating must be between 1 and 5.')
        return value
