import uuid
from django.db import models
from django.conf import settings


class CounselorProfile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='counselor_profile',
    )
    bio = models.TextField(blank=True)
    specialties = models.JSONField(default=list)
    languages = models.JSONField(default=list)
    years_experience = models.PositiveSmallIntegerField(default=0)
    license_number = models.CharField(max_length=100, blank=True)
    license_verified = models.BooleanField(default=False)
    is_available = models.BooleanField(default=True)
    rating = models.DecimalField(max_digits=3, decimal_places=2, default=0.00)
    total_sessions = models.PositiveIntegerField(default=0)
    accepts_anonymous = models.BooleanField(default=True)
    avatar = models.ImageField(upload_to='counselors/', null=True, blank=True)
    # Profile photo, kept in the database because the host's disk does not survive a deploy.
    photo_data = models.BinaryField(null=True, blank=True)
    photo_updated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'counselors_profile'

    def __str__(self):
        return f"Counselor: {self.user.get_full_name()}"


class CounselorAvailabilitySlot(models.Model):
    class DayOfWeek(models.IntegerChoices):
        MONDAY = 0, 'Monday'
        TUESDAY = 1, 'Tuesday'
        WEDNESDAY = 2, 'Wednesday'
        THURSDAY = 3, 'Thursday'
        FRIDAY = 4, 'Friday'
        SATURDAY = 5, 'Saturday'
        SUNDAY = 6, 'Sunday'

    counselor = models.ForeignKey(
        CounselorProfile,
        on_delete=models.CASCADE,
        related_name='availability_slots',
    )
    day_of_week = models.IntegerField(choices=DayOfWeek.choices)
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'counselors_availability_slot'
        unique_together = ('counselor', 'day_of_week', 'start_time')


class CounselorApplication(models.Model):
    """
    A request to become a counsellor. Applying grants nothing: the account stays a student
    until an admin has checked the licence and approved it.
    """
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending review'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Not approved'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='counselor_applications',
    )
    licensing_body = models.CharField(max_length=150)
    license_number = models.CharField(max_length=100)
    years_experience = models.PositiveSmallIntegerField(default=0)
    specialties = models.JSONField(default=list)
    languages = models.JSONField(default=list)
    bio = models.TextField(max_length=2000)
    # Kept in the database, not under MEDIA_ROOT: the host's disk is wiped on redeploy and a
    # licence must never be reachable by a public URL.
    document_data = models.BinaryField(null=True, blank=True)
    document_type = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    review_note = models.CharField(max_length=500, blank=True, help_text='Shown to the applicant.')
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='+',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'counselors_application'
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['user'], condition=models.Q(status='pending'),
                name='one_pending_application_per_user',
            ),
        ]

    def __str__(self):
        return f"Application: {self.user.get_full_name() or self.user.username} ({self.status})"
