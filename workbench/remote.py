"""Client for the GPU transcription worker on the other computer (workbench/gpu_worker.py).

The worker is found from WORKBENCH_GPU_URL + WORKBENCH_GPU_TOKEN in .env, or from the
.runtime/gpu-worker.json file it writes into the shared project folder when it starts.
"""
import json
import os
import threading
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
ANNOUNCE = Path(os.environ.get('WORKBENCH_GPU_FILE', ROOT/'.runtime'/'gpu-worker.json'))
LABEL = 'RTX 4060 Ti'


class RemoteError(RuntimeError):
    pass


def config():
    """{'urls': [...], 'token': ...} or None when no worker has been set up."""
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
    def __init__(self, url, secret, session=None):
        self.url, self.session = url, session or requests.Session()
        self.session.headers['Authorization'] = 'Bearer '+secret

    def call(self, method, path, timeout=(3, 30), **kwargs):
        try:
            response = self.session.request(method, self.url+path, timeout=timeout, **kwargs)
        except requests.RequestException as exc:
            raise RemoteError(f'连接不到 {LABEL} 电脑（{type(exc).__name__}）') from None
        if response.status_code == 401:
            raise RemoteError(f'{LABEL} 电脑拒绝了令牌：请重新运行那台电脑上的 start_gpu_worker.bat，或更新 .env 里的 WORKBENCH_GPU_TOKEN。')
        if not response.ok:
            try:
                detail = response.json().get('detail')
            except ValueError:
                detail = None
            raise RemoteError(f'{LABEL} 电脑返回错误 {response.status_code}：{detail or response.text[:200]}')
        return response

    def health(self, timeout=(1, 3)):
        return self.call('GET', '/health', timeout=timeout).json()

    def upload(self, wav, label, progress):
        headers = {'Content-Type': 'audio/wav', 'X-Job-Label': label.encode('ascii', 'ignore').decode()[:120]}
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


_cache = {'at': 0., 'value': None}
_lock = threading.Lock()


def find(max_age=5.):
    """The first reachable worker address: {'available', 'client', 'device', 'detail'} (cached briefly)."""
    with _lock:
        if time.time()-_cache['at'] < max_age and _cache['value'] is not None:
            return _cache['value']
        cfg = config()
        if not cfg:
            value = {'available': False, 'configured': False, 'detail': '未设置：在那台电脑上运行 scripts/start_gpu_worker.bat'}
        else:
            value = {'available': False, 'configured': True, 'detail': f'{LABEL} 电脑没有开机或转录服务没有运行'}
            for url in cfg['urls']:
                client = Client(url, cfg['token'])
                try:
                    health = client.health()
                except RemoteError as exc:
                    if '令牌' in str(exc):
                        value['detail'] = str(exc)
                        break
                    continue
                device = health.get('device') or {}
                queue = '空闲' if not health.get('busy') else f"正在转录，另有 {health.get('waiting', 0)} 首排队"
                value = {'available': bool(health.get('weights')), 'configured': True, 'client': client, 'url': url,
                         'device': device, 'host': health.get('host'),
                         'detail': f"{device.get('name', LABEL)} · {url.split('//')[-1]} · {queue}" if health.get('weights') else '那台电脑缺少 MuScriptor 权重'}
                break
        _cache.update(at=time.time(), value=value)
        return value


def forget():
    with _lock:
        _cache.update(at=0., value=None)
