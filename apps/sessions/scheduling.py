"""
The one definition of "who can be booked, and when". The booking picker and the booking
endpoints both use it, so the server accepts exactly what the picker offers.
"""
from datetime import datetime, timedelta

from django.utils import timezone

from apps.counselors.models import CounselorProfile
from .models import Appointment

SESSION_MINUTES = 60
ACTIVE = (Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.IN_PROGRESS)


def listed_counselors():
    """Counsellors students may see: active accounts whose licence an admin has verified."""
    return CounselorProfile.objects.filter(
        license_verified=True, user__is_active=True, user__role='counselor')


def overlaps(profile, start, minutes, statuses=ACTIVE, exclude_id=None):
    """Does [start, start + minutes) collide with one of this counsellor's appointments?"""
    stop = start + timedelta(minutes=minutes)
    # duration_minutes is a small integer, so nothing starting over a day earlier can reach us.
    nearby = Appointment.objects.filter(
        counselor=profile, status__in=statuses,
        scheduled_at__gt=start - timedelta(days=1), scheduled_at__lt=stop,
    )
    if exclude_id:
        nearby = nearby.exclude(id=exclude_id)
    return any(start < begins + timedelta(minutes=length)
               for begins, length in nearby.values_list('scheduled_at', 'duration_minutes'))


def free_times(profile, day):
    """Free start times on one date, stepping through the weekly hours an hour at a time."""
    if not profile.is_available:
        return []
    tz = timezone.get_current_timezone()
    now = timezone.now()
    step = timedelta(minutes=SESSION_MINUTES)
    times = set()
    for slot in profile.availability_slots.filter(is_active=True, day_of_week=day.weekday()):
        cur = datetime.combine(day, slot.start_time)
        end = datetime.combine(day, slot.end_time)
        while cur + step <= end:
            start = timezone.make_aware(cur, tz)
            if start > now and not overlaps(profile, start, SESSION_MINUTES):
                times.add(start)
            cur += step
    return sorted(times)
