import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.circle.models import AuditLog
from apps.counselors.applications import approve_application, reject_application
from apps.counselors.models import CounselorApplication, CounselorProfile
from apps.users.models import CustomUser

pytestmark = pytest.mark.django_db
URL = '/api/counselors/apply/'
DETAILS = {
    'licensing_body': 'Counsellors and Psychologists Board', 'license_number': 'CP-123',
    'years_experience': 4, 'specialties': ['Anxiety'], 'languages': ['English', 'Swahili'],
    'bio': 'I work with students.',
}
ACCOUNT = {
    'username': 'amina', 'email': 'amina@test.com', 'first_name': 'Amina', 'last_name': 'Otieno',
    'password': 'Str0ng-pass-9', 'password_confirm': 'Str0ng-pass-9', 'consent_given': True, 'age_confirmed': True,
}


@pytest.fixture
def student(student_user):
    c = APIClient()
    c.force_authenticate(user=student_user)
    return c


PDF = b'%PDF-1.4 test licence'


def details(**changes):
    """A fresh multipart body each time: an uploaded file can only be read once."""
    document = SimpleUploadedFile('licence.pdf', PDF, content_type='application/pdf')
    return {**DETAILS, 'document': document, **changes}


def test_signed_out_application_creates_student_only():
    r = APIClient().post(URL, {**ACCOUNT, **details(), 'role': 'counselor', 'status': 'approved'}, format='multipart')
    assert r.status_code == 201, r.json()
    assert r.json()['access']
    user = CustomUser.objects.get(email='amina@test.com')
    assert user.role == 'student'
    assert user.counselor_applications.get().status == 'pending'
    assert not CounselorProfile.objects.filter(user=user).exists()


def test_invalid_application_creates_no_account():
    r = APIClient().post(URL, {**ACCOUNT, **details(specialties=[])}, format='multipart')
    assert r.status_code == 400
    assert not CustomUser.objects.filter(email='amina@test.com').exists()


def test_signed_in_student_applies_once_and_sees_status(student):
    assert student.get(URL).json()['application'] is None
    assert student.post(URL, details(), format='multipart').status_code == 201
    assert student.post(URL, details(), format='multipart').status_code == 400
    assert student.get(URL).json()['application']['status'] == 'pending'


def test_counsellor_cannot_apply(counselor_client):
    assert counselor_client.post(URL, details(), format='multipart').status_code == 403


def test_status_needs_sign_in():
    assert APIClient().get(URL).status_code == 401


def test_approval_grants_access_and_is_audited(student, student_user, superadmin_user):
    student.post(URL, details(), format='multipart')
    application = CounselorApplication.objects.get()
    assert student.get('/api/counselors/dashboard/').status_code == 403
    assert approve_application(application.id, superadmin_user) is True
    assert approve_application(application.id, superadmin_user) is False
    student_user.refresh_from_db()
    assert student_user.role == 'counselor'
    assert student_user.counselor_profile.license_verified is True
    assert AuditLog.objects.filter(action='role_changed', actor=superadmin_user).count() == 1
    assert student.get('/api/counselors/dashboard/').status_code == 200


def test_rejection_keeps_student_and_allows_reapplying(student, student_user, admin_user):
    student.post(URL, details(), format='multipart')
    assert reject_application(CounselorApplication.objects.get().id, admin_user) is True
    student_user.refresh_from_db()
    assert student_user.role == 'student'
    assert student.post(URL, details(), format='multipart').status_code == 201


def test_admin_screen_approve_action(client, student, student_user):
    student.post(URL, details(), format='multipart')
    boss = CustomUser.objects.create_superuser(username='root', email='root@test.com', password='x')
    client.force_login(boss)
    page = '/admin/counselors/counselorapplication/'
    assert client.get(page).status_code == 200
    application = CounselorApplication.objects.get()
    assert client.get(f'{page}{application.id}/change/').status_code == 200
    client.post(page, {'action': 'approve', '_selected_action': [str(application.id)]})
    student_user.refresh_from_db()
    assert student_user.role == 'counselor'
