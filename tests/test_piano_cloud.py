"""Piano transcription on the existing Google Cloud job: the client, and the script it runs there."""
import ast
import json
from pathlib import Path

import pytest

from tests.test_cloud_run import BUCKET, JOB, FakeGoogle, Token
from workbench import cloud_run, piano_cloud, remote


def client(google):
    return piano_cloud.PianoClient(JOB, BUCKET, session=google, token=Token())


@pytest.mark.parametrize('parts', [('muscriptor', 'piano', 'lead', 'tune'), ('piano',), ('lead',), ('tune',), ('beats',)])
def test_the_piano_script_runs_once_on_the_existing_job(tmp_path, parts):
    google = FakeGoogle()
    wav = tmp_path/'song.wav'
    wav.write_bytes(b'RIFF'+b'\0'*5000)
    c = client(google)
    job_id = c.upload(wav, 'abc', lambda fraction: None, parts=parts)['id']
    assert google.objects[f'jobs/{job_id}/song.wav'] == wav.read_bytes()
    assert google.objects[f'jobs/{job_id}/runner.py'] == piano_cloud.RUNNER.read_bytes()
    assert google.objects.get(f'jobs/{job_id}/separator.py') == (piano_cloud.SEPARATOR.read_bytes() if 'lead' in parts else None)
    assert google.objects.get(f'jobs/{job_id}/sheetsage.py') == (piano_cloud.SHEETSAGE.read_bytes() if {'tune', 'beats'} & set(parts) else None)
    assert google.runs == [{'overrides': {'containerOverrides': [{
        'env': [{'name': 'JOB_ID', 'value': job_id}, {'name': 'RUN_PARTS', 'value': ','.join(parts)}],
        'args': ['python', '-c', piano_cloud.BOOTSTRAP]}]}}]  # The image and the job's defaults stay as deployed.
    google.objects[f'jobs/{job_id}/status.json'] = json.dumps({'state': 'running', 'stage': 'transcribing', 'completed': 2, 'total': 9}).encode()
    assert client(google).status(job_id)['completed'] == 2
    c.cancel(job_id)
    assert google.cancelled


def test_the_scripts_are_valid_python():
    ast.parse(piano_cloud.BOOTSTRAP)
    for script in (piano_cloud.RUNNER, piano_cloud.SEPARATOR, piano_cloud.SHEETSAGE):
        ast.parse(Path(script).read_text(encoding='utf-8'))


def test_there_is_no_other_device_to_fall_back_to(monkeypatch):
    monkeypatch.setattr(remote, 'find', lambda target, max_age=0: {'available': False, 'detail': '配额不足'})
    with pytest.raises(RuntimeError, match='Google Cloud 不可用：配额不足'):
        piano_cloud.find()


def test_the_piano_client_uses_the_configured_job(monkeypatch):
    monkeypatch.setenv('WORKBENCH_GCP_JOB', JOB)
    monkeypatch.setenv('WORKBENCH_GCP_BUCKET', BUCKET)
    asked = []
    monkeypatch.setattr(remote, 'find', lambda target, max_age=0: asked.append(target) or {'available': True, 'url': 'gcp:'+JOB, 'detail': ''})
    found = piano_cloud.find()
    assert asked == ['gcp'] and isinstance(found['client'], piano_cloud.PianoClient)
    assert isinstance(found['client'], cloud_run.JobClient)
