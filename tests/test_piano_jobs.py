"""The piano pipeline, end to end, with Google Cloud faked and every local model made to fail if it is touched."""
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from tests.test_piano_arrange import band, transkun
from tests.test_piano_lead import sing
from tests.test_piano_tune import hear
from workbench import audio_grid, embellish, jobs, lyrics, main, media, piano_arrange, piano_cloud, piano_jobs, piano_lead, remote, timing

VIDEO = {'video_id': 'abc', 'title': '测试曲', 'channel': '歌手', 'duration': 32, 'thumbnail': '', 'url': 'https://youtu.be/abc',
         'allowed': True, 'reason': '', 'suggestion': {'title': '测试曲', 'artist': '歌手', 'composer': ''}}


class Cloud:
    """The piano client's interface; every transcription succeeds at once unless told otherwise."""

    def __init__(self, notes, piano=None):
        self.notes, self.piano = notes, piano or transkun(notes)
        self.beats = {'beats': [], 'downbeats': []}
        self.uploads, self.cancelled, self.states = [], [], [{'state': 'done', 'made': ['lead.wav', 'tune.npz', 'harmony.json', 'beats.json'], 'seconds': 30.}]

    def upload(self, wav, label, progress, parts):
        progress(1.)
        self.uploads.append(list(parts))
        return {'id': f'run{len(self.uploads)}'}

    def status(self, job_id):
        return self.states.pop(0) if len(self.states) > 1 else self.states[0]

    def cancel(self, job_id):
        self.cancelled.append(job_id)

    def download(self, job_id, name, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        if name == 'lead.wav':
            import soundfile as sf
            sf.write(dest, sing([n for n in self.notes if n['instrument'] == 'voice']), 16000)
            return
        if name == 'tune.npz':
            import numpy as np
            np.savez_compressed(dest, **hear([n for n in self.notes if n['instrument'] == 'voice'] or [n for n in self.notes if n['instrument'] == 'piano'][:1]))
            return
        body = {'harmony.json': {'chords': [[0., 'C:maj7']]}, 'beats.json': self.beats,
                'notes.json': {'notes': self.notes, 'vocal_pass': {'sung_notes': 4}},
                'piano.json': dict(self.piano, elapsed_seconds=30., timings={}, stem_share=.5)}.get(name)
        dest.write_text(json.dumps(body) if body else 'MThd', encoding='utf-8')


@pytest.fixture
def cloud(monkeypatch):
    fake = Cloud(band())
    monkeypatch.setattr(piano_cloud, 'find', lambda max_age=0: {'available': True, 'url': 'gcp:job', 'detail': 'Google Cloud', 'device': {'name': 'GPU'},
                                                                'host': None, 'client': fake})
    real = time.sleep
    monkeypatch.setattr(piano_jobs.time, 'sleep', lambda seconds: real(.01))
    return fake


@pytest.fixture(autouse=True)
def no_local_models(monkeypatch):
    def touched(*args, **kwargs):
        raise AssertionError('a piano job loaded a model on this computer')
    monkeypatch.setattr(audio_grid, '_recording_beats', touched)
    for owner, names in ((timing, ('prepare_features',)), (jobs.Pipeline, ('prepare_model_review', 'refine_vocal_studio', 'transcribe_remote'))):
        for name in names:
            if hasattr(owner, name):
                monkeypatch.setattr(owner, name, touched)
    monkeypatch.setattr(jobs.subprocess, 'Popen', touched)
    def no_relay(*args, **kwargs):
        raise embellish.requests.ConnectionError('no network in tests')
    monkeypatch.setattr(embellish.requests, 'post', no_relay)
    monkeypatch.setattr(lyrics, 'fetch_synced_lrc', lambda info, **kwargs: None)
    monkeypatch.setattr(media, 'save_thumbnail', lambda url, dest: dest.write_bytes(b'cover'))
    monkeypatch.setattr(media, 'download_audio', lambda vid, folder, progress: wave(folder/'song.wav'))


def wave(path):
    import numpy as np
    import soundfile as sf
    path.parent.mkdir(parents=True, exist_ok=True)
    t = np.arange(32*11025)/11025
    sf.write(path, (.3*np.sin(440*t)*(t % .5 < .1)).astype('float32'), 11025)


def piano_job(store, mode='solo', video=VIDEO):
    return jobs.new_job(store, video, {'instrument': 'piano', 'piano_mode': mode, 'arranger': 'rules',
                                       'transcriber': 'muscriptor-large', 'device': 'gcp', 'model_review': False})['id']


def finish(store, job_id):
    deadline = time.monotonic()+30
    while time.monotonic() < deadline:
        job = store.get(job_id)
        if job['state'] not in ('queued', 'running'):
            return job
        time.sleep(.02)
    raise AssertionError('still running')


def run(store, job_id):
    runner = jobs.Runner(store)
    runner.submit(job_id)
    return finish(store, job_id)


def test_a_song_becomes_both_scores_from_one_gpu_run(tmp_path, cloud):
    store = jobs.Store(tmp_path)
    job = run(store, piano_job(store))
    assert job['state'] == 'done', job['error']
    assert [s['id'] for s in job['steps']] == [key for key, _ in piano_jobs.STEPS]
    assert all(s['state'] == 'done' for s in job['steps'])
    assert cloud.uploads == [['muscriptor', 'piano', 'lead', 'tune', 'beats']]
    assert 'SheetSage2 识别出' in (store.folder(job['id'])/'log.txt').read_text(encoding='utf-8')
    assert jobs.read_json(store.folder(job['id'])/'transcription'/'piano'/'remote.json')['gpu_seconds'] == 30.
    out = jobs.result(store, job['id'])
    assert out['tab']['format'] == 'piano-score-v1' and out['piano_mode'] == 'solo' and out['check']['problems'] == []
    assert [m['ready'] for m in out['piano_modes']] == [True, True]
    for name in ('piano-solo-xml', 'piano-solo-midi', 'piano-original-right', 'transkun-stem-midi', 'muscriptor-midi'):
        assert out['files'][name], name
    other = piano_jobs.version(store.folder(job['id']), 'original')
    assert other['tab']['mode'] == 'original' and all(other['files'].values())


def test_a_rerun_of_the_same_audio_uses_no_gpu_and_a_guitar_jobs_notes_are_reused(tmp_path, cloud):
    store = jobs.Store(tmp_path)
    guitar = jobs.new_job(store, VIDEO, {'instrument': 'guitar', 'transcriber': 'muscriptor-large', 'device': 'gcp'})['id']
    folder = store.folder(guitar)
    wave(folder/'source'/'song.wav')
    for name in ('notes.json', 'muscriptor.mid'):
        cloud.download('', name, folder/'transcription'/name)
    store.update(guitar, lambda j: j.update(state='done'))
    assert run(store, piano_job(store))['state'] == 'done'
    assert cloud.uploads == [['piano', 'lead', 'tune', 'beats']]  # No MuScriptor.
    assert run(store, piano_job(store, 'original'))['state'] == 'done'
    assert cloud.uploads == [['piano', 'lead', 'tune', 'beats']]


def finished_before(store, cloud, names):
    """An earlier finished piano job of the same audio that has only these files."""
    job_id = piano_job(store)
    folder = store.folder(job_id)
    wave(folder/'source'/'song.wav')
    for name in names:
        cloud.download('', name.rsplit('/', 1)[-1], folder/'transcription'/name)
    store.update(job_id, lambda j: j.update(state='done'))


EARLIER = ['notes.json', 'muscriptor.mid', 'piano/piano.json', 'piano/piano-stem.mid', 'piano/piano-mix.mid']


def test_the_singer_is_measured_in_the_songs_key(tmp_path, cloud, monkeypatch):
    cloud.states = [{'state': 'done', 'made': ['lead.wav']}]  # Without the model's tune it is measured.
    real, asked = piano_lead.lead_notes, []
    monkeypatch.setattr(piano_lead, 'lead_notes', lambda wave, voice, scale, lines: asked.append(scale) or real(wave, voice, scale, lines))
    store = jobs.Store(tmp_path)
    assert run(store, piano_job(store))['state'] == 'done'
    assert asked == [{0, 2, 4, 5, 7, 9, 11}]


def test_the_lyrics_count_the_syllables_of_the_tune(tmp_path, cloud, monkeypatch):
    cloud.states = [{'state': 'done', 'made': ['lead.wav']}]  # Without the model's tune it is measured.
    real, asked = piano_lead.lead_notes, []
    monkeypatch.setattr(piano_lead, 'lead_notes', lambda wave, voice, scale, lines: asked.append(lines) or real(wave, voice, scale, lines))
    def no_relay(*args, **kwargs):
        raise embellish.requests.ConnectionError('no network in tests')
    monkeypatch.setattr(embellish.requests, 'post', no_relay)
    monkeypatch.setattr(lyrics, 'fetch_synced_lrc', lambda info, **kwargs: '[00:01.00]一二三\n[00:05.50]四五 six\n[00:08.00]')
    store = jobs.Store(tmp_path)
    assert run(store, piano_job(store))['state'] == 'done'
    assert asked == [[(1., 3), (5.5, 3), (8., 0)]]


def test_a_song_is_converted_when_its_lyrics_cannot_be_fetched(tmp_path, cloud, monkeypatch):
    def unreachable(info, **kwargs):
        raise OSError('no network')
    def no_relay(*args, **kwargs):
        raise embellish.requests.ConnectionError('no network in tests')
    monkeypatch.setattr(embellish.requests, 'post', no_relay)
    monkeypatch.setattr(lyrics, 'fetch_synced_lrc', unreachable)
    store = jobs.Store(tmp_path)
    job = run(store, piano_job(store))
    assert job['state'] == 'done', job['error']
    assert jobs.result(store, job['id'])['tab']['notes']


def test_a_song_converted_before_only_needs_its_singer_tune_and_beats(tmp_path, cloud):
    store = jobs.Store(tmp_path)
    finished_before(store, cloud, EARLIER)
    job = run(store, piano_job(store))
    assert job['state'] == 'done', job['error']
    assert cloud.uploads == [['lead', 'tune', 'beats']]
    assert (store.folder(job['id'])/piano_jobs.LEAD).is_file()


def test_a_song_without_singing_needs_no_singer_separated(tmp_path, cloud):
    cloud.notes = [n for n in band() if n['instrument'] != 'voice']
    store = jobs.Store(tmp_path)
    finished_before(store, cloud, EARLIER)
    assert run(store, piano_job(store))['state'] == 'done'
    assert cloud.uploads == [['tune', 'beats']]


def test_the_models_tune_and_chords_reach_the_score(tmp_path, cloud):
    store = jobs.Store(tmp_path)
    job = run(store, piano_job(store))
    tab = jobs.result(store, job['id'])['tab']
    assert set(tab['chords']) == {'Cmaj7'}
    sung = [n for n in tab['notes'] if n['role'] == 'melody' and n['source'] == 'voice']
    assert len(sung) == sum(n['instrument'] == 'voice' for n in cloud.notes)


@pytest.mark.parametrize('broken', ['tune.npz', 'harmony.json'])
def test_a_tune_that_cannot_be_read_leaves_the_measured_one(tmp_path, cloud, monkeypatch, broken):
    real = cloud.download
    monkeypatch.setattr(cloud, 'download', lambda job_id, name, dest: dest.write_text('') if name == broken else real(job_id, name, dest))
    store = jobs.Store(tmp_path)
    job = run(store, piano_job(store))
    assert job['state'] == 'done', job['error']
    assert '按主唱音轨切分出' in (store.folder(job['id'])/'log.txt').read_text(encoding='utf-8')


def test_scores_are_made_without_the_lead_when_its_separation_fails(tmp_path, cloud):
    cloud.states = [{'state': 'done', 'made': []}]
    store = jobs.Store(tmp_path)
    job = run(store, piano_job(store))
    assert job['state'] == 'done', job['error']
    assert not (store.folder(job['id'])/piano_jobs.LEAD).exists()
    assert jobs.result(store, job['id'])['tab']['notes']


def test_a_song_without_a_piano_falls_back_to_the_solo_arrangement(tmp_path, cloud):
    cloud.notes = [dict(n, instrument='acoustic_guitar') if n['instrument'] == 'piano' else n for n in band()]
    cloud.piano = {'stem': {'notes': [], 'pedals': []}, 'mix': {'notes': [], 'pedals': []}}
    store = jobs.Store(tmp_path)
    job = run(store, piano_job(store, 'original'))
    assert job['state'] == 'done' and next(s for s in job['steps'] if s['id'] == 'arrange')['state'] == 'warning'
    out = jobs.result(store, job['id'])
    assert out['piano_mode'] == 'solo'
    other = out['piano_modes'][1]
    assert (other['id'], other['label'], other['ready'], bool(other['reason'])) == ('original', '原曲钢琴', False, True)
    assert '没有足够的钢琴' in out['piano_modes'][1]['reason']


def test_google_cloud_being_unavailable_fails_the_job(tmp_path, cloud, monkeypatch):
    def gone(max_age=0):
        raise RuntimeError('Google Cloud 不可用：未连接')
    monkeypatch.setattr(piano_cloud, 'find', gone)
    store = jobs.Store(tmp_path)
    job = run(store, piano_job(store))
    assert job['state'] == 'failed' and job['error'] == 'Google Cloud 不可用：未连接'


def test_a_failed_execution_fails_the_job(tmp_path, cloud):
    cloud.states = [{'state': 'failed', 'error': 'GPU quota exceeded'}]
    store = jobs.Store(tmp_path)
    job = run(store, piano_job(store))
    assert job['state'] == 'failed' and 'GPU quota exceeded' in job['error']


def test_cancelling_stops_the_cloud_execution(tmp_path, cloud):
    cloud.states = [{'state': 'running'}]
    store = jobs.Store(tmp_path)
    runner, job_id = jobs.Runner(store), piano_job(store)
    runner.submit(job_id)
    deadline = time.monotonic()+10
    while not jobs.read_json(store.folder(job_id)/'transcription'/'piano'/'remote.json', {}) and time.monotonic() < deadline:
        time.sleep(.01)
    runner.cancel(job_id)
    assert finish(store, job_id)['state'] == 'cancelled'
    assert cloud.cancelled == ['run1']


def test_a_restart_keeps_waiting_for_the_same_execution(tmp_path, cloud):
    store = jobs.Store(tmp_path)
    job_id = piano_job(store)
    store.update(job_id, lambda j: j.update(state='running'))
    jobs.write_json(store.folder(job_id)/'transcription'/'piano'/'remote.json',
                    {'state': 'running', 'worker_job': 'earlier', 'url': 'gcp:job', 'parts': ['muscriptor', 'piano', 'lead']})
    jobs.Runner(store).recover()
    assert finish(store, job_id)['state'] == 'done'
    assert cloud.uploads == []


def test_a_piano_job_does_not_wait_behind_a_guitar_job(tmp_path, cloud, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(jobs.Pipeline, 'run', lambda self: release.wait(10))
    monkeypatch.setattr(piano_jobs.PianoPipeline, 'run', lambda self: self.store.update(self.id, lambda j: j.update(state='done')))
    store = jobs.Store(tmp_path)
    runner = jobs.Runner(store)
    guitar = jobs.new_job(store, VIDEO, {'transcriber': 'muscriptor-large', 'device': 'gcp'})['id']
    runner.submit(guitar)
    job_id = piano_job(store)
    runner.submit(job_id)
    assert finish(store, job_id)['state'] == 'done'
    release.set()


@pytest.fixture
def api(tmp_path, cloud, monkeypatch):
    monkeypatch.setattr(media, 'fetch_info', lambda url: dict(VIDEO))
    store = jobs.Store(tmp_path)
    monkeypatch.setattr(main.app.state, 'store', store, raising=False)
    monkeypatch.setattr(main.app.state, 'runner', jobs.Runner(store), raising=False)
    return TestClient(main.app), store


def test_the_api_makes_piano_scores_on_google_cloud_only(api, cloud):
    client, store = api
    body = {'url': VIDEO['url'], 'instrument': 'piano', 'piano_mode': 'original'}
    assert client.post('/api/workbench/jobs', json=dict(body, device='mac')).status_code == 422
    made = client.post('/api/workbench/jobs', json=body)
    assert made.status_code in (200, 201), made.text
    job_id = made.json()['id']
    assert made.json()['options']['device'] == 'gcp'
    assert finish(store, job_id)['state'] == 'done'
    assert client.get(f'/api/workbench/jobs/{job_id}').json()['comparison'] is None
    out = client.get(f'/api/workbench/jobs/{job_id}/result').json()
    assert out['piano_mode'] == 'original' and out['embellishments'] == []
    assert client.get(f'/api/workbench/jobs/{job_id}/piano/solo').json()['tab']['mode'] == 'solo'
    assert client.get(f'/api/workbench/jobs/{job_id}/piano/other').status_code == 422
    sheet = client.get(f'/api/workbench/jobs/{job_id}/files/piano-original-xml')
    assert sheet.status_code == 200 and b'score-partwise' in sheet.content
    assert 'piano-original' in sheet.headers['content-disposition']
    for method, path in (('get', 'embellishments/rules'), ('get', 'accompaniment'), ('post', 'models/dettato')):
        assert getattr(client, method)(f'/api/workbench/jobs/{job_id}/{path}').status_code == 409, path


def test_both_scores_of_one_song_are_remembered_as_published(api, cloud):
    client, store = api
    job_id = client.post('/api/workbench/jobs', json={'url': VIDEO['url'], 'instrument': 'piano'}).json()['id']
    finish(store, job_id)
    for mode in ('solo', 'original'):
        sent = client.post(f'/api/workbench/jobs/{job_id}/published',
                           json={'song_id': 's', 'arrangement_id': f'a-{mode}', 'piano_mode': mode})
        assert sent.status_code == 200, sent.text
    job = store.get(job_id)
    assert job['published'] == {'song_id': 's', 'arrangement_id': 'a-original'}
    assert {mode: entry['arrangement_id'] for mode, entry in job['piano_published'].items()} == {
        'solo': 'a-solo', 'original': 'a-original'}


def test_the_api_reports_google_cloud_being_unavailable(api, monkeypatch):
    client, _ = api
    def gone(max_age=0):
        raise RuntimeError('Google Cloud 不可用：未连接')
    monkeypatch.setattr(piano_cloud, 'find', gone)
    answer = client.post('/api/workbench/jobs', json={'url': VIDEO['url'], 'instrument': 'piano'})
    assert answer.status_code == 422 and 'Google Cloud' in answer.json()['detail']


def test_every_job_ends_with_three_levels_of_each_score(tmp_path, cloud):
    store = jobs.Store(tmp_path)
    job = run(store, piano_job(store))
    folder = store.folder(job['id'])
    base = piano_jobs.version(folder, 'solo')
    for mode in piano_jobs.MODES:
        for level in ('easy', 'medium', 'hard'):
            made = piano_jobs.version(folder, mode, level)
            assert made['tab']['level_id'] == level and made['check']['problems'] == [] and all(made['files'].values())
    assert 'level_id' not in base['tab'] and 'expression' not in base['tab']
    levels = jobs.result(store, job['id'])['piano_modes'][0]['levels']
    assert [i['ready'] for i in levels['items']] == [True]*4 and levels['status'] == 'rules'


def test_a_job_is_done_when_the_model_cannot_be_reached_or_has_no_key(tmp_path, cloud):
    for keys, status in (({}, 'no_key'), ({'claude-opus-5-5': 'k'}, 'failed')):
        store = jobs.Store(tmp_path/status)
        job_id = piano_job(store)
        store.update(job_id, lambda j: j['options'].update(arranger='claude-opus-5-5'))
        runner = jobs.Runner(store, lambda: keys)
        runner.submit(job_id)
        job = finish(store, job_id)
        assert job['state'] == 'done' and job['steps'][-1]['state'] == 'warning'
        levels = jobs.result(store, job_id)['piano_modes'][0]['levels']
        assert levels['status'] == status and levels['error'] and all(i['ready'] for i in levels['items'])


def test_levels_can_be_read_and_made_again_for_a_finished_job(tmp_path, cloud, monkeypatch):
    store = jobs.Store(tmp_path)
    job = run(store, piano_job(store))
    import shutil
    shutil.rmtree(store.folder(job['id'])/'arrangement'/'piano'/'solo'/'easy')
    monkeypatch.setattr(main.app.state, 'store', store, raising=False)
    client = TestClient(main.app)
    path = f"/api/workbench/jobs/{job['id']}/piano/solo"
    assert client.get(path).json()['level'] == 'none'
    assert client.get(path, params={'level': 'easy'}).status_code == 404
    assert client.get(path, params={'level': 'expert'}).status_code == 422
    assert client.post(path+'/levels', json={'arranger': 'nobody'}).status_code == 422
    made = client.post(path+'/levels', json={'arranger': 'rules'})
    assert made.status_code == 200 and all(i['ready'] for i in made.json()['items'])
    assert client.get(path, params={'level': 'easy'}).json()['tab']['level_id'] == 'easy'
    assert client.get(f"/api/workbench/jobs/{job['id']}/files/piano-solo-hard-midi").status_code == 200
