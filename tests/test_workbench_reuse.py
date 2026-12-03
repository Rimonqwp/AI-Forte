"""One link, one conversion: reuse across accounts, the list of versions, and drafts that stay private."""
import json

import pytest

pytest.importorskip('fastapi')

VID = 'dQw4w9WgXcQ'
URLS = [f'https://www.youtube.com/watch?v={VID}', f'https://youtu.be/{VID}?si=abc', f'https://m.youtube.com/watch?v={VID}&t=42s',
        f'https://www.youtube.com/watch?utm_source=x&v={VID}&list=PL1', f'https://music.youtube.com/watch?v={VID}',
        f'https://www.youtube.com/shorts/{VID}', f'https://www.youtube.com/embed/{VID}', f'https://www.youtube.com/v/{VID}']
A, B = {'Authorization': 'Bearer alice'}, {'Authorization': 'Bearer bob'}


def tab(fret=1):
    return {'format': 'guitar-tab-v1', 'capo': 0, 'bpm': 120, 'step_seconds': .125, 't0': 0, 'bars': 1, 'chords': ['C', 'C'], 'beats': [],
            'estimated_halves': [], 'events': [{'step': 0, 'string': 5, 'fret': fret, 'pitch': 45+fret, 'role': 'bass', 'steps': 4,
                                                'source': None, 'tech': None, 'vibrato': False}]}


def piano(mode, level=None, pitch=60):
    return {'format': 'piano-score-v1', 'mode': mode, 'level_id': level, 'bpm': 120, 'step_seconds': .125, 't0': 0, 'bars': 1, 'fifths': 0,
            'chords': ['C', 'C'], 'beats': [], 'pedals': [], 'notes': [
                {'step': 0, 'steps': 4, 'pitch': pitch, 'hand': 'R', 'role': 'melody', 'velocity': 80, 'source': None}]}


@pytest.fixture
def api(monkeypatch, tmp_path):
    from fastapi import HTTPException
    from fastapi.testclient import TestClient
    from workbench import admin, jobs, main, media, piano_cloud, remote

    monkeypatch.setattr(main, 'load_env', lambda path=None: None)
    monkeypatch.setattr(jobs.Store.__init__, '__defaults__', (tmp_path,))
    monkeypatch.setattr(jobs.Runner, 'recover', lambda self: None)
    monkeypatch.setattr(jobs.Runner, 'submit', lambda self, job_id, key=None: None)
    monkeypatch.setattr(remote, 'config', lambda target='gpu': None)
    monkeypatch.setattr(piano_cloud, 'find', lambda: {'detail': 'ok'})
    monkeypatch.setattr(main, '_viewers', {})

    def verify(request):
        uid = request.headers.get('authorization', '').removeprefix('Bearer ')
        if uid not in ('alice', 'bob', 'guest'):
            raise HTTPException(401, '登录凭证无效。')
        return {'uid': uid, 'sub': uid, 'name': uid, 'firebase': {'sign_in_provider': 'anonymous' if uid == 'guest' else 'password'}}

    monkeypatch.setattr(admin, 'verify_bearer', verify)
    monkeypatch.setattr(media, 'fetch_info', lambda url: {
        'source': 'youtube', 'video_id': media.video_id(url), 'title': '歌', 'allowed': True, 'reason': '', 'suggestion': {'title': '歌', 'artist': '甲'}})
    with TestClient(main.app) as client:
        yield client, tmp_path, main.app.state.store


def add(store, job_id, state='done', instrument='piano', owner='alice', source='youtube', vid=VID, created=1, **extra):
    from workbench import jobs
    job = {'id': job_id, 'state': state, 'created_at': created, 'video': {'source': source, 'video_id': vid, 'title': '歌', 'suggestion': {'title': '歌'}},
           'options': {'instrument': instrument, 'arranger': 'rules', 'transcriber': 'muscriptor-large', 'model_review': True}, 'owner_uid': owner, **extra}
    store.save(job)
    folder = store.folder(job_id)
    if state == 'done' and instrument == 'piano':
        for level in ('', 'easy', 'hard'):
            out = folder/'arrangement'/'piano'/'solo'/level
            jobs.write_json(out/'tab.json', piano('solo', level or None))
            jobs.write_json(out/'check.json', {'ok': True})
    if state == 'done' and instrument == 'guitar':
        for name, fret in (('final', 1), ('plain', 2)):
            jobs.write_json(folder/'arrangement'/name/'tab.json', dict(tab(fret), level=3))
            jobs.write_json(folder/'arrangement'/name/'check.json', {'ok': True})
        jobs.write_json(folder/'arrangement'/'final'/'embellish.json', {'status': 'rules', 'model': None, 'candidates': []})
    return job


def source(client, url=URLS[0]):
    return client.get('/api/workbench/source', params={'url': url})


def test_every_form_of_a_link_is_one_source(api):
    client, _, store = api
    add(store, 'pianodone')
    assert [source(client, url).json()['done'] for url in URLS] == ['pianodone']*len(URLS)
    assert source(client, 'https://youtu.be/aaaaaaaaaaa').json() == {'platform': 'youtube', 'video_id': 'aaaaaaaaaaa', 'done': None, 'active': None, 'title': None}
    assert source(client, 'https://example.com/watch?v='+VID).status_code == 400


def test_a_job_counts_as_finished_only_when_its_score_loads(api):
    client, _, store = api
    add(store, 'broken')
    for path in store.folder('broken').rglob('tab.json'):
        path.write_text('{')
    add(store, 'failedjob', state='failed', created=5)
    assert (source(client).json()['done'], source(client).json()['active']) == (None, None)
    add(store, 'runningjob', state='running', created=2)
    add(store, 'queuedjob', state='queued', created=3)
    assert source(client).json()['active'] == 'runningjob'


def test_private_uploads_are_not_reused_across_accounts(api):
    client, _, store = api
    up = 'up'+'0'*18
    add(store, 'up1', source='upload', vid=up)
    add(store, 'up2', source='upload', vid=up, owner='bob', instrument='guitar', created=2)
    labels = [item['label'] for item in client.get('/api/workbench/jobs/up1/versions').json()['items']]
    assert labels and all(label.startswith('钢琴') for label in labels)


def test_the_same_conversion_is_not_started_twice(api):
    client, _, store = api
    ask = {'url': URLS[0], 'instrument': 'piano', 'arranger': 'rules'}
    first = client.post('/api/workbench/jobs', json=ask, headers=A)
    assert first.status_code == 201 and first.json()['owner_uid'] == 'alice'
    second = client.post('/api/workbench/jobs', json=dict(ask, url=URLS[1]), headers=B)
    assert second.status_code == 200 and second.json()['reused'] and second.json()['id'] == first.json()['id']
    assert client.post('/api/workbench/jobs', json=dict(ask, url=URLS[1], again=True), headers=B).status_code == 201
    store.update(first.json()['id'], lambda job: job.update(state='failed'))
    guitar = client.post('/api/workbench/jobs', json=dict(ask, instrument='guitar', device='mac'), headers=B)
    assert guitar.status_code == 201
    again = client.post('/api/workbench/jobs', json=dict(ask, instrument='guitar', device='mac'), headers=A)
    assert again.json()['id'] == guitar.json()['id'] and again.json()['owner_uid'] == 'bob'
    other = client.post('/api/workbench/jobs', json=dict(ask, instrument='guitar', device='mac', transcriber='dettato'), headers=A)
    assert other.status_code == 201
    assert client.post(f"/api/workbench/jobs/{guitar.json()['id']}/cancel", headers=A).status_code == 403
    assert client.post(f"/api/workbench/jobs/{guitar.json()['id']}/cancel", headers=B).status_code == 200


def test_versions_span_jobs_and_carry_the_identity_of_the_loaded_score(api):
    client, _, store = api
    add(store, 'pianodone')
    add(store, 'guitardone', instrument='guitar', created=2, owner='bob')
    add(store, 'guitarbusy', instrument='guitar', state='running', created=3)
    data = client.get('/api/workbench/jobs/pianodone/versions').json()
    assert (data['platform'], data['video_id']) == ('youtube', VID)
    items = {item['label']: item for item in data['items']}
    assert items['钢琴 · 独奏改编 · 简单']['state'] == 'ready' and items['钢琴 · 独奏改编 · 中等']['state'] == 'missing'
    assert items['吉他 · MuScriptor Large']['state'] == 'running'
    assert not [label for label in items if '原曲钢琴' in label]
    for level in ('easy', 'hard'):
        shown = client.get('/api/workbench/jobs/pianodone/piano/solo', params={'level': level}).json()
        assert shown['version_id'] in [item['version_id'] for item in data['items']]
    result = client.get('/api/workbench/jobs/guitardone/result').json()
    plain = client.get('/api/workbench/jobs/guitardone/embellishments/plain').json()
    known = {item['version_id'] for item in data['items'] if item['version_id']}
    assert {result['version_id'], plain['version_id']} <= known and result['version_id'] != plain['version_id']
    ids = [item['version_id'] for item in data['items'] if item['version_id']]
    assert len(ids) == len(set(ids))
    assert client.get('/api/workbench/jobs/guitardone/accompaniment').json()['version_id'] in known


def test_drafts_and_corrections_stay_with_the_account(api):
    client, root, store = api
    add(store, 'guitardone', instrument='guitar')
    url, note = '/api/workbench/jobs/guitardone', {'step': 4, 'string': 1, 'fret': 3, 'steps': 2, 'role': 'melody'}
    mine = client.put(url+'/draft', json={'title': 'A 的草稿', 'version_id': 'guitar-'+'1'*32, 'subtitle': 'A 版', 'reviewed': True}, headers=A)
    assert mine.json()['song_draft']['title'] == 'A 的草稿' and 'reviewed' not in json.dumps(mine.json())
    assert client.put(url+'/edits/final', json={'add': [note]}, headers=A).status_code == 200
    for path in (url, url+'/result'):
        seen = client.get(path, headers=B).json()
        seen = seen.get('job', seen)
        assert not any(field in seen for field in ('song_draft', 'arrangement_draft', 'version_drafts', 'visitors'))
    assert client.get(url+'/edits/final', headers=B).json()['add'] == []
    assert client.get(url+'/edits/final').json()['add'] == []
    assert client.put(url+'/edits/final', json={'add': [note]}).status_code == 401
    assert client.put(url+'/draft', json={'title': 'x'}).status_code == 401
    assert client.put(url+'/draft', json={'title': 'x'}, headers={'Authorization': 'Bearer guest'}).status_code == 401
    yours = client.put(url+'/draft', json={'title': 'B 的草稿', 'version_id': 'guitar-'+'2'*32}, headers=B).json()
    assert yours['song_draft']['title'] == 'B 的草稿' and list(yours['version_drafts']) == ['guitar-'+'2'*32]
    client.put(url+'/edits/final', json={'remove': ['0:5'], 'add': []}, headers=B)
    assert client.get(url, headers=A).json()['song_draft']['title'] == 'A 的草稿'
    assert client.get(url+'/edits/final', headers=A).json()['remove'] == []
    assert client.get(url+'/edits/final', headers=B).json()['remove'] == ['0:5']
    listed = client.get('/api/workbench/jobs', params={'owner_uid': 'bob'}, headers=B).json()['items']
    assert [job['id'] for job in listed] == ['guitardone'] and listed[0]['song_draft']['title'] == 'B 的草稿'


def test_jobs_from_before_accounts_stay_open(api):
    client, _, store = api
    add(store, 'oldjob', instrument='guitar', owner=None)
    url = '/api/workbench/jobs/oldjob'
    assert client.put(url+'/draft', json={'title': '旧'}).json()['song_draft']['title'] == '旧'
    assert 'original_artist' not in client.get(url).json()['song_draft']  # Not sent: the recognised one stays.
    covered = client.put(url+'/draft', json={'title': '旧', 'original_artist': ''}).json()
    assert covered['song_draft']['original_artist'] == ''  # Cleared by hand: it stays cleared.
    assert client.put(url+'/edits/plain', json={'remove': ['0:5']}).status_code == 200
    assert client.get(url).json()['song_draft']['title'] == '旧'
