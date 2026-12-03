"""Clients for the transcription workers on other computers (workbench/gpu_worker.py).

Two kinds of worker:
  gpu    the RTX 4060 Ti PC on the local network. Found from WORKBENCH_GPU_URL + WORKBENCH_GPU_TOKEN
         in .env, or from the .runtime/gpu-worker.json file it writes into the shared project folder.
  cloud  a rented GPU server reached over SSH (WORKBENCH_CLOUD_SSH=user@host:port in .env; several
         servers separated by commas are tried in order and the first one that answers is used). The
         workbench opens the SSH tunnel itself and reads the worker's token over SSH, so no port is
         exposed on the internet and the token is never written on this Mac.
"""
import atexit
import json
import os
import shlex
import socket
import subprocess
import threading
import time
from pathlib import Path

import requests

from . import settings

ROOT = Path(__file__).resolve().parents[1]
ANNOUNCE = Path(os.environ.get('WORKBENCH_GPU_FILE', ROOT/'.runtime'/'gpu-worker.json'))
LABEL = 'RTX 4060 Ti'
BUILTIN_LABELS = {'gpu': LABEL, 'cloud': '云 GPU', 'gcp': 'Google Cloud GPU'}  # gcp: workbench/cloud_run.py


def _labels():
    """Built-in remote targets plus the GPUs an administrator added in the console (settings.py)."""
    return {**BUILTIN_LABELS, **{d['id']: d.get('label') or d['id'] for d in settings.custom_devices()}}


LABELS = settings.Live(_labels)
TARGETS = LABELS  # `target in TARGETS` and iteration both follow the current settings.


class RemoteError(RuntimeError):
    pass


def config(target='gpu'):
    """{'urls': [...], 'token': ...} (or {'tunnels': [...]} for the cloud) or None when not set up."""
    if target == 'gcp':
        from . import cloud_run
        return cloud_run.config()
    custom = settings.device(target) if target not in BUILTIN_LABELS else None
    if custom and custom.get('kind') == 'worker':
        secret = settings.env_value(custom.get('token_env') or '')
        return {'urls': [custom['url'].rstrip('/')], 'token': secret} if custom.get('url') and secret else None
    if custom and custom.get('kind') == 'ssh':
        index = 40+[d['id'] for d in settings.custom_devices()].index(target)
        return {'tunnels': [tunnel_for(custom['ssh'], index, custom.get('ssh_key') or None, custom.get('home') or None)]}
    if target == 'cloud':
        specs = [s.strip() for s in os.environ.get('WORKBENCH_CLOUD_SSH', '').split(',') if s.strip()]
        return {'tunnels': [tunnel_for(spec, i) for i, spec in enumerate(specs)]} if specs else None
    url, secret = os.environ.get('WORKBENCH_GPU_URL'), os.environ.get('WORKBENCH_GPU_TOKEN')
    if url and secret:
        return {'urls': [url.rstrip('/')], 'token': secret}
    try:
        data = json.loads(ANNOUNCE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if data.get('urls') and data.get('token'):
        return {'urls': [u.rstrip('/') for u in data['urls']][:4], 'token': data['token']}
    return None


class Tunnel:
    """ssh -L from 127.0.0.1:<local port> to the worker on the server's own 127.0.0.1:8011."""

    # Where start.sh keeps the worker: /root/puyadao (system disk, so it survives copying the instance's
    # image to a new one), or /root/autodl-tmp/puyadao on the first server.
    HOMES = ('/root/puyadao', '/root/autodl-tmp/puyadao')

    def __init__(self, spec, key=None, local_port=18011, remote_port=8011, home=None):
        target, _, port = spec.rpartition(':') if spec.rpartition(':')[2].isdigit() else (spec, '', '22')
        self.spec, self.target, self.port = spec, target, port
        self.key = os.path.expanduser(key or '~/.ssh/puyadao_cloud')
        self.local_port, self.remote_port, self.home = int(local_port), int(remote_port), home
        self.process = None
        self.secret = None
        self.lock = threading.Lock()
        self.url = f'http://127.0.0.1:{self.local_port}'

    def ssh(self, *extra):
        return ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', '-o', 'StrictHostKeyChecking=accept-new',
                '-i', self.key, '-p', self.port, *extra, self.target]

    def open(self):
        try:
            with socket.create_connection(('127.0.0.1', self.local_port), .3):
                return True
        except OSError:
            return False

    def ensure(self):
        with self.lock:
            if self.process and self.process.poll() is None and self.open():
                return self.url
            if self.process and self.process.poll() is None:
                self.process.kill()
            self.process = subprocess.Popen(
                self.ssh('-N', '-o', 'ExitOnForwardFailure=yes', '-o', 'ServerAliveInterval=20', '-o', 'ServerAliveCountMax=3',
                         '-L', f'127.0.0.1:{self.local_port}:127.0.0.1:{self.remote_port}'),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            deadline = time.time()+12
            while time.time() < deadline:
                if self.process.poll() is not None:
                    reason = (self.process.stderr.read() or '').strip().splitlines()
                    raise RemoteError('云服务器连不上（可能没有开机）：'+(reason[-1][:160] if reason else f'ssh 退出码 {self.process.returncode}'))
                if self.open():
                    return self.url
                time.sleep(.2)
            self.process.kill()
            raise RemoteError('云服务器连接超时')

    def token(self, refresh=False):
        if self.secret and not refresh:
            return self.secret
        try:
            homes = [self.home] if self.home else self.HOMES
            command = ' || '.join(f'cat {shlex.quote(h+"/worker-token.txt")} 2>/dev/null' for h in homes)
            done = subprocess.run(self.ssh() + [command], capture_output=True, text=True, timeout=25)
        except subprocess.TimeoutExpired:
            raise RemoteError('云服务器连接超时') from None
        if done.returncode or len(done.stdout.strip()) < 20:
            reason = (done.stderr.strip().splitlines() or [''])[-1][:160]
            raise RemoteError('读不到云服务器上的转录服务令牌：'+(reason or '服务还没有启动过'))
        self.secret = done.stdout.strip()
        return self.secret

    def close(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()


_tunnels = {}


def tunnel_for(spec, index=0, key=None, home=None):
    """One tunnel per server, each on its own local port, so a job's saved url names its server."""
    port = int(os.environ.get('WORKBENCH_CLOUD_PORT', 18011))+index
    key, home = key or os.environ.get('WORKBENCH_CLOUD_KEY'), home or os.environ.get('WORKBENCH_CLOUD_HOME')
    if (spec, port, key, home) not in _tunnels:
        _tunnels[spec, port, key, home] = Tunnel(spec, key, port, home=home)
    return _tunnels[spec, port, key, home]


atexit.register(lambda: [t.close() for t in _tunnels.values()])


class Upload:
    """A file body with a known length (so requests sends Content-Length) that reports progress."""

    def __init__(self, handle, size, progress):
        self.handle, self.size, self.sent, self.progress = handle, size, 0, progress

    def __len__(self):
        return self.size

    def read(self, amount=-1):
        chunk = self.handle.read(amount if amount and amount > 0 else 1 << 20)
        self.sent += len(chunk)
        if chunk:
            self.progress(self.sent/max(1, self.size))
        return chunk


class Client:
    def __init__(self, url, secret, session=None, label=LABEL, before=None):
        self.url, self.session, self.label, self.before = url, session or requests.Session(), label, before
        self.session.headers['Authorization'] = 'Bearer '+secret

    def call(self, method, path, timeout=(3, 30), **kwargs):
        if self.before:
            self.before()  # Reopen the SSH tunnel if it dropped.
        try:
            response = self.session.request(method, self.url+path, timeout=timeout, **kwargs)
        except requests.RequestException as exc:
            raise RemoteError(f'连接不到{self.label}（{type(exc).__name__}）') from None
        if response.status_code == 401:
            raise RemoteError(f'{self.label}拒绝了令牌：请重新启动那边的转录服务，或更新 .env 里的令牌。')
        if not response.ok:
            try:
                detail = response.json().get('detail')
            except ValueError:
                detail = None
            raise RemoteError(f'{self.label}返回错误 {response.status_code}：{detail or response.text[:200]}')
        return response

    def health(self, timeout=(1, 3)):
        return self.call('GET', '/health', timeout=timeout).json()

    def upload(self, wav, label, progress, transcriber='muscriptor-large'):
        headers = {'Content-Type': 'audio/wav', 'X-Job-Label': label.encode('ascii', 'ignore').decode()[:120]}
        if transcriber != 'muscriptor-large':
            headers['X-Transcriber'] = transcriber
        with wav.open('rb') as handle:
            return self.call('POST', '/jobs', timeout=(5, 600), data=Upload(handle, wav.stat().st_size, progress), headers=headers).json()

    def status(self, job_id):
        return self.call('GET', f'/jobs/{job_id}', timeout=(3, 15)).json()

    def cancel(self, job_id):
        return self.call('POST', f'/jobs/{job_id}/cancel', timeout=(3, 10)).json()

    def download(self, job_id, name, dest):
        response = self.call('GET', f'/jobs/{job_id}/files/{name}', timeout=(3, 120))
        dest.parent.mkdir(parents=True, exist_ok=True)
        partial = dest.with_name(dest.name+'.part')
        partial.write_bytes(response.content)
        os.replace(partial, dest)


def describe(client, health, where):
    device = health.get('device') or {}
    queue = '空闲' if not health.get('busy') else f"正在转录，另有 {health.get('waiting', 0)} 首排队"
    return {'available': bool(health.get('weights')), 'configured': True, 'client': client, 'url': client.url,
            'device': device, 'host': health.get('host'), 'transcribers': health.get('transcribers', ['muscriptor-large']),
            'detail': f"{device.get('name', client.label)} · {where} · {queue}" if health.get('weights') else '那边缺少 MuScriptor 权重'}


def probe(target):
    if target == 'gcp':
        from . import cloud_run
        return cloud_run.probe()
    cfg = config(target)
    label = LABELS.get(target, target)
    if not cfg and target == 'cloud':
        return {'available': False, 'configured': False, 'detail': '未设置：在 .env 写 WORKBENCH_CLOUD_SSH=用户@主机:端口'}
    if not cfg and target not in BUILTIN_LABELS:
        return {'available': False, 'configured': False, 'detail': '未设置令牌：请在管理员控制台填写这台显卡的转录服务令牌'}
    if not cfg:
        return {'available': False, 'configured': False, 'detail': '未设置：在那台电脑上运行 scripts/start_gpu_worker.bat'}
    if 'tunnels' in cfg:
        failures = []
        for tunnel in cfg['tunnels']:
            found = probe_tunnel(tunnel, label)
            if found['available']:
                return found
            failures.append(found['detail'] if len(cfg['tunnels']) == 1 else f"{tunnel.target.split('@')[-1]}：{found['detail']}")
        return {'available': False, 'configured': True, 'detail': '；'.join(failures)}
    value = {'available': False, 'configured': True, 'detail': f'{label} 电脑没有开机或转录服务没有运行'}
    for url in cfg['urls']:
        client = Client(url, cfg['token'], label=f'{label} 电脑')
        try:
            return describe(client, client.health(), url.split('//')[-1])
        except RemoteError as exc:
            if '令牌' in str(exc):
                value['detail'] = str(exc)
                break
    return value


def probe_tunnel(tunnel, label):
    try:
        tunnel.ensure()
        for attempt in range(2):
            client = Client(tunnel.url, tunnel.token(refresh=attempt > 0), label=label, before=tunnel.ensure)
            try:
                return describe(client, client.health(timeout=(3, 8)), tunnel.target.split('@')[-1])
            except RemoteError as exc:
                if '令牌' not in str(exc) or attempt:
                    raise
    except RemoteError as exc:
        detail = str(exc)
        if detail.startswith('连接不到'):
            detail = '云服务器已连上，但转录服务没有运行'
        return {'available': False, 'configured': True, 'detail': detail}


_cache = {}
_lock = threading.Lock()
_probing = {}


def _entry(target):
    """Call with _lock held. Targets come and go with the console settings, so entries are made on first use."""
    _probing.setdefault(target, threading.Lock())
    return _cache.setdefault(target, {'at': 0., 'value': None, 'checking': False})


def refresh(target):
    with _lock:
        _entry(target)
        probing = _probing[target]
    with probing:
        try:
            value = probe(target)
        except Exception as exc:  # e.g. no ssh binary; never leave the check hanging.
            value = {'available': False, 'configured': True, 'detail': f'检测失败：{type(exc).__name__}'}
        with _lock:
            _entry(target).update(at=time.time(), value=value, checking=False)
        return value


def find(target='gpu', max_age=5., wait=True):
    """{'available', 'client', 'device', 'detail'}, cached briefly. wait=False never blocks: it returns the
    last answer and checks again in the background (the SSH connection can take seconds)."""
    with _lock:
        entry = _entry(target)
        if entry['value'] is not None and time.time()-entry['at'] < max_age:
            return entry['value']
        if not wait:
            if not entry['checking']:
                entry['checking'] = True
                threading.Thread(target=refresh, args=(target,), daemon=True).start()
            return entry['value'] or {'available': False, 'configured': True, 'detail': '正在检测…'}
    return refresh(target)


def forget():
    with _lock:
        for entry in _cache.values():
            entry.update(at=0., value=None, checking=False)
