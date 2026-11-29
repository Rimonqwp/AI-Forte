"""A paired conversion must keep both native tracks and both jobs independent."""
import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import mido
import pytest
from fastapi.testclient import TestClient

from workbench import dettato_runner, jobs, main


def test_dettato_midi_uses_shared_tempo_and_preserves_overlapping_notes(tmp_path):
    midi = mido.MidiFile(ticks_per_beat=480)
    midi.add_track().extend([mido.MetaMessage('set_tempo', tempo=500000),
                             mido.MetaMessage('set_tempo', time=480, tempo=1000000)])
    voice = midi.add_track('voice')
    for tick, velocity in ((0, 47), (240, 82), (240, 0), (240, 0)):
        voice.append(mido.Message('note_on', note=65, time=tick, velocity=velocity))
    midi.add_track('Drums').extend([mido.Message('note_on', channel=9, note=36, velocity=52),
                                    mido.Message('note_off', channel=9, note=36, time=240)])
    midi.save(tmp_path/'dettato.mid')
    native = (tmp_path/'dettato.mid').read_bytes()
    dettato_runner.write_notes(tmp_path)
    notes = json.loads((tmp_path/'notes.json').read_text())['notes']
    assert [(n['instrument'], n['start'], n['end'], n['velocity']) for n in notes] == [
        ('drums', 0.0, .25, 52), ('voice', 0.0, .5, 47), ('voice', .25, 1.0, 82)]
    assert (tmp_path/'dettato.mid').read_bytes() == native


@pytest.mark.parametrize('first', ['muscriptor-large', 'dettato'])
def test_models_are_idempotent_and_legacy_jobs_get_their_own_peer(tmp_path, first):
    store = jobs.Store(tmp_path)
    submitted = []
    runner = SimpleNamespace(store=store, cancelled=set(), submit=lambda i, key=None: submitted.append((i, key)))
    options = {'arranger': 'rules'}
    if first != 'muscriptor-large':
        options['transcriber'] = first
    original = jobs.new_job(store, {'video_id': 'one'}, options)
    store.update(original['id'], lambda j: j.update(state='done'))
    other = next(m for m in jobs.TRANSCRIBERS if m != first)
    with ThreadPoolExecutor(max_workers=4) as callers:
        peers = list(callers.map(lambda _: jobs.queue_model(runner, original, other), range(4)))
    peer = peers[0]
    assert submitted == [(peer['id'], None)]
    assert {p['id'] for p in peers} == {peer['id']}
    assert jobs.comparison(store, peer) == jobs.comparison(store, store.get(original['id']))
    store.update(peer['id'], lambda j: j.update(state='failed', error='interrupted'))
    runner.cancelled.add(peer['id'])
    assert jobs.queue_model(runner, peer, other)['state'] == 'queued'
    assert peer['id'] not in runner.cancelled and len(submitted) == 2
    assert store.get(original['id'])['state'] == 'done'
    assert jobs.queue_model(runner, peer, first)['id'] == original['id'] and len(submitted) == 2


def test_create_both_via_api_queues_two_models_and_keeps_the_key_in_memory(tmp_path, monkeypatch):
    store = jobs.Store(tmp_path)
    calls = []
    runner = SimpleNamespace(store=store, cancelled=set(), submit=lambda i, key=None: calls.append((i, key)))
    monkeypatch.setattr(main.app.state, 'store', store, raising=False)
    monkeypatch.setattr(main.app.state, 'runner', runner, raising=False)
    monkeypatch.setattr(main.media, 'fetch_info', lambda url: {'video_id': 'one', 'allowed': True, 'url': url})
    client = TestClient(main.app)
    url = 'https://youtu.be/wSBXfzgqHtE'
    response = client.post('/api/workbench/jobs', json={'url': url, 'transcriber': 'both', 'arranger': 'rules', 'relay_key': 'one-job-key'})
    assert response.status_code == 201
    root = response.json()['id']
    group = client.get(f'/api/workbench/jobs/{root}/models').json()
    assert group['root'] == root
    assert [m['model'] for m in group['models']] == list(jobs.TRANSCRIBERS)
    assert [item['mode'] for item in group['dettato_inputs']] == list(jobs.DETTATO_INPUTS)
    assert all(item['state'] == 'queued' for item in group['dettato_inputs'])
    expected_calls = [(m['id'], 'one-job-key') for m in group['models']] + [
        (item['id'], 'one-job-key') for item in group['dettato_inputs'] if item['mode'] != 'vocal']
    assert calls == expected_calls
    for run in group['models'] + group['dettato_inputs']:
        persisted = store.get(run['id'])
        assert 'one-job-key' not in json.dumps(persisted)
        if 'model' in run:
            assert persisted['options']['transcriber'] == run['model']
        else:
            assert persisted['options']['dettato_input'] == run['mode']
    legacy = client.post('/api/workbench/jobs', json={'url': url, 'arranger': 'rules'}).json()
    assert legacy['options']['transcriber'] == 'muscriptor-large'
    assert client.get('/api/workbench/jobs/'+legacy['id']+'/models').json()['models'][1]['state'] == 'missing'
    assert client.post('/api/workbench/jobs', json={'url': url, 'transcriber': 'unknown'}).status_code == 422


def test_create_dettato_via_api_queues_all_melody_sources(tmp_path, monkeypatch):
    store = jobs.Store(tmp_path)
    calls = []
    runner = SimpleNamespace(store=store, cancelled=set(), submit=lambda i, key=None: calls.append((i, key)))
    monkeypatch.setattr(main.app.state, 'store', store, raising=False)
    monkeypatch.setattr(main.app.state, 'runner', runner, raising=False)
    monkeypatch.setattr(main.media, 'fetch_info', lambda url: {'video_id': 'one', 'allowed': True, 'url': url})
    client = TestClient(main.app)
    response = client.post('/api/workbench/jobs', json={
        'url': 'https://youtu.be/wSBXfzgqHtE', 'transcriber': 'dettato', 'dettato_input': 'mix', 'arranger': 'rules',
        'owner_uid': 'user-42', 'owner_name': '测试用户',
    })
    assert response.status_code == 201
    root = response.json()['id']
    group = client.get(f'/api/workbench/jobs/{root}/models').json()
    assert [item['mode'] for item in group['dettato_inputs']] == list(jobs.DETTATO_INPUTS)
    assert all(item['state'] == 'queued' for item in group['dettato_inputs'])
    assert calls == [(root, None)] + [(item['id'], None) for item in group['dettato_inputs'] if item['mode'] != 'mix']
    for item in group['dettato_inputs']:
        saved = store.get(item['id'])
        assert saved['owner_uid'] == 'user-42'
        assert saved['owner_name'] == '测试用户'
    assert len(client.get('/api/workbench/jobs?limit=50&owner_uid=user-42').json()['items']) == 4
    assert client.get('/api/workbench/jobs?limit=50&owner_uid=other-user').json()['items'] == []
    legacy_local = jobs.new_job(store, {'video_id': 'legacy-vid'}, {'arranger': 'rules'})
    assert [j['id'] for j in client.get('/api/workbench/jobs?limit=50&owner_uid=other-user').json()['items']] == [legacy_local['id']]
