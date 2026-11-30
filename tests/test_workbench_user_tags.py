"""Persistent custom user labels and their administrator-only API."""
from concurrent.futures import ThreadPoolExecutor
import json

import pytest
from fastapi.testclient import TestClient

from workbench import admin, jobs, main, user_tags


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(main, 'load_env', lambda: None)
    monkeypatch.setattr(jobs.Store.__init__, '__defaults__', (tmp_path,))
    monkeypatch.setattr(main, 'devices', lambda: [])
    monkeypatch.setattr(main, 'relay_keys', lambda: {})
    monkeypatch.setattr(admin, 'fetch_catalog', lambda force=False: ({'songs': [], 'versions': []}, None))
    monkeypatch.setattr(admin, '_list_uploads', lambda: [])
    raw = [{'localId': uid, 'email': f'{uid}@example.test', 'displayName': uid,
            'customAttributes': json.dumps({'level': 9, 'unrelated': True})} for uid in ('member', 'other')]
    calls = []

    def identity(method, path, *, payload=None, **kwargs):
        calls.append((method, path, payload))
        assert method == 'POST' and path == 'accounts:lookup', 'Tags must never update Firebase roles or claims'
        return {'users': [user for user in raw if user['localId'] in payload['localId']]}

    monkeypatch.setattr(admin, '_identity_call', identity)
    monkeypatch.setattr(admin, 'fetch_firebase_users', lambda force=False: ([admin._format_user(user) for user in raw], None))
    main.app.dependency_overrides[admin.require_admin] = lambda: {'uid': 'administrator'}
    try:
        with TestClient(main.app) as test_client:
            test_client.root = tmp_path
            test_client.identity_calls = calls
            yield test_client
    finally:
        main.app.dependency_overrides.clear()


def create(client, name='音乐导师', color='purple'):
    response = client.post('/api/workbench/admin/tags', json={'name': name, 'color': color})
    assert response.status_code == 201, response.text
    return response.json()


def assign(client, uid, tags):
    return client.put(f'/api/workbench/admin/users/{uid}/tags', json={'tag_ids': [tag['id'] for tag in tags]})


def test_shared_tags_persist_and_appear_in_overview_without_changing_permissions(client):
    tag = create(client)
    assert assign(client, 'member', [tag]).json()['custom_tags'] == [tag]
    assert assign(client, 'other', [tag]).status_code == 200
    assert user_tags.for_user(user_tags.snapshot(jobs.Store(client.root).root), 'member') == [tag]
    overview = client.get('/api/workbench/admin/overview').json()
    assert overview['user_tags'] == [tag]
    assert len(overview['users']) == 2
    for user in overview['users']:
        assert user['custom_tags'] == [tag]
        assert not user['is_admin'] and not user['built_in_admin']
        assert user['custom_claims'] == {'level': 9, 'unrelated': True}
    assert assign(client, 'member', []).json()['custom_tags'] == []
    assert user_tags.for_user(user_tags.snapshot(client.root), 'other') == [tag]


def test_rename_preserves_assignment_and_delete_removes_all_references(client):
    tag = create(client)
    for uid in ('member', 'other'):
        assert assign(client, uid, [tag]).status_code == 200
    updated = client.patch(f"/api/workbench/admin/tags/{tag['id']}", json={'name': '创作成员', 'color': 'teal'}).json()
    assert updated == {**tag, 'name': '创作成员', 'color': 'teal'}
    assert user_tags.for_user(user_tags.snapshot(client.root), 'other') == [updated]
    assert client.delete(f"/api/workbench/admin/tags/{tag['id']}").status_code == 200
    assert client.get('/api/workbench/admin/tags').json() == {'tags': []}
    assert user_tags.snapshot(client.root)['assignments'] == {}


@pytest.mark.parametrize('body', [
    {'name': ''}, {'name': '   '}, {'name': '长' * 25}, {'name': '隐藏\n换行'},
    {'name': '标签', 'color': '#ffffff'}, {'name': '标签', 'admin': True},
])
def test_invalid_tags_cannot_modify_storage(client, body):
    assert client.post('/api/workbench/admin/tags', json=body).status_code == 422
    assert not (client.root / 'user_tags.json').exists()


def test_duplicate_names_and_rename_collision_are_rejected(client):
    tag = create(client, 'VIP')
    assert client.post('/api/workbench/admin/tags', json={'name': ' ＶＩＰ '}).status_code == 409
    other = create(client, '成员')
    assert client.patch(f"/api/workbench/admin/tags/{other['id']}", json={'name': 'vip'}).status_code == 409
    assert client.get('/api/workbench/admin/tags').json()['tags'] == [tag, other]


def test_missing_user_tag_and_assignment_limits_are_validated(client):
    tag = create(client)
    assert assign(client, 'missing-user', [tag]).status_code == 404
    assert assign(client, 'member', [{'id': 'missing-tag'}]).status_code == 404
    assert client.patch('/api/workbench/admin/tags/missing', json={'name': '新名'}).status_code == 404
    assert client.delete('/api/workbench/admin/tags/missing').status_code == 404
    tags = [tag] + [create(client, f'标签{i}') for i in range(20)]
    assert assign(client, 'member', tags).status_code == 422
    assert user_tags.snapshot(client.root)['assignments'] == {}
    assert assign(client, 'member', tags[:20]).status_code == 200
    assert client.put('/api/workbench/admin/users/member/tags', json={'tag_ids': [], 'admin': True}).status_code == 422


def test_duplicate_assignment_ids_are_deduplicated(client):
    tag = create(client)
    assert assign(client, 'member', [tag, tag]).json()['custom_tags'] == [tag]


def test_concurrent_creates_preserve_all_tags(client):
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(lambda i: user_tags.create(client.root, f'标签{i}', 'sage'), range(18)))
    tags = user_tags.snapshot(client.root)['tags']
    assert len(tags) == len({tag['id'] for tag in tags}) == 18


def test_corrupt_storage_is_reported_without_overwriting_it(client):
    path = client.root / 'user_tags.json'
    path.write_text('{broken', encoding='utf-8')
    assert client.get('/api/workbench/admin/tags').status_code == 503
    assert client.post('/api/workbench/admin/tags', json={'name': '成员'}).status_code == 503
    assert path.read_text(encoding='utf-8') == '{broken'


@pytest.mark.parametrize('status', [401, 403])
def test_all_tag_endpoints_require_administrator_access(client, monkeypatch, status):
    main.app.dependency_overrides.pop(admin.require_admin)
    if status == 403:
        monkeypatch.setattr(admin, 'verify_bearer', lambda request: {'sub': 'member', 'email': 'member@example.test'})
        monkeypatch.setattr(admin, 'admin_emails', lambda: set())
    for method, path, body in [
        ('GET', '/tags', None), ('POST', '/tags', {'name': '成员'}),
        ('PATCH', '/tags/unknown', {'name': '成员'}), ('DELETE', '/tags/unknown', None),
        ('PUT', '/users/member/tags', {'tag_ids': []}),
    ]:
        response = client.request(method, '/api/workbench/admin' + path, **({'json': body} if body is not None else {}))
        assert response.status_code == status
    assert not client.identity_calls
    assert not (client.root / 'user_tags.json').exists()
