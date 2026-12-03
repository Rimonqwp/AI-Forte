"""The workbench's "Google Cloud" device: the MuScriptor Cloud Run GPU job (workbench/cloud_job.py,
deployed by scripts/deploy_muscriptor_gpu.py).

.env: WORKBENCH_GCP_JOB=projects/<project>/locations/<region>/jobs/<job> and WORKBENCH_GCP_BUCKET=<bucket>.
Calls Google's APIs as the user signed in to the gcloud CLI (gcloud auth print-access-token), so no key is
stored here. Per song: upload song.wav to gs://<bucket>/jobs/<id>/, run one execution of the job with
JOB_ID=<id> (Cloud Run starts a GPU instance just for it and billing stops when it exits), follow its
status.json, then download the results. Same interface as remote.Client, so jobs.py treats it alike.
"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import quote

import requests

from .remote import RemoteError, Upload

LABEL = 'Google Cloud GPU'
DEVICE = {'kind': 'cuda', 'name': 'NVIDIA RTX PRO 6000', 'memory_gb': 96}
REGIONS = {'asia-southeast1': '新加坡', 'asia-south2': '德里', 'europe-west4': '荷兰', 'us-central1': '爱荷华'}
STORAGE = 'https://storage.googleapis.com'
RUN = 'https://run.googleapis.com/v2/'
STARTING = '正在等 Google Cloud 分配 GPU 并启动（一般 1–4 分钟，这段不计费）'


def config():
    job, bucket = os.environ.get('WORKBENCH_GCP_JOB'), os.environ.get('WORKBENCH_GCP_BUCKET')
    return {'job': job.strip('/'), 'bucket': bucket} if job and bucket else None


def gcloud():
    found = os.environ.get('WORKBENCH_GCLOUD') or shutil.which('gcloud')
    home = Path.home()/'google-cloud-sdk'/'bin'/'gcloud'
    return found or (str(home) if home.exists() else None)


class Token:
    """The gcloud user's access token, refreshed before its hour runs out."""

    def __init__(self):
        self.value, self.at, self.lock = None, 0., threading.Lock()

    def get(self, refresh=False):
        with self.lock:
            if self.value and not refresh and time.time()-self.at < 40*60:
                return self.value
            command = gcloud()
            if not command:
                raise RemoteError('这台 Mac 没有安装 Google Cloud CLI')
            env = dict(os.environ)
            if 'CLOUDSDK_PYTHON' not in env and sys.version_info >= (3, 10):
                env['CLOUDSDK_PYTHON'] = sys.executable  # gcloud needs Python 3.10+; macOS ships 3.9.
            try:
                done = subprocess.run([command, 'auth', 'print-access-token'], capture_output=True, text=True, timeout=40, env=env)
            except subprocess.TimeoutExpired:
                raise RemoteError('gcloud 取登录凭证超时') from None
            if done.returncode or not done.stdout.strip():
                reason = (done.stderr.strip().splitlines() or [''])[-1][:160]
                raise RemoteError('gcloud 没有登录或登录已过期，请运行 gcloud auth login'+(f'：{reason}' if reason else ''))
            self.value, self.at = done.stdout.strip().splitlines()[-1], time.time()
            return self.value


_token = Token()


class JobClient:
    def __init__(self, job, bucket, session=None, token=None):
        self.job, self.bucket = job, bucket
        self.region = job.split('/locations/')[-1].split('/')[0]
        self.url = 'gcp:'+job  # What remote.json remembers to resume the same job after a restart.
        self.label = LABEL
        self.session = session or requests.Session()
        self.token = token or _token
        self.executions = {}

    def call(self, method, url, timeout=(5, 30), ok404=False, **kwargs):
        for attempt in range(2):
            headers = {**kwargs.pop('headers', {}), 'Authorization': 'Bearer '+self.token.get(refresh=attempt > 0)}
            try:
                response = self.session.request(method, url, timeout=timeout, headers=headers, **kwargs)
            except requests.RequestException as exc:
                raise RemoteError(f'连接不到 Google Cloud（{type(exc).__name__}）') from None
            if response.status_code != 401:
                break
            kwargs['headers'] = headers
        if ok404 and response.status_code == 404:
            return None
        if not response.ok:
            try:
                detail = response.json().get('error', {}).get('message')
            except ValueError:
                detail = None
            raise RemoteError(f'Google Cloud 返回错误 {response.status_code}：{(detail or response.text)[:200]}')
        return response

    def object_url(self, name, media=False):
        return f'{STORAGE}/storage/v1/b/{self.bucket}/o/{quote(name, safe="")}'+('?alt=media' if media else '')

    def read_json(self, name):
        response = self.call('GET', self.object_url(name, media=True), ok404=True)
        return response.json() if response is not None else None

    def write(self, name, data, content_type, timeout=(5, 30)):
        return self.call('POST', f'{STORAGE}/upload/storage/v1/b/{self.bucket}/o', timeout=timeout, data=data,
                         params={'uploadType': 'media', 'name': name}, headers={'Content-Type': content_type})

    def health(self):
        job = self.call('GET', RUN+self.job).json()
        ready = (job.get('terminalCondition') or {}).get('state') == 'CONDITION_SUCCEEDED'
        env = {e.get('name'): e.get('value') for c in job.get('template', {}).get('template', {}).get('containers', []) for e in c.get('env', [])}
        weights = self.call('GET', self.object_url(env.get('WEIGHTS_OBJECT', 'models/muscriptor-large-fp16.safetensors')), ok404=True)
        return {'ready': ready, 'weights': weights is not None}

    def upload(self, wav, label, progress, transcriber='muscriptor-large'):
        job_id = uuid.uuid4().hex[:12]
        container = {'env': [{'name': 'JOB_ID', 'value': job_id}]}
        if transcriber == 'dettato':
            runner = Path(__file__).with_name('dettato_runner.py').read_text(encoding='utf-8')
            container['args'] = ['python', '-c', runner, '--cloud']
        elif transcriber != 'muscriptor-large':
            raise RemoteError('不支持的转录模型')
        with wav.open('rb') as handle:
            self.write(f'jobs/{job_id}/song.wav', Upload(handle, wav.stat().st_size, progress), 'audio/wav', timeout=(5, 600))
        operation = self.call('POST', RUN+self.job+':run', json={'overrides': {'containerOverrides': [container]}}).json()
        execution = (operation.get('metadata') or {}).get('name')
        if not execution:
            raise RemoteError('Google Cloud 没有返回任务执行编号')
        self.executions[job_id] = execution
        self.write(f'jobs/{job_id}/execution.json', json.dumps({'execution': execution, 'label': label}), 'application/json')
        return {'id': job_id}

    def execution(self, job_id):
        if job_id not in self.executions:
            sent = self.read_json(f'jobs/{job_id}/execution.json')
            if not sent:
                raise RemoteError(f'Google Cloud 上找不到任务 {job_id}')
            self.executions[job_id] = sent['execution']
        return self.call('GET', RUN+self.executions[job_id]).json()

    def status(self, job_id):
        status = self.read_json(f'jobs/{job_id}/status.json')
        if status and status['state'] in ('done', 'failed'):
            return status
        execution = self.execution(job_id)
        if execution.get('cancelledCount'):
            return {'state': 'cancelled', 'error': '已取消'}
        if execution.get('completionTime') or execution.get('failedCount'):
            status = self.read_json(f'jobs/{job_id}/status.json')  # It may have finished since the first read.
            if status and status['state'] in ('done', 'failed'):
                return status
            reasons = [c.get('message') for c in execution.get('conditions', []) if c.get('state') == 'CONDITION_FAILED' and c.get('message')]
            return {'state': 'failed', 'error': (reasons or ['GPU 任务意外结束'])[0][:300]}
        if status:
            return status
        return {'state': 'running', 'stage': 'starting', 'completed': 0, 'total': 0, 'load_seconds': None, 'detail': STARTING}

    def cancel(self, job_id):
        if job_id not in self.executions:
            self.execution(job_id)
        self.call('POST', RUN+self.executions[job_id]+':cancel', json={})
        return {'state': 'cancelled'}

    def download(self, job_id, name, dest):
        response = self.call('GET', self.object_url(f'jobs/{job_id}/{name}', media=True), timeout=(5, 120))
        dest.parent.mkdir(parents=True, exist_ok=True)
        partial = dest.with_name(dest.name+'.part')
        partial.write_bytes(response.content)
        os.replace(partial, dest)


_clients = {}


def probe():
    cfg = config()
    if not cfg:
        return {'available': False, 'configured': False, 'detail': '未部署：运行 scripts/deploy_muscriptor_gpu.py'}
    key = (cfg['job'], cfg['bucket'])
    client = _clients.setdefault(key, JobClient(*key))
    where = REGIONS.get(client.region, client.region)
    try:
        health = client.health()
    except RemoteError as exc:
        return {'available': False, 'configured': True, 'detail': str(exc)}
    if not health['ready']:
        return {'available': False, 'configured': True, 'detail': 'Cloud Run 任务还没部署好'}
    if not health['weights']:
        return {'available': False, 'configured': True, 'detail': '存储桶里缺少 MuScriptor 权重'}
    return {'available': True, 'configured': True, 'client': client, 'url': client.url, 'device': DEVICE,
            'transcribers': ['muscriptor-large', 'dettato'],
            'host': f'Cloud Run {client.region}', 'detail': f"{DEVICE['name']} · {where} · 按需启动，只在转录时计费"}
