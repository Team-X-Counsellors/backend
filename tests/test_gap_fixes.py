"""Booking rules, licence verification, documents, email, audit trail and helplines."""
from datetime import time, timedelta

import pytest
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from apps.circle.models import AuditLog
from apps.counselors.applications import approve_application, reject_application
from apps.counselors.models import CounselorApplication, CounselorAvailabilitySlot, CounselorProfile
from apps.sessions.models import Appointment
from apps.shadow_chat.services import CRISIS_RESOURCES, _no_counselor_available
from apps.users.models import CustomUser

pytestmark = pytest.mark.django_db


def client_for(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


def make_user(name, role='student', **extra):
    return CustomUser.objects.create_user(
        username=name, email=f'{name}@test.com', password='x', role=role, **extra)


@pytest.fixture
def profile(counselor_user):
    p = counselor_user.counselor_profile
    day = (timezone.localtime() + timedelta(days=2)).date()
    CounselorAvailabilitySlot.objects.create(
        counselor=p, day_of_week=day.weekday(), start_time=time(9, 0), end_time=time(12, 0))
    p.day = day
    return p


@pytest.fixture
def student(student_user):
    return client_for(student_user)


def times(client, profile):
    return client.get(f'/api/counselors/{profile.id}/times/?date={profile.day}').json()['times']


def book(client, profile, start, route='book', **extra):
    body = {'scheduled_at': start, 'session_type': 'video', **extra}
    if route == 'book':
        return client.post(f'/api/counselors/{profile.id}/book/', body, format='json')
    return client.post('/api/appointments/', {**body, 'counselor': str(profile.id)}, format='json')


# ---------- booking ----------------------------------------------------------------------

@pytest.mark.parametrize('route', ['book', 'appointments'])
def test_a_slot_can_only_be_booked_once(student, profile, route):
    start = times(student, profile)[0]
    assert book(student, profile, start, route).status_code == 201
    other = client_for(make_user('second'))
    again = book(other, profile, start, route)
    assert again.status_code == 400 and 'scheduled_at' in again.json()
    assert Appointment.objects.count() == 1


@pytest.mark.parametrize('route', ['book', 'appointments'])
def test_time_outside_hours_or_off_the_grid_is_refused(student, profile, route):
    first = timezone.datetime.fromisoformat(times(student, profile)[0])
    for bad in (first - timedelta(hours=2), first + timedelta(minutes=30), first + timedelta(hours=3),
                first + timedelta(days=1)):
        assert book(student, profile, bad.isoformat(), route).status_code == 400, bad
    assert not Appointment.objects.exists()


def test_same_instant_in_another_timezone_is_accepted(student, profile):
    first = timezone.datetime.fromisoformat(times(student, profile)[0])
    utc = first.astimezone(timezone.UTC if hasattr(timezone, 'UTC') else __import__('datetime').timezone.utc)
    assert book(student, profile, utc.isoformat()).status_code == 201


def test_odd_durations_are_refused(student, profile):
    start = times(student, profile)[0]
    for minutes in (0, 30, 180):
        assert book(student, profile, start, duration_minutes=minutes).status_code == 400


def test_cancelling_frees_the_slot(student, profile):
    start = times(student, profile)[0]
    booked = book(student, profile, start).json()
    assert start not in times(student, profile)
    r = student.patch(f"/api/appointments/{booked['id']}/", {'status': 'cancelled'}, format='json')
    assert r.status_code == 200
    assert start in times(student, profile)


def test_unavailable_counsellor_cannot_be_booked(student, profile):
    start = times(student, profile)[0]
    CounselorProfile.objects.filter(pk=profile.pk).update(is_available=False)
    assert times(student, profile) == []
    assert book(student, profile, start).status_code == 400


def test_booking_cannot_be_moved_or_revived_by_patch(student, profile, counselor_user):
    first, second = times(student, profile)[:2]
    booked = book(student, profile, first).json()
    url = f"/api/appointments/{booked['id']}/"
    counsellor = client_for(counselor_user)
    counsellor.patch(url, {'scheduled_at': second}, format='json')
    assert Appointment.objects.get().scheduled_at == timezone.datetime.fromisoformat(first)
    counsellor.patch(url, {'status': 'cancelled'}, format='json')
    assert counsellor.patch(url, {'status': 'confirmed'}, format='json').status_code == 403


def test_cannot_confirm_two_overlapping_sessions(profile, counselor_user, student_user):
    start = timezone.now() + timedelta(days=3)
    a, b = [Appointment.objects.create(student=student_user, counselor=profile, scheduled_at=start)
            for _ in range(2)]  # a double booking made before the check existed
    counsellor = client_for(counselor_user)
    assert counsellor.post(f'/api/appointments/{a.id}/confirm/').status_code == 200
    assert counsellor.post(f'/api/appointments/{b.id}/confirm/').status_code == 400


# ---------- verification -----------------------------------------------------------------

def test_unverified_counsellor_is_hidden_and_unbookable(student, profile):
    start = times(student, profile)[0]
    assert len(student.get('/api/counselors/').json()['results']) == 1
    CounselorProfile.objects.filter(pk=profile.pk).update(license_verified=False)
    assert student.get('/api/counselors/').json()['results'] == []
    assert student.get(f'/api/counselors/{profile.id}/').status_code == 404
    assert student.get(f'/api/counselors/{profile.id}/times/?date={profile.day}').status_code == 404
    assert book(student, profile, start).status_code == 404
    assert book(student, profile, start, 'appointments').status_code == 400
    assert _no_counselor_available() is True


def test_former_counsellor_leaves_the_directory(student, profile, counselor_user):
    counselor_user.role = 'student'
    counselor_user.save()
    assert student.get('/api/counselors/').json()['results'] == []


def test_role_set_by_hand_gets_a_working_unverified_workspace():
    user = make_user('byhand', role='counselor')
    c = client_for(user)
    assert c.get('/api/appointments/').status_code == 200
    dashboard = c.get('/api/counselors/dashboard/')
    assert dashboard.status_code == 200 and dashboard.json()['license_verified'] is False
    assert c.get('/api/counselors/me/').json()['license_verified'] is False
    assert c.get('/api/counselors/students/').status_code == 200
    # but no access to students who never chose them, and not listed
    assert c.get('/api/shadow/queue/').status_code == 403
    assert CounselorProfile.objects.get(user=user).license_verified is False


def test_counsellor_cannot_verify_themselves():
    c = client_for(make_user('selfv', role='counselor'))
    c.patch('/api/counselors/me/', {'license_verified': True}, format='json')
    assert CounselorProfile.objects.get().license_verified is False


# ---------- licence document -------------------------------------------------------------

def apply(client, content=b'%PDF-1.4 licence', name='licence.pdf'):
    body = {
        'licensing_body': 'Board', 'license_number': 'N-1', 'years_experience': 2,
        'specialties': ['Anxiety'], 'languages': ['English'], 'bio': 'Hello',
    }
    if content is not None:
        body['document'] = SimpleUploadedFile(name, content)
    return client.post('/api/counselors/apply/', body, format='multipart')


@pytest.mark.parametrize('content', [b'%PDF-1.7 x', b'\x89PNG\r\n\x1a\nx', b'\xff\xd8\xffx'])
def test_pdf_png_and_jpg_are_accepted_and_never_returned(student, content):
    r = apply(student, content)
    assert r.status_code == 201, r.content
    assert 'document' not in r.json()['application']
    assert bytes(CounselorApplication.objects.get().document_data) == content


@pytest.mark.parametrize('content', [None, b'<html><script>1</script>', b'MZ exe', b'%PDF-' + b'0' * (5 * 1024 * 1024)],
                         ids=['missing', 'html', 'exe', 'too-big'])
def test_bad_documents_are_refused(student, content):
    r = apply(student, content)
    assert r.status_code == 400 and 'document' in r.json()
    assert not CounselorApplication.objects.exists()


def test_only_admins_can_download_the_document(client, student, student_user):
    apply(student)
    application = CounselorApplication.objects.get()
    url = f'/admin/counselors/counselorapplication/{application.id}/document/'
    assert client.get(url).status_code == 302  # signed out: sent to the admin login
    client.force_login(student_user)
    assert client.get(url).status_code == 302
    staff = make_user('staffonly', role='admin', is_staff=True)  # staff without permission
    client.force_login(staff)
    assert client.get(url).status_code == 403
    client.force_login(CustomUser.objects.create_superuser('boss', 'boss@test.com', 'x'))
    r = client.get(url)
    assert r.status_code == 200 and r.content == b'%PDF-1.4 licence'
    assert r['Content-Disposition'].startswith('attachment') and r['X-Content-Type-Options'] == 'nosniff'
    change = client.get(f'/admin/counselors/counselorapplication/{application.id}/change/')
    assert url in change.content.decode()


# ---------- email ------------------------------------------------------------------------

def test_submission_emails_applicant_and_reviewers(student, student_user, admin_user, superadmin_user,
                                                   django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        assert apply(student).status_code == 201
    recipients = sorted(m.to[0] for m in mail.outbox)
    assert recipients == sorted([student_user.email, admin_user.email, superadmin_user.email])
    assert all(len(m.to) == 1 for m in mail.outbox)


def test_configured_review_inbox_wins(student, admin_user, settings, django_capture_on_commit_callbacks):
    settings.COUNSELLOR_REVIEW_EMAILS = ['review@test.com']
    with django_capture_on_commit_callbacks(execute=True):
        apply(student)
    assert 'review@test.com' in [m.to[0] for m in mail.outbox]
    assert admin_user.email not in [m.to[0] for m in mail.outbox]


@pytest.mark.parametrize('decide,word', [(approve_application, 'approved'), (reject_application, 'not approved')])
def test_decision_is_emailed(student, student_user, admin_user, decide, word, django_capture_on_commit_callbacks):
    apply(student)
    mail.outbox.clear()
    CounselorApplication.objects.update(review_note='Number did not match')
    with django_capture_on_commit_callbacks(execute=True):
        decide(CounselorApplication.objects.get().id, admin_user)
    assert [m.to for m in mail.outbox] == [[student_user.email]]
    assert word in mail.outbox[0].subject


def test_mail_failure_does_not_lose_the_application(student, monkeypatch, django_capture_on_commit_callbacks):
    def down(*args, **kwargs):
        raise OSError('smtp down')
    monkeypatch.setattr('apps.counselors.notifications.send_mail', down)
    with django_capture_on_commit_callbacks(execute=True):
        assert apply(student).status_code == 201
    assert CounselorApplication.objects.count() == 1


# ---------- admin accounts and audit trail -----------------------------------------------

def test_createsuperuser_is_a_super_admin():
    assert CustomUser.objects.create_superuser('root2', 'r@test.com', 'x').role == 'superadmin'


def test_role_change_in_django_admin_is_audited(client, student_user):
    boss = CustomUser.objects.create_superuser('boss', 'boss@test.com', 'x')
    client.force_login(boss)
    url = f'/admin/users/customuser/{student_user.pk}/change/'
    form = client.get(url).context['adminform'].form
    data = {}
    for name, field in form.fields.items():
        value = form.initial.get(name, field.initial)
        if name in ('date_joined', 'last_login', 'consent_given_at'):
            if value:
                local = timezone.localtime(value)
                data[f'{name}_0'], data[f'{name}_1'] = local.strftime('%Y-%m-%d'), local.strftime('%H:%M:%S')
        elif value not in (None, False, []) and name not in ('profile_photo', 'password'):
            data[name] = value
    data.update(role='counselor')
    data.pop('is_active')
    assert client.post(url, data).status_code == 302
    actions = {a.action: a for a in AuditLog.objects.filter(target_id=str(student_user.pk))}
    assert actions['role_changed'].metadata['from'] == 'student'
    assert actions['role_changed'].metadata['to'] == 'counselor'
    assert actions['role_changed'].actor == boss
    assert 'user_deactivated' in actions


# ---------- helplines --------------------------------------------------------------------

def test_helplines_match_the_verified_numbers():
    assert {r['country']: r['phone'] for r in CRISIS_RESOURCES} == {
        'Kenya': '+254 722 178 177', 'Nigeria': '0800 078 7746',
        'Ghana': '0800 678 678', 'South Africa': '0800 567 567',
    }


def test_turn_server_settings_reach_the_call_room(monkeypatch):
    import importlib
    monkeypatch.setenv('CALL_TURN_URL', 'turn:turn.example.com:3478')
    monkeypatch.setenv('CALL_TURN_USERNAME', 'u')
    monkeypatch.setenv('CALL_TURN_CREDENTIAL', 'c')
    base = importlib.reload(importlib.import_module('core.settings.base'))
    assert base.CALL_ICE_SERVERS[-1] == {'urls': ['turn:turn.example.com:3478'], 'username': 'u', 'credential': 'c'}
    monkeypatch.undo()
    importlib.reload(base)
