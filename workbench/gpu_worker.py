"""MuScriptor transcription worker for another computer's NVIDIA GPU (the RTX 4060 Ti PC).

Start it with scripts/start_gpu_worker.bat on that computer. It listens on the local network
(port 8011) and only accepts requests carrying the token it generated on first start.

On start it writes .runtime/gpu-worker.json into the project folder. When the project folder is
the shared network folder the Mac workbench also uses, the Mac finds the worker from that file and
offers it on the workbench page. Otherwise copy the address and token it prints into the Mac's .env
as WORKBENCH_GPU_URL and WORKBENCH_GPU_TOKEN.

  GET  /health                   device, memory, queue
  POST /jobs                     request body = song.wav; returns the job
  GET  /jobs/{id}                state and progress
  GET  /jobs/{id}/files/{name}   notes.json, muscriptor.mid, log.txt
  POST /jobs/{id}/cancel

Every job keeps its audio and results in <worker home>/jobs/<id>/.
"""
import importlib.util
import json
import os
import platform
import queue
import secrets
import socket
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse

ROOT = Path(__file__).resolve().parents[1]
PORT = int(os.environ.get('GPU_WORKER_PORT', '8011'))
HOME = Path(os.environ.get('GPU_WORKER_HOME') or Path(os.environ.get('LOCALAPPDATA') or Path.home()/'.cache')/'puyadao-workbench')
SOURCE_WEIGHTS = Path(os.environ.get('MUSCRIPTOR_WEIGHTS', ROOT/'models'/'muscriptor-large'/'model.safetensors'))
WEIGHTS = HOME/'models'/'muscriptor-large.safetensors'
ANNOUNCE = Path(os.environ.get('GPU_WORKER_ANNOUNCE', ROOT/'.runtime'/'gpu-worker.json'))
FILES = ('notes.json', 'muscriptor.mid', 'dettato.mid', 'log.txt')
MAX_UPLOAD = 400 << 20
VERSION = 1


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name+'.part')
    partial.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(partial, path)


def token():
    path = HOME/'worker-token.txt'
    try:
        value = path.read_text(encoding='utf-8').strip()
        if len(value) >= 20:
            return value
    except OSError:
        pass
    value = secrets.token_urlsafe(24)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding='utf-8')
    return value


def device_info():
    """Ask a separate Python process, so this server never holds GPU memory itself."""
    code = ('import json, torch\n'
            'if torch.cuda.is_available():\n'
            '    p = torch.cuda.get_device_properties(0)\n'
            '    print(json.dumps({"kind": "cuda", "name": p.name, "memory_gb": round(p.total_memory/2**30, 1),'
            ' "cuda": torch.version.cuda, "torch": torch.__version__}))\n'
            'elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():\n'
            '    print(json.dumps({"kind": "mps", "name": "Apple MPS", "memory_gb": None, "cuda": None, "torch": torch.__version__}))\n'
            'else:\n'
            '    print(json.dumps({"kind": "cpu", "name": "CPU", "memory_gb": None, "cuda": None, "torch": torch.__version__}))\n')
    done = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=180)
    if done.returncode:
        raise SystemExit('无法载入 torch：'+done.stderr.strip()[-500:])
    return json.loads(done.stdout.strip().splitlines()[-1])


def copy_weights():
    """A copy on this computer's own disk loads much faster than one on the network share."""
    if not SOURCE_WEIGHTS.exists():
        if WEIGHTS.exists():
            return
        raise SystemExit(f'找不到 MuScriptor 权重：{SOURCE_WEIGHTS}\n'
                         f'请把 model.safetensors 放到 {WEIGHTS}，或设置 MUSCRIPTOR_WEIGHTS 指向它。')
    size = SOURCE_WEIGHTS.stat().st_size
    if WEIGHTS.exists() and WEIGHTS.stat().st_size == size:
        return
    WEIGHTS.parent.mkdir(parents=True, exist_ok=True)
    partial = WEIGHTS.with_suffix('.part')
    copied, shown = 0, 0
    print(f'首次使用：复制权重到本机硬盘（{size >> 20} MB）', flush=True)
    with SOURCE_WEIGHTS.open('rb') as src, partial.open('wb') as dst:
        while chunk := src.read(64 << 20):
            dst.write(chunk)
            copied += len(chunk)
            if copied-shown >= 512 << 20 or copied == size:
                shown = copied
                print(f'  {copied >> 20}/{size >> 20} MB', flush=True)
    os.replace(partial, WEIGHTS)


def addresses():
    """This computer's LAN addresses, the one on the default route first."""
    found = []
    for target in ('192.168.50.4', '8.8.8.8'):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                probe.connect((target, 80))  # UDP connect sends nothing; it only picks the interface.
                found.append(probe.getsockname()[0])
        except OSError:
            pass
    try:
        found += [info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    wanted = os.environ.get('GPU_WORKER_ADVERTISE')
    if wanted:
        found.insert(0, wanted)
    return [a for i, a in enumerate(found) if a not in found[:i] and not a.startswith('127.')][:4]


class Worker:
    """One song at a time: the GPU runs a single MuScriptor process."""

    def __init__(self, home=HOME, weights=WEIGHTS, command=None):
        self.home = Path(home)
        self.weights = Path(weights)
        self.command = command or [sys.executable, '-m', 'workbench.transcribe_runner']
        self.jobs = {}
        self.lock = threading.Lock()
        self.queue = queue.Queue()
        self.process = None
        self.current = None
        threading.Thread(target=self.work, daemon=True).start()

    def folder(self, job_id):
        if not job_id.isalnum() or len(job_id) > 40:
            raise KeyError(job_id)
        return self.home/'jobs'/job_id

    def save(self, job):
        job['updated_at'] = time.time()
        write_json(self.folder(job['id'])/'job.json', job)

    def update(self, job_id, **changes):
        with self.lock:
            job = self.jobs[job_id]
            job.update(changes)
            self.save(job)
            return dict(job)

    def get(self, job_id):
        with self.lock:
            return dict(self.jobs[job_id])

    def create(self, label='', transcriber='muscriptor-large'):
        job_id = uuid.uuid4().hex[:12]
        job = {'id': job_id, 'state': 'uploading', 'transcriber': transcriber, 'label': label[:120], 'created_at': time.time(), 'stage': '',
               'completed': 0, 'total': 0, 'load_seconds': None, 'started_at': None, 'finished_at': None,
               'notes': None, 'error': None, 'cancelled': False}
        self.folder(job_id).mkdir(parents=True)
        with self.lock:
            self.jobs[job_id] = job
            self.save(job)
        return job_id

    def submit(self, job_id):
        self.update(job_id, state='queued')
        self.queue.put(job_id)

    def waiting(self):
        with self.lock:
            return sum(job['state'] == 'queued' for job in self.jobs.values())

    def cancel(self, job_id):
        job = self.update(job_id, cancelled=True)
        process = self.process
        if self.current == job_id and process and process.poll() is None:
            process.kill()
        if job['state'] in ('uploading', 'queued'):
            self.update(job_id, state='cancelled', finished_at=time.time())

    def work(self):
        while True:
            job_id = self.queue.get()
            try:
                if not self.get(job_id)['cancelled']:
                    self.run(job_id)
            except Exception as exc:  # The worker must survive any single job.
                self.update(job_id, state='failed', error=f'内部错误：{type(exc).__name__}: {exc}'[:300], finished_at=time.time())
            finally:
                self.current = None

    def run(self, job_id):
        folder = self.folder(job_id)
        self.current = job_id
        self.update(job_id, state='running', stage='loading', started_at=time.time())
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [str(ROOT), os.environ.get('PYTHONPATH')])))
        command = [*self.command, str(self.weights)]
        if self.get(job_id)['transcriber'] == 'dettato':
            command = [sys.executable, '-m', 'workbench.dettato_runner']
        with (folder/'log.txt').open('w', encoding='utf-8') as log:
            process = subprocess.Popen([*command, str(folder/'song.wav'), str(folder)], cwd=str(ROOT), env=env,
                                       stdout=subprocess.PIPE, stderr=log, text=True, bufsize=1)
            self.process = process
            for line in process.stdout:
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if message.get('stage') == 'loaded':
                    self.update(job_id, stage='transcribing', load_seconds=message.get('seconds'))
                elif 'completed' in message:
                    self.update(job_id, completed=message['completed'], total=message['total'])
            process.wait()
            self.process = None
        if self.get(job_id)['cancelled']:
            self.update(job_id, state='cancelled', finished_at=time.time())
        elif process.returncode or not (folder/'notes.json').exists():
            tail = (folder/'log.txt').read_text(encoding='utf-8', errors='replace').strip().splitlines()[-3:]
            self.update(job_id, state='failed', finished_at=time.time(), error=(' / '.join(tail)[-300:] or f'退出码 {process.returncode}'))
        else:
            notes = len(json.loads((folder/'notes.json').read_text(encoding='utf-8'))['notes'])
            self.update(job_id, state='done', stage='done', notes=notes, finished_at=time.time())


def create_app(worker, secret, device):
    app = FastAPI(title='谱芽岛 GPU 转录服务')
    transcribers = ['muscriptor-large']
    if importlib.util.find_spec('dettato'):
        transcribers.append('dettato')

    def authorised(authorization: str = Header(default='')):
        scheme, _, value = authorization.partition(' ')
        if scheme.lower() != 'bearer' or not secrets.compare_digest(value.encode(), secret.encode()):
            raise HTTPException(401, '令牌不正确。')

    def job_or_404(job_id):
        try:
            return worker.get(job_id)
        except KeyError:
            raise HTTPException(404, '任务不存在。') from None

    @app.get('/health', dependencies=[Depends(authorised)])
    def health():
        return {'ok': True, 'version': VERSION, 'device': device, 'host': platform.node(), 'weights': worker.weights.exists(),
                'busy': worker.current is not None, 'waiting': worker.waiting(), 'model': 'muscriptor-large',
                'transcribers': transcribers}

    @app.post('/jobs', status_code=201, dependencies=[Depends(authorised)])
    async def create(request: Request, x_job_label: str = Header(default=''), x_transcriber: str = Header(default='muscriptor-large')):
        if x_transcriber not in transcribers:
            raise HTTPException(422, '这台设备未安装所选转录模型。')
        job_id = worker.create(x_job_label, x_transcriber)
        path = worker.folder(job_id)/'song.wav'
        size = 0
        try:
            with path.open('wb') as handle:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_UPLOAD:
                        raise HTTPException(413, '音频太大。')
                    handle.write(chunk)
        except BaseException:
            worker.update(job_id, state='failed', error='音频上传中断。', finished_at=time.time())
            raise
        if size < 44:
            worker.update(job_id, state='failed', error='音频是空的。', finished_at=time.time())
            raise HTTPException(400, '音频是空的。')
        worker.update(job_id, size=size)
        worker.submit(job_id)
        return worker.get(job_id)

    @app.get('/jobs/{job_id}', dependencies=[Depends(authorised)])
    def read(job_id: str):
        job = job_or_404(job_id)
        return dict(job, position=worker.waiting() if job['state'] == 'queued' else 0)

    @app.post('/jobs/{job_id}/cancel', dependencies=[Depends(authorised)])
    def cancel(job_id: str):
        job_or_404(job_id)
        worker.cancel(job_id)
        return {'cancelling': True}

    @app.get('/jobs/{job_id}/files/{name}', dependencies=[Depends(authorised)])
    def file(job_id: str, name: str):
        job_or_404(job_id)
        path = worker.folder(job_id)/name
        if name not in FILES or not path.exists():
            raise HTTPException(404, '文件不存在。')
        return FileResponse(path)

    return app


def main():
    import uvicorn

    print('谱芽岛 GPU 转录服务', flush=True)
    device = device_info()
    if device['kind'] == 'cpu' and not os.environ.get('GPU_WORKER_ALLOW_CPU'):
        raise SystemExit('torch 找不到可用的 NVIDIA 显卡。请先把显卡驱动更新到支持 CUDA 13.2 的版本（nvidia-smi 能看到显卡），再重新运行。')
    print(f"显卡：{device['name']}" + (f"（{device['memory_gb']} GB，CUDA {device['cuda']}，torch {device['torch']}）" if device['memory_gb'] else ''), flush=True)
    copy_weights()
    secret = token()
    found = addresses()
    urls = [f'http://{address}:{PORT}' for address in found]
    announce = {'urls': urls, 'token': secret, 'device': device, 'host': platform.node(), 'started_at': time.time(), 'version': VERSION}
    try:
        write_json(ANNOUNCE, announce)
        where = f'已写入 {ANNOUNCE}，Mac 工作台会自动找到这台电脑。'
    except OSError as exc:
        where = f'无法写入 {ANNOUNCE}（{exc}）。'
    print(where, flush=True)
    print('如果 Mac 读不到这个文件，在 Mac 项目的 .env 里加上：', flush=True)
    print(f'  WORKBENCH_GPU_URL={urls[0] if urls else f"http://<这台电脑的局域网 IP>:{PORT}"}', flush=True)
    print(f'  WORKBENCH_GPU_TOKEN={secret}', flush=True)
    if os.name == 'nt':
        print('Windows 防火墙第一次询问时，请允许 Python 在“专用网络”上通信。', flush=True)
    print('按 Ctrl+C 停止服务。', flush=True)
    worker = Worker()
    uvicorn.run(create_app(worker, secret, device), host=os.environ.get('GPU_WORKER_BIND', '0.0.0.0'), port=PORT, log_level='warning')


if __name__ == '__main__':
    main()
