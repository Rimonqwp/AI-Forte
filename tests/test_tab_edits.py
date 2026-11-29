"""Hand corrections to a finished tab: saved per embellishment version, validated, and cleared by an empty save."""
import json

import pytest

pytest.importorskip('fastapi')


@pytest.fixture
def client(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from workbench import jobs, main, remote

    monkeypatch.setattr(main, 'load_env', lambda path=None: None)
    monkeypatch.setattr(jobs, 'RUNTIME', tmp_path)
    monkeypatch.setattr(jobs.Store.__init__, '__defaults__', (tmp_path,))
    monkeypatch.setattr(jobs.Runner, 'recover', lambda self: None)
    monkeypatch.setattr(remote, 'config', lambda target='gpu': None)
    for job_id, state in (('donejob', 'done'), ('busyjob', 'running')):
        (tmp_path/job_id).mkdir()
        (tmp_path/job_id/'job.json').write_text(json.dumps({'id': job_id, 'state': state, 'created_at': 1, 'options': {}}), encoding='utf-8')
    with TestClient(main.app) as test_client:
        yield test_client, tmp_path


NOTE = {'step': 14, 'string': 1, 'fret': 8, 'steps': 10, 'pitch': 75, 'role': 'melody', 'source': 'piano',
        'tech': None, 'vibrato': False, 'manual': True}


def test_edits_round_trip_per_version(client):
    api, root = client
    url = '/api/workbench/jobs/donejob/edits/'
    assert api.get(url+'final').json() == {'remove': [], 'add': [], 'updated_at': None}
    saved = api.put(url+'final', json={'remove': ['14:1', '14:1'], 'add': [NOTE, dict(NOTE, step=3, string=2, fret=6)]})
    assert saved.status_code == 200
    body = api.get(url+'final').json()
    assert body['remove'] == ['14:1']
    assert [(n['step'], n['string'], n['fret']) for n in body['add']] == [(3, 2, 6), (14, 1, 8)]
    assert body['updated_at']
    # Each embellishment version keeps its own corrections.
    assert api.get(url+'rules').json()['add'] == []
    assert api.get(url+'claude-opus-5-5').json()['add'] == []
    # Saving nothing removes the file.
    assert api.put(url+'final', json={'remove': [], 'add': []}).status_code == 200
    assert not (root/'donejob'/'arrangement'/'edits'/'final.json').exists()


@pytest.mark.parametrize('body', [
    {'remove': ['14'], 'add': []},
    {'remove': ['a:b'], 'add': []},
    {'remove': [], 'add': [dict(NOTE, fret=25)]},
    {'remove': [], 'add': [dict(NOTE, string=7)]},
    {'remove': [], 'add': [dict(NOTE, role='lead')]},
    {'remove': [], 'add': [dict(NOTE, extra=1)]},
    {'remove': [], 'add': [NOTE, dict(NOTE, fret=3)]},
])
def test_invalid_edits_are_refused(client, body):
    api, _ = client
    assert api.put('/api/workbench/jobs/donejob/edits/final', json=body).status_code == 422


def test_edits_need_a_finished_job_and_a_known_version(client):
    api, _ = client
    assert api.get('/api/workbench/jobs/busyjob/edits/final').status_code == 409
    assert api.get('/api/workbench/jobs/donejob/edits/../job').status_code == 404
    assert api.get('/api/workbench/jobs/donejob/edits/bogus').status_code == 404
    assert api.get('/api/workbench/jobs/missing/edits/final').status_code == 404
