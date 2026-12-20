import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.counselors.models import CounselorProfile


def _picture(size=(900, 600), fmt='JPEG', **save):
    out = io.BytesIO()
    Image.new('RGB', size, 'red').save(out, fmt, **save)
    return SimpleUploadedFile('me.jpg', out.getvalue(), content_type='image/jpeg')


@pytest.mark.django_db
def test_counsellor_uploads_views_and_removes_photo(counselor_client, counselor_user, api_client):
    exif = Image.Exif()
    exif[0x010F] = 'PhoneMaker'
    response = counselor_client.post('/api/counselors/me/photo/', {'photo': _picture(exif=exif)}, format='multipart')
    assert response.status_code == 200
    path = response.data['avatar']
    assert counselor_client.get('/api/counselors/me/').data['avatar'] == path

    CounselorProfile.objects.filter(user=counselor_user).update(license_verified=True)
    api_client.force_authenticate(user=None)
    served = api_client.get(path)
    assert served.status_code == 200 and served['Content-Type'] == 'image/jpeg'
    image = Image.open(io.BytesIO(served.content))
    assert image.size == (400, 400)
    assert not image.getexif()  # no camera or location data is passed on

    api_client.force_authenticate(user=counselor_user)
    assert api_client.delete('/api/counselors/me/photo/').status_code == 204
    assert api_client.get(path).status_code == 404


@pytest.mark.django_db
def test_unverified_counsellor_photo_is_not_public(counselor_client, counselor_user):
    CounselorProfile.objects.filter(user=counselor_user).update(license_verified=False)
    path = counselor_client.post('/api/counselors/me/photo/', {'photo': _picture()}, format='multipart').data['avatar']
    assert counselor_client.get(path).status_code == 404


@pytest.mark.django_db
def test_only_pictures_within_the_size_limit(counselor_client):
    for bad in (SimpleUploadedFile('a.jpg', b'%PDF-1.4 not a picture'),
                SimpleUploadedFile('b.jpg', b'\xff\xd8\xff' + b'0' * (5 * 1024 * 1024))):
        assert counselor_client.post('/api/counselors/me/photo/', {'photo': bad}, format='multipart').status_code == 400


@pytest.mark.django_db
def test_students_cannot_upload(student_client):
    response = student_client.post('/api/counselors/me/photo/', {'photo': _picture()}, format='multipart')
    assert response.status_code == 403
