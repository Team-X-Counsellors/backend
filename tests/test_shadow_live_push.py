"""A broken live connection (e.g. Redis unreachable) must not fail anonymous chat requests."""
import pytest

from apps.shadow_chat import services
from apps.shadow_chat.models import AnonymousMessage, AnonymousSession


class _BrokenLayer:
    async def group_send(self, *args, **kwargs):
        raise ConnectionError('redis unreachable')


@pytest.fixture
def broken_live_push(monkeypatch):
    monkeypatch.setattr(services, 'get_channel_layer', lambda: _BrokenLayer())


def _start(client):
    data = client.post('/api/shadow/start/', {'topic': 'general'}, format='json').data
    return data['session_id'], {'HTTP_X_SHADOW_TOKEN': data['token']}


@pytest.mark.django_db
def test_message_is_accepted_when_live_push_fails(api_client, broken_live_push):
    session_id, auth = _start(api_client)
    response = api_client.post(f'/api/shadow/session/{session_id}/message/',
                               {'content': 'I am feeling so low'}, format='json', **auth)
    assert response.status_code == 201
    assert AnonymousMessage.objects.count() == 1


@pytest.mark.django_db
def test_end_and_delete_works_when_live_push_fails(api_client, broken_live_push):
    session_id, auth = _start(api_client)
    api_client.post(f'/api/shadow/session/{session_id}/message/', {'content': 'hello'}, format='json', **auth)
    response = api_client.delete(f'/api/shadow/session/{session_id}/', **auth)
    assert response.status_code == 204
    assert AnonymousMessage.objects.count() == 0
    assert AnonymousSession.objects.get(id=session_id).is_active is False
