"""Admin-edited embellishment models and transcription devices (workbench/settings.py)."""
import pytest
from fastapi.testclient import TestClient

from workbench import admin, embellish, jobs, main, remote, settings


@pytest.fixture
def client(monkeypatch, tmp_path):
    for name in ('WORKBENCH_OPUS_KEY', 'WORKBENCH_GEMINI_KEY', 'WORKBENCH_RELAY_KEY', 'HAPPYAPI_KEY'):
        monkeypatch.delenv(name, raising=False)
    env = tmp_path/'.env'
    env.write_text('# kept\nOTHER=1\n', encoding='utf-8')
    monkeypatch.setattr(main, 'ENV', env)
    monkeypatch.setattr(main, 'load_env', lambda: None)
    monkeypatch.setattr(jobs, 'RUNTIME', tmp_path)
    monkeypatch.setattr(jobs.Store.__init__, '__defaults__', (tmp_path,))
    monkeypatch.setattr(remote, 'find', lambda target, max_age=5., wait=True: {
        'available': True, 'detail': 'RTX 5090 · 空闲', 'device': {'name': 'RTX 5090', 'memory_gb': 32},
        'transcribers': ['muscriptor-large']})
    monkeypatch.setattr(remote, 'config', lambda target='gpu': {'urls': ['http://x'], 'token': 't'})
    main.app.dependency_overrides[admin.require_admin] = lambda: {'uid': 'admin'}
    with TestClient(main.app) as c:
        c.env = env
        yield c
    main.app.dependency_overrides.clear()


def models_body(view, **changes):
    items = [{k: m[k] for k in ('id', 'model', 'label', 'endpoint', 'enabled')} for m in view['models']]
    return {'models': items, 'rules': view['rules'], 'default_arranger': view['default_arranger'], **changes}


def test_defaults_match_the_built_in_lists(client):
    view = client.get('/api/workbench/admin/settings').json()
    assert [m['id'] for m in view['models']] == ['claude-opus-5-5', 'gemini-4-argon', 'gemini-4-carbon', 'gemini-4-hydrogen']
    assert view['default_arranger'] == 'claude-opus-5-5' and view['default_device'] == 'gcp'
    assert [d['id'] for d in view['devices']] == ['mac', 'gpu', 'cloud', 'gcp']
    assert settings.endpoint_url(embellish.ENDPOINT) == embellish.ENDPOINT


def test_models_can_be_added_renamed_hidden_and_made_default(client):
    view = client.get('/api/workbench/admin/settings').json()
    body = models_body(view)
    body['models'][1]['enabled'] = False
    body['models'][0]['label'] = 'Opus 主力'
    body['models'].append({'model': 'gpt-6-mini', 'label': 'GPT 6 Mini', 'endpoint': 'https://relay.example.com/v1',
                           'enabled': True, 'api_key': 'sk-new-secret-1234'})
    saved = client.put('/api/workbench/admin/settings/models', json=body)
    assert saved.status_code == 200, saved.text
    assert 'sk-new-secret' not in saved.text
    new = next(m for m in saved.json()['models'] if m['model'] == 'gpt-6-mini')
    assert new['id'] == 'gpt-6-mini' and new['key_set'] and new['key_env'] == 'WORKBENCH_MODEL_KEY_GPT_6_MINI'
    assert 'WORKBENCH_MODEL_KEY_GPT_6_MINI=sk-new-secret-1234' in client.env.read_text(encoding='utf-8')
    assert 'OTHER=1' in client.env.read_text(encoding='utf-8')

    body = models_body(saved.json(), default_arranger='gpt-6-mini')
    assert client.put('/api/workbench/admin/settings/models', json=body).status_code == 200

    health = client.get('/api/workbench/health').json()
    ids = [a['id'] for a in health['arrangers']]
    assert 'gemini-4-argon' not in ids and 'gpt-6-mini' in ids and ids[-1] == 'rules'
    assert next(a for a in health['arrangers'] if a['default'])['id'] == 'gpt-6-mini'
    assert next(a for a in health['arrangers'] if a['id'] == 'claude-opus-5-5')['label'] == 'Opus 主力（中转站）'
    assert main.relay_keys()['gpt-6-mini'] == 'sk-new-secret-1234'
    assert 'sk-new-secret' not in client.get('/api/workbench/health').text

    assert embellish.MODELS['gpt-6-mini']['model'] == 'gpt-6-mini'
    assert settings.endpoint_url(embellish.MODELS['gpt-6-mini']['endpoint']) == 'https://relay.example.com/v1/chat/completions'


def test_disabled_default_and_hidden_everything_are_rejected(client):
    view = client.get('/api/workbench/admin/settings').json()
    body = models_body(view)
    body['models'][0]['enabled'] = False
    assert client.put('/api/workbench/admin/settings/models', json=body).status_code == 422
    for item in body['models']:
        item['enabled'] = False
    body['rules'] = {'label': '规则', 'enabled': False}
    assert client.put('/api/workbench/admin/settings/models', json=body).status_code == 422


def test_a_new_model_never_overwrites_a_shared_key(client):
    client.env.write_text('WORKBENCH_GEMINI_KEY=shared-gemini\n', encoding='utf-8')
    view = client.get('/api/workbench/admin/settings').json()
    body = models_body(view)
    body['models'][2]['api_key'] = 'carbon-only-key-123'
    saved = client.put('/api/workbench/admin/settings/models', json=body).json()
    carbon = next(m for m in saved['models'] if m['id'] == 'gemini-4-carbon')
    argon = next(m for m in saved['models'] if m['id'] == 'gemini-4-argon')
    assert carbon['key_env'] == 'WORKBENCH_MODEL_KEY_GEMINI_4_CARBON' and argon['key_env'] == 'WORKBENCH_GEMINI_KEY'
    keys = main.relay_keys()
    assert keys['gemini-4-argon'] == 'shared-gemini' and keys['gemini-4-carbon'] == 'carbon-only-key-123'


def test_devices_can_be_added_hidden_and_made_default(client):
    view = client.get('/api/workbench/admin/settings').json()
    items = [{k: d[k] for k in ('id', 'kind', 'label', 'enabled')} for d in view['devices']]
    items[1]['enabled'] = False
    items.append({'kind': 'worker', 'label': 'RTX 5090 工作站', 'url': 'http://192.168.1.50:8011/',
                  'token': 'worker-token-abcdefghijkl', 'enabled': True})
    saved = client.put('/api/workbench/admin/settings/devices', json={'devices': items, 'default_device': 'mac'})
    assert saved.status_code == 200, saved.text
    assert 'worker-token' not in saved.text
    added = saved.json()['devices'][-1]
    assert added['id'].startswith('dev-') and added['token_set'] and added['url'] == 'http://192.168.1.50:8011'

    items = [{k: d[k] for k in ('id', 'kind', 'label', 'enabled')} | ({'url': d['url']} if d['kind'] == 'worker' else {})
             for d in saved.json()['devices']]
    saved = client.put('/api/workbench/admin/settings/devices', json={'devices': items, 'default_device': added['id']})
    assert saved.status_code == 200, saved.text

    health = client.get('/api/workbench/health').json()
    ids = [d['id'] for d in health['devices']]
    assert 'gpu' not in ids and added['id'] in ids
    assert next(d for d in health['devices'] if d['default'])['id'] == added['id']
    assert added['id'] in remote.TARGETS and remote.LABELS[added['id']] == 'RTX 5090 工作站'

    # Built-in devices can only be hidden; removing a custom one also removes its token from .env.
    assert client.put('/api/workbench/admin/settings/devices',
                      json={'devices': items[1:], 'default_device': added['id']}).status_code == 422
    saved = client.put('/api/workbench/admin/settings/devices', json={'devices': items[:-1], 'default_device': 'mac'})
    assert saved.status_code == 200
    assert 'WORKBENCH_DEVICE_TOKEN_' not in client.env.read_text(encoding='utf-8')


def test_jobs_reject_hidden_choices(client):
    view = client.get('/api/workbench/admin/settings').json()
    body = models_body(view)
    body['models'][3]['enabled'] = False
    client.put('/api/workbench/admin/settings/models', json=body)
    response = client.post('/api/workbench/jobs', json={'url': 'https://youtu.be/x', 'arranger': 'gemini-4-hydrogen'})
    assert response.status_code == 422 and '停用' in response.json()['detail']
