"""Piano transcription client: one execution of the existing MuScriptor Cloud Run GPU job per song, running
workbench/piano_runner.py in its image. The job, its image and its defaults stay as deployed; guitar jobs are
not affected. Uses the same WORKBENCH_GCP_JOB / WORKBENCH_GCP_BUCKET settings as cloud_run.py.
"""
import json
import uuid
from pathlib import Path

from . import cloud_run, remote

RUNNER = Path(__file__).with_name('piano_runner.py')
SEPARATOR = Path(__file__).with_name('piano_separator.py')
SHEETSAGE = Path(__file__).with_name('piano_sheetsage.py')
# The scripts travel through the private bucket: container arguments have a size limit.
BOOTSTRAP = ("import os;from google.cloud import storage;"
             "b=storage.Client().bucket(os.environ['BUCKET']).blob('jobs/'+os.environ['JOB_ID']+'/runner.py');"
             "exec(compile(b.download_as_bytes(),'piano_runner.py','exec'),{'__name__':'__main__'})")
# What one execution can make, and the files of each.
PARTS = {'muscriptor': ('muscriptor.mid', 'notes.json'), 'piano': ('piano-stem.mid', 'piano-mix.mid', 'piano.json'),
         'lead': ('lead.wav',), 'tune': ('tune.npz', 'harmony.json'),
         'beats': ('beats.json',)}
# Scores can be made without these; the job goes on when one of them fails.
OPTIONAL = ('lead', 'tune', 'beats')


class PianoClient(cloud_run.JobClient):
    def upload(self, wav, label, progress, parts=tuple(PARTS)):
        """Send the song and start the GPU for the parts that are not already here."""
        job_id = uuid.uuid4().hex[:12]
        with wav.open('rb') as handle:
            self.write(f'jobs/{job_id}/song.wav', remote.Upload(handle, wav.stat().st_size, progress), 'audio/wav', timeout=(5, 600))
        self.write(f'jobs/{job_id}/runner.py', RUNNER.read_bytes(), 'text/x-python')
        if 'lead' in parts:
            self.write(f'jobs/{job_id}/separator.py', SEPARATOR.read_bytes(), 'text/x-python')
        if 'tune' in parts or 'beats' in parts:
            self.write(f'jobs/{job_id}/sheetsage.py', SHEETSAGE.read_bytes(), 'text/x-python')
        container = {'env': [{'name': 'JOB_ID', 'value': job_id}, {'name': 'RUN_PARTS', 'value': ','.join(parts)}],
                     'args': ['python', '-c', BOOTSTRAP]}
        operation = self.call('POST', cloud_run.RUN+self.job+':run', json={'overrides': {'containerOverrides': [container]}}).json()
        execution = (operation.get('metadata') or {}).get('name')
        if not execution:
            raise remote.RemoteError('Google Cloud 没有返回任务执行编号')
        self.executions[job_id] = execution
        self.write(f'jobs/{job_id}/execution.json', json.dumps({'execution': execution, 'label': label}), 'application/json')
        return {'id': job_id}


_clients = {}


def find(max_age=0):
    """The live state of the Google Cloud job with a piano client, or a RuntimeError saying why it cannot be used.
    There is no other device to fall back to: piano models never run on this Mac."""
    found = remote.find('gcp', max_age=max_age)
    if not found.get('available'):
        raise RuntimeError(f"Google Cloud 不可用：{found.get('detail') or '未连接'}")
    cfg = cloud_run.config()
    if not cfg:
        raise RuntimeError('Google Cloud 不可用：还没有设置 WORKBENCH_GCP_JOB 和 WORKBENCH_GCP_BUCKET')
    key = (cfg['job'], cfg['bucket'])
    return dict(found, client=_clients.setdefault(key, PianoClient(*key)))
