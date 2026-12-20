import pytest

from api.services.jalibot_service import JalibotService
from apps.shadow_chat.models import AnonymousSession
from apps.users.models import CustomUser


@pytest.mark.parametrize('text', [
    'I don\u2019t want to live', 'I can\u2019t go on', 'I CAN\u2018T GO ON', 'i want to\n  die',
])
@pytest.mark.django_db
def test_phone_typing_is_still_flagged(api_client, text):
    data = api_client.post('/api/shadow/start/', {'topic': 'general'}, format='json').data
    api_client.post(f"/api/shadow/session/{data['session_id']}/message/", {'content': text},
                    format='json', HTTP_X_SHADOW_TOKEN=data['token'])
    assert AnonymousSession.objects.get(id=data['session_id']).crisis_flagged
    assert JalibotService().detect_crisis(text)[0]


def _google(monkeypatch, settings, email):
    settings.GOOGLE_CLIENT_ID = 'test.apps.googleusercontent.com'
    monkeypatch.setattr('google.oauth2.id_token.verify_oauth2_token', lambda *a, **k: {
        'iss': 'accounts.google.com', 'sub': 'owner-sub', 'email': email, 'email_verified': True})


@pytest.mark.django_db
def test_google_owner_takes_back_a_pre_registered_account(api_client, monkeypatch, settings):
    CustomUser.objects.create_user(username='intruder', email='owner@example.com', password='Intruder-pass-1')
    login = {'username': 'owner@example.com', 'password': 'Intruder-pass-1'}
    old = api_client.post('/api/auth/login/', login, format='json').data
    _google(monkeypatch, settings, 'owner@example.com')

    assert api_client.post('/api/auth/google/', {'credential': 'x'}, format='json').status_code == 200
    assert api_client.post('/api/auth/login/', login, format='json').status_code == 401
    assert api_client.post('/api/auth/refresh/', {'refresh': old['refresh']}, format='json').status_code == 401


@pytest.mark.django_db
def test_admin_keeps_password_when_linking_google(api_client, monkeypatch, settings, admin_user):
    admin_user.set_password('Admin-pass-1')
    admin_user.save()
    _google(monkeypatch, settings, admin_user.email)
    api_client.post('/api/auth/google/', {'credential': 'x'}, format='json')
    admin_user.refresh_from_db()
    assert admin_user.google_sub == 'owner-sub' and admin_user.check_password('Admin-pass-1')
