"""The RTX 4060 Ti worker and the Mac side that sends it audio, with a stand-in for MuScriptor."""
import json
import socket
import sys
import threading
import time

import pytest

pytest.importorskip('fastapi')
pytest.importorskip('uvicorn')

from workbench import gpu_worker, jobs, remote  # noqa: E402

FAKE = '''
import json, os, sys, time
from pathlib import Path
weights, audio, out = sys.argv[1:4]
assert Path(audio).read_bytes().startswith(b'RIFF')
print(json.dumps({"stage": "loaded", "seconds": 0.1}), flush=True)
for i in range(1, 4):
    time.sleep(float(os.environ.get('FAKE_RUNNER_DELAY', '0.05')))
    print(json.dumps({"completed": i, "total": 3}), flush=True)
notes = [{"start": 0.5, "end": 1.0, "pitch": 67, "instrument": "voice"}]
Path(out, "muscriptor.mid").write_bytes(b"MThd")
Path(out, "notes.json").write_text(json.dumps({"model": "muscriptor-large", "elapsed_seconds": 0.2, "notes": notes}))
print(json.dumps({"stage": "done", "notes": 1}), flush=True)
'''
DEVICE = {'kind': 'cuda', 'name': 'NVIDIA GeForce RTX 4060 Ti', 'memory_gb': 16.0, 'cuda': '13.2', 'torch': '2.15.0+cu132'}
WAV = b'RIFF' + b'\0'*4000


def fake_worker(tmp_path):
    script = tmp_path/'fake_runner.py'
    script.write_text(FAKE, encoding='utf-8')
    weights = tmp_path/'weights.safetensors'
    weights.write_bytes(b'w')
    return gpu_worker.Worker(tmp_path/'worker', weights, [sys.executable, str(script)])


def wait(predicate, timeout=20):
    deadline = time.time()+timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(.05)
    return False


def test_worker_needs_the_token_and_returns_the_transcription(tmp_path):
    from fastapi.testclient import TestClient

    worker = fake_worker(tmp_path)
    client = TestClient(gpu_worker.create_app(worker, 'secret-token-for-tests', DEVICE))
    assert client.get('/health').status_code == 401
    assert client.get('/health', headers={'Authorization': 'Bearer wrong'}).status_code == 401
    auth = {'Authorization': 'Bearer secret-token-for-tests'}
    health = client.get('/health', headers=auth).json()
    assert health['device']['name'] == 'NVIDIA GeForce RTX 4060 Ti' and health['weights'] and not health['busy']
    assert client.post('/jobs', content=b'', headers=auth).status_code == 400
    job = client.post('/jobs', content=WAV, headers=auth).json()
    assert wait(lambda: client.get(f"/jobs/{job['id']}", headers=auth).json()['state'] == 'done')
    status = client.get(f"/jobs/{job['id']}", headers=auth).json()
    assert (status['completed'], status['total'], status['notes'], status['load_seconds']) == (3, 3, 1, .1)
    assert json.loads(client.get(f"/jobs/{job['id']}/files/notes.json", headers=auth).content)['notes'][0]['pitch'] == 67
    assert client.get(f"/jobs/{job['id']}/files/song.wav", headers=auth).status_code == 404
    assert client.get(f"/jobs/{job['id']}/files/notes.json").status_code == 401
    # Everything stays in the worker's job folder.
    assert {p.name for p in (tmp_path/'worker'/'jobs'/job['id']).iterdir()} >= {'song.wav', 'notes.json', 'muscriptor.mid', 'log.txt', 'job.json'}


def test_cancelling_stops_the_running_transcription(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv('FAKE_RUNNER_DELAY', '5')
    worker = fake_worker(tmp_path)
    client = TestClient(gpu_worker.create_app(worker, 'secret-token-for-tests', DEVICE))
    auth = {'Authorization': 'Bearer secret-token-for-tests'}
    job = client.post('/jobs', content=WAV, headers=auth).json()
    assert wait(lambda: worker.process is not None)
    client.post(f"/jobs/{job['id']}/cancel", headers=auth)
    assert wait(lambda: worker.get(job['id'])['state'] == 'cancelled', 10)


@pytest.fixture
def served_worker(tmp_path, monkeypatch):
    """A real HTTP worker on a free local port, found by the Mac side through the announce file."""
    import uvicorn

    worker = fake_worker(tmp_path)
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(gpu_worker.create_app(worker, 'secret-token-for-tests', DEVICE), host='127.0.0.1', port=port, log_level='warning'))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    assert wait(lambda: server.started)
    announce = tmp_path/'gpu-worker.json'
    announce.write_text(json.dumps({'urls': ['http://127.0.0.1:1', f'http://127.0.0.1:{port}'], 'token': 'secret-token-for-tests'}))
    monkeypatch.delenv('WORKBENCH_GPU_URL', raising=False)
    monkeypatch.delenv('WORKBENCH_GPU_TOKEN', raising=False)
    monkeypatch.setattr(remote, 'ANNOUNCE', announce)
    remote.forget()
    yield worker
    server.should_exit = True
    thread.join(5)
    remote.forget()


def test_mac_pipeline_transcribes_on_the_gpu_computer_and_keeps_the_files(tmp_path, served_worker):
    found = remote.find(max_age=0)
    assert found['available'] and 'RTX 4060 Ti' in found['detail'], found
    store = jobs.Store(tmp_path/'mac')
    runner = type('R', (), {'store': store, 'cancelled': set(), 'keys': {}, 'relay_key': None, 'process': None})()
    video = {'video_id': '160VInRK-Gs', 'title': 't', 'thumbnail': '', 'suggestion': {'title': 't', 'artist': 'a'}}
    job = jobs.new_job(store, video, {'instrument': 'guitar', 'arranger': 'rules', 'device': 'gpu'})
    (store.folder(job['id'])/'source').mkdir(exist_ok=True)
    (store.folder(job['id'])/'source'/'song.wav').write_bytes(WAV)
    pipeline = jobs.Pipeline(runner, job['id'])
    pipeline.do_model(job)
    pipeline.do_transcribe(job)
    out = store.folder(job['id'])/'transcription'
    assert json.loads((out/'notes.json').read_text())['notes'][0]['pitch'] == 67
    assert (out/'muscriptor.mid').read_bytes() == b'MThd' and (out/'log.txt').exists()
    record = json.loads((out/'remote.json').read_text())
    assert record['state'] == 'done' and record['device']['name'] == 'NVIDIA GeForce RTX 4060 Ti'
    steps = {s['id']: s for s in store.get(job['id'])['steps']}
    assert steps['transcribe']['state'] == 'done' and 'RTX 4060 Ti' in steps['transcribe']['detail']


def test_the_gpu_option_is_offered_only_when_the_computer_answers(tmp_path, monkeypatch):
    monkeypatch.delenv('WORKBENCH_GPU_URL', raising=False)
    monkeypatch.setattr(remote, 'ANNOUNCE', tmp_path/'missing.json')
    remote.forget()
    assert not remote.find(max_age=0)['configured']
    (tmp_path/'missing.json').write_text(json.dumps({'urls': ['http://127.0.0.1:1'], 'token': 'x'*24}))
    remote.forget()
    found = remote.find(max_age=0)
    assert found['configured'] and not found['available'] and '没有开机' in found['detail']
    remote.forget()


def test_cloud_server_is_offered_only_when_set_and_explains_ssh_failures(tmp_path, monkeypatch):
    monkeypatch.delenv('WORKBENCH_CLOUD_SSH', raising=False)
    remote.forget()
    assert remote.config('cloud') is None and not remote.find('cloud', max_age=0)['configured']
    fake = tmp_path/'bin'
    fake.mkdir()
    (fake/'ssh').write_text('#!/bin/sh\necho "ssh: connect to host example port 49226: Connection refused" >&2\nexit 255\n')
    (fake/'ssh').chmod(0o755)
    monkeypatch.setenv('PATH', f'{fake}:/usr/bin:/bin')
    monkeypatch.setenv('WORKBENCH_CLOUD_SSH', 'root@example.invalid:49226')
    monkeypatch.setenv('WORKBENCH_CLOUD_PORT', '18999')
    remote.forget()
    tunnel, = remote.config('cloud')['tunnels']
    assert (tunnel.target, tunnel.port, tunnel.url) == ('root@example.invalid', '49226', 'http://127.0.0.1:18999')
    found = remote.find('cloud', max_age=0)
    assert found['configured'] and not found['available'] and 'Connection refused' in found['detail']
    # Several servers (e.g. after copying the instance's image to a new one): each gets its own local port,
    # and when none answers the page says what happened to each.
    monkeypatch.setenv('WORKBENCH_CLOUD_SSH', 'root@new.invalid:43809, root@example.invalid:49226')
    remote.forget()
    first, second = remote.config('cloud')['tunnels']
    assert (first.target, first.port, first.url, second.url) == ('root@new.invalid', '43809', 'http://127.0.0.1:18999', 'http://127.0.0.1:19000')
    detail = remote.find('cloud', max_age=0)['detail']
    assert detail.startswith('new.invalid：') and 'example.invalid：' in detail
    monkeypatch.setenv('WORKBENCH_CLOUD_SSH', 'root@example.invalid:49226')
    # The page's background check never blocks: it answers at once and fills in the result later.
    remote.forget()
    assert remote.find('cloud', wait=False)['detail'] == '正在检测…'
    assert wait(lambda: 'Connection refused' in remote.find('cloud', wait=False)['detail'], 10)
    remote.forget()


def test_a_restarted_workbench_waits_for_the_job_already_on_the_gpu_computer(tmp_path, served_worker):
    found = remote.find(max_age=0)
    store = jobs.Store(tmp_path/'mac')
    video = {'video_id': '160VInRK-Gs', 'title': 't', 'thumbnail': '', 'suggestion': {'title': 't', 'artist': 'a'}}
    job = jobs.new_job(store, video, {'instrument': 'guitar', 'arranger': 'rules', 'device': 'gpu'})
    folder = store.folder(job['id'])
    (folder/'source').mkdir(exist_ok=True)
    (folder/'source'/'song.wav').write_bytes(WAV)
    sent = found['client'].upload(folder/'source'/'song.wav', 'x', lambda f: None)
    (folder/'transcription').mkdir()
    jobs.write_json(folder/'transcription'/'remote.json', {'url': found['url'], 'worker_job': sent['id'], 'state': 'running', 'device': {}})
    store.update(job['id'], lambda j: j.update(state='running'))
    runner = jobs.Runner.__new__(jobs.Runner)
    submitted = []
    runner.store, runner.cancelled, runner.submit = store, set(), submitted.append
    runner.recover()
    assert store.get(job['id'])['state'] == 'queued' and submitted == [job['id']]
    pipeline = jobs.Pipeline(runner, job['id'])
    pipeline.do_model(job)
    pipeline.do_transcribe(job)
    assert len(served_worker.jobs) == 1  # Not uploaded a second time.
    assert json.loads((folder/'transcription'/'notes.json').read_text())['notes']
