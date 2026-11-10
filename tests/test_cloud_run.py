"""The Google Cloud Run GPU device: the Mac-side client and the job's own script, against fake Google APIs."""
import importlib
import json
import subprocess
import sys
import types
from pathlib import Path
from urllib.parse import unquote, urlparse, parse_qs

import pytest

from workbench import cloud_run, remote

JOB = 'projects/p/locations/asia-southeast1/jobs/muscriptor-gpu'
BUCKET = 'p-muscriptor'


class Response:
    def __init__(self, status, body=b''):
        self.status_code, self.ok = status, status < 400
        self.content = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.text = self.content.decode(errors='replace')

    def json(self):
        return json.loads(self.content)


class FakeGoogle:
    """Just enough of Cloud Storage and the Cloud Run v2 API."""

    def __init__(self):
        self.objects = {'models/muscriptor-large-fp16.safetensors': b'w'}
        self.execution = {'name': JOB+'/executions/muscriptor-gpu-abc12'}
        self.runs, self.cancelled = [], False

    def request(self, method, url, timeout=None, headers=None, data=None, params=None, json=None):
        assert headers['Authorization'] == 'Bearer t'
        parsed = urlparse(url)
        if parsed.netloc == 'storage.googleapis.com':
            if method == 'POST':
                body = data if isinstance(data, (str, bytes)) else b''.join(iter(lambda: data.read(1 << 16), b''))
                self.objects[params['name']] = body.encode() if isinstance(body, str) else body
                return Response(200, {})
            name = unquote(parsed.path.split('/o/', 1)[1])
            if name not in self.objects:
                return Response(404, {'error': {'message': 'No such object'}})
            return Response(200, self.objects[name] if 'alt=media' in url else {'name': name})
        path = parsed.path.removeprefix('/v2/')
        if path == JOB:
            return Response(200, {'terminalCondition': {'state': 'CONDITION_SUCCEEDED'}})
        if path == JOB+':run':
            self.runs.append(json)
            return Response(200, {'name': 'operations/1', 'metadata': dict(self.execution)})
        if path == self.execution['name']+':cancel':
            self.cancelled = True
            return Response(200, {})
        if path == self.execution['name']:
            return Response(200, self.execution)
        return Response(404, {'error': {'message': path}})


class Token:
    def get(self, refresh=False):
        return 't'


@pytest.fixture
def google():
    return FakeGoogle()


def client(google):
    return cloud_run.JobClient(JOB, BUCKET, session=google, token=Token())


def test_a_song_starts_one_job_execution_and_its_progress_and_files_come_back(tmp_path, google):
    wav = tmp_path/'song.wav'
    wav.write_bytes(b'RIFF'+b'\0'*5000)
    seen = []
    c = client(google)
    job_id = c.upload(wav, 'abc', seen.append)['id']
    assert google.objects[f'jobs/{job_id}/song.wav'] == wav.read_bytes() and seen[-1] == 1
    assert google.runs == [{'overrides': {'containerOverrides': [{'env': [{'name': 'JOB_ID', 'value': job_id}]}]}}]
    assert c.status(job_id)['detail'] == cloud_run.STARTING  # The GPU instance is still starting.
    google.objects[f'jobs/{job_id}/status.json'] = json.dumps({'state': 'running', 'stage': 'transcribing', 'completed': 2, 'total': 9}).encode()
    assert client(google).status(job_id)['completed'] == 2  # A new client (after a restart) finds the execution in the bucket.
    google.objects[f'jobs/{job_id}/status.json'] = json.dumps({'state': 'done', 'load_seconds': 9.5}).encode()
    google.objects[f'jobs/{job_id}/notes.json'] = b'{"notes": []}'
    assert c.status(job_id)['state'] == 'done'
    c.download(job_id, 'notes.json', tmp_path/'out'/'notes.json')
    assert (tmp_path/'out'/'notes.json').read_text() == '{"notes": []}'
    c.cancel(job_id)
    assert google.cancelled


def test_an_execution_that_dies_or_is_cancelled_is_reported(tmp_path, google):
    c = client(google)
    google.objects['jobs/x/execution.json'] = json.dumps({'execution': google.execution['name']}).encode()
    google.execution.update(completionTime='now', failedCount=1, conditions=[{'state': 'CONDITION_FAILED', 'message': 'GPU quota exceeded'}])
    assert c.status('x') == {'state': 'failed', 'error': 'GPU quota exceeded'}
    google.execution.update(cancelledCount=1)
    assert c.status('x')['state'] == 'cancelled'


def test_the_google_option_appears_only_once_deployed(monkeypatch, google):
    monkeypatch.delenv('WORKBENCH_GCP_JOB', raising=False)
    assert remote.config('gcp') is None and not remote.probe('gcp')['configured']
    monkeypatch.setenv('WORKBENCH_GCP_JOB', JOB)
    monkeypatch.setenv('WORKBENCH_GCP_BUCKET', BUCKET)
    monkeypatch.setattr(cloud_run, '_clients', {(JOB, BUCKET): client(google)})
    found = remote.probe('gcp')
    assert found['available'] and '新加坡' in found['detail'] and found['url'] == 'gcp:'+JOB
    del google.objects['models/muscriptor-large-fp16.safetensors']
    assert not remote.probe('gcp')['available']


FAKE_RUNNER = '''
import json, sys
from pathlib import Path
weights, audio, out = sys.argv[1:4]
assert Path(weights).read_bytes() == b"w" and Path(audio).read_bytes().startswith(b"RIFF")
print(json.dumps({"stage": "loaded", "seconds": 1.5}), flush=True)
print(json.dumps({"completed": 1, "total": 1}), flush=True)
Path(out, "muscriptor.mid").write_bytes(b"MThd")
Path(out, "notes.json").write_text(json.dumps({"notes": [{"start": 0, "end": 1, "pitch": 60, "instrument": "piano"}]}))
'''


def fake_storage(objects, statuses):
    class Blob:
        def __init__(self, name):
            self.name, self.size = name, len(objects.get(name, b''))

        def reload(self):
            assert self.name in objects

        def upload_from_string(self, text, content_type=None):
            objects[self.name] = text.encode()
            if self.name.endswith('status.json'):
                statuses.append(json.loads(text))

        def upload_from_filename(self, path):
            objects[self.name] = Path(path).read_bytes()

        def download_to_filename(self, path):
            Path(path).write_bytes(objects[self.name])

    bucket = types.SimpleNamespace(blob=Blob)
    storage = types.ModuleType('google.cloud.storage')
    storage.Client = lambda: types.SimpleNamespace(bucket=lambda name: bucket)
    manager = types.ModuleType('google.cloud.storage.transfer_manager')
    manager.THREAD = 'thread'
    manager.download_chunks_concurrently = lambda blob, path, **kw: blob.download_to_filename(path)
    storage.transfer_manager = manager
    return {'google': types.ModuleType('google'), 'google.cloud': types.ModuleType('google.cloud'),
            'google.cloud.storage': storage, 'google.cloud.storage.transfer_manager': manager}


@pytest.mark.parametrize('works', [True, False])
def test_the_job_script_reports_progress_and_uploads_the_results(tmp_path, monkeypatch, works):
    objects = {'models/muscriptor-large-fp16.safetensors': b'w', 'jobs/j1/song.wav': b'RIFF0000'}
    statuses = []
    for name, module in fake_storage(objects, statuses).items():
        monkeypatch.setitem(sys.modules, name, module)
    cloud_job = importlib.reload(importlib.import_module('workbench.cloud_job'))  # Binds the fake storage.
    runner = tmp_path/'runner.py'
    runner.write_text(FAKE_RUNNER if works else 'import sys; print("boom", file=sys.stderr); sys.exit(3)')
    real = subprocess.Popen
    monkeypatch.setattr(cloud_job.subprocess, 'Popen', lambda cmd, **kw: real([sys.executable, str(runner), *cmd[3:]], **kw))
    monkeypatch.setenv('BUCKET', 'b')
    monkeypatch.setenv('JOB_ID', 'j1')
    monkeypatch.setattr(cloud_job, 'WORK', tmp_path/'work')
    if works:
        cloud_job.main()
        assert statuses[-1]['state'] == 'done' and statuses[-1]['load_seconds'] is not None
        assert json.loads(objects['jobs/j1/notes.json'])['notes'][0]['pitch'] == 60 and objects['jobs/j1/muscriptor.mid'] == b'MThd'
    else:
        with pytest.raises(SystemExit):
            cloud_job.main()
        assert statuses[-1]['state'] == 'failed' and 'boom' in statuses[-1]['error']
        assert b'boom' in objects['jobs/j1/log.txt'] and 'jobs/j1/notes.json' not in objects
    assert statuses[0]['detail'].startswith('GPU 已启动')
