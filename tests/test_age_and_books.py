import pytest
from django.core.management import call_command

from apps.library.models import Resource
from apps.users.models import CustomUser

SIGNUP = {'username': 'newstudent', 'email': 'new@example.com', 'consent_given': True,
          'password': 'Str0ng-pass-93', 'password_confirm': 'Str0ng-pass-93'}


@pytest.mark.django_db
def test_sign_up_needs_an_age_confirmation(api_client):
    refused = api_client.post('/api/auth/register/', SIGNUP, format='json')
    assert refused.status_code == 400 and 'age_confirmed' in refused.data
    accepted = api_client.post('/api/auth/register/', {**SIGNUP, 'age_confirmed': True}, format='json')
    assert accepted.status_code == 201
    assert CustomUser.objects.get(email='new@example.com').age_confirmed_at


@pytest.mark.django_db
def test_new_google_account_needs_an_age_confirmation(api_client, monkeypatch, settings):
    settings.GOOGLE_CLIENT_ID = 'test.apps.googleusercontent.com'
    monkeypatch.setattr('google.oauth2.id_token.verify_oauth2_token', lambda *a, **k: {
        'iss': 'accounts.google.com', 'sub': 's1', 'email': 'g@example.com', 'email_verified': True})
    body = {'credential': 'x', 'consent_given': True}
    assert api_client.post('/api/auth/google/', body, format='json').status_code == 428
    assert api_client.post('/api/auth/google/', {**body, 'age_confirmed': True}, format='json').status_code == 201


@pytest.mark.django_db
def test_seeded_books_stay_hidden_until_reviewed(student_client):
    call_command('seed_books')
    call_command('seed_books')
    assert Resource.objects.filter(resource_type='book').count() == 8

    def titles():
        data = student_client.get('/api/library/').data
        return [r['title'] for r in data.get('results', data)]

    assert titles() == []
    Resource.objects.filter(title='College Success').update(is_published=True)
    assert titles() == ['College Success']
