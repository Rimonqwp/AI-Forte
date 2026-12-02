"""Batch editing of users from the admin console: tags, level, account status and admin role."""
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
    users = {uid: {'localId': uid, 'email': f'{uid}@example.test', 'displayName': uid,
                   'providerUserInfo': [{'providerId': 'password'}],
                   'customAttributes': json.dumps({'level': 3})}
             for uid in ('administrator', 'alpha', 'beta')}

    def identity(method, path, *, payload=None, **kwargs):
        if path == 'accounts:lookup':
            return {'users': [users[uid] for uid in payload['localId'] if uid in users]}
        assert path == 'accounts:update'
        user = users[payload['localId']]
        if 'disableUser' in payload:
            user['disabled'] = payload['disableUser']
        if 'customAttributes' in payload:
            user['customAttributes'] = payload['customAttributes']
        return {}

    monkeypatch.setattr(admin, '_identity_call', identity)
    main.app.dependency_overrides[admin.require_admin] = lambda: {'uid': 'administrator'}
    try:
        with TestClient(main.app) as test_client:
            test_client.root = tmp_path
            test_client.users = users
            yield test_client
    finally:
        main.app.dependency_overrides.clear()


def tag(client, name):
    response = client.post('/api/workbench/admin/tags', json={'name': name})
    assert response.status_code == 201, response.text
    return response.json()['id']


def batch(client, **body):
    return client.post('/api/workbench/admin/users/batch', json=body)


def claims(client, uid):
    return json.loads(client.users[uid]['customAttributes'])


def test_tags_are_added_and_removed_for_every_selected_user(client):
    keep, drop, new = tag(client, '保留'), tag(client, '移除'), tag(client, '新增')
    user_tags.assign(client.root, 'alpha', [keep, drop])
    response = batch(client, uids=['alpha', 'beta'], add_tag_ids=[new], remove_tag_ids=[drop])
    assert response.status_code == 200, response.text
    assert response.json() == {'updated': 2, 'failed': []}
    assignments = user_tags.snapshot(client.root)['assignments']
    assert assignments == {'alpha': [keep, new], 'beta': [new]}


def test_tag_changes_are_all_or_nothing(client):
    ids = [tag(client, f'标签{i}') for i in range(21)]
    user_tags.assign(client.root, 'alpha', ids[:20])
    response = batch(client, uids=['alpha', 'beta'], add_tag_ids=[ids[20]])
    assert response.status_code == 422 and '1 位用户' in response.json()['detail']
    assert 'beta' not in user_tags.snapshot(client.root)['assignments']
    assert batch(client, uids=['alpha'], add_tag_ids=[ids[0]], remove_tag_ids=[ids[0]]).status_code == 422
    assert batch(client, uids=['alpha'], add_tag_ids=['missing']).status_code == 404


def test_account_changes_apply_per_user_and_report_refusals(client):
    response = batch(client, uids=['administrator', 'alpha', 'beta'], level=12, disabled=True)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['updated'] == 2
    assert [item['uid'] for item in result['failed']] == ['administrator']
    assert client.users['alpha']['disabled'] and client.users['beta']['disabled']
    assert not client.users['administrator'].get('disabled')
    assert claims(client, 'alpha')['level'] == 12

    assert batch(client, uids=['alpha', 'beta'], admin=True).json() == {'updated': 2, 'failed': []}
    assert claims(client, 'beta') == {'level': 12, 'admin': True}


def test_requests_without_changes_or_with_unknown_users_are_rejected(client):
    assert batch(client, uids=['alpha']).status_code == 422
    assert batch(client, uids=[], level=4).status_code == 422
    assert batch(client, uids=['alpha'], level=100).status_code == 422
    assert batch(client, uids=['alpha', 'ghost'], level=4).status_code == 404
    assert claims(client, 'alpha') == {'level': 3}


@pytest.mark.parametrize('status', [401, 403])
def test_batch_requires_administrator_access(client, monkeypatch, status):
    main.app.dependency_overrides.pop(admin.require_admin)
    if status == 403:
        monkeypatch.setattr(admin, 'verify_bearer', lambda request: {'sub': 'alpha', 'email': 'alpha@example.test'})
        monkeypatch.setattr(admin, 'admin_emails', lambda: set())
    assert batch(client, uids=['alpha'], level=4).status_code == status
