"""Workbench jobs: one pipeline per transcription model, every intermediate file kept in the job folder.

Folder layout (.runtime/workbench/<job id>/):
  job.json                      state, steps, options, errors (never the relay key)
  source/info.json              YouTube metadata; original.* audio; song.wav; thumbnail.jpg
  transcription/notes.json      MuScriptor notes (all instruments); muscriptor.mid; log.txt
  transcription/remote.json     when the RTX 4060 Ti computer transcribed: its device and worker job id
  analysis.json                 tempo, downbeat, key, diatonic chords
  arrangement/rules/            rule draft with every technique: tab.json, txt, gp5, mid, check.json
  arrangement/plain/            the same fingering without any embellishment
  arrangement/final/            the version shown for review; embellish.json holds the model's choice
"""
import collections
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import traceback
import uuid
import weakref
from pathlib import Path

from . import arrange, embellish, lyrics, media, remote, seam_review, singalong, timing, vocal_alignment
from . import voice_evidence as mix_pitch
from .note_cleanup import cleanup_piano
from .analysis import analyse
from .audio_grid import calibrate_grid

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = Path(os.environ.get('WORKBENCH_RUNTIME', ROOT/'.runtime'/'workbench'))
WEIGHTS = Path(os.environ.get('MUSCRIPTOR_WEIGHTS', ROOT/'models'/'muscriptor-large'/'model.safetensors'))
LOCAL_CACHE = Path(os.environ.get('WORKBENCH_MODEL_CACHE', Path.home()/'Library'/'Caches'/'puyadao-workbench'/'models'))
STEPS = [('download', '获取视频音频'), ('model', '准备 MuScriptor 模型'), ('transcribe', 'MuScriptor 转录'),
         ('analyse', '估计节拍与调性'), ('arrange', '规则编配指弹'), ('embellish', '加花模型挑选'), ('check', '可弹性检查与导出')]
ARRANGERS = {**{key: value['label']+'（中转站）' for key, value in embellish.MODELS.items()}, 'rules': '仅规则加花（不调用模型）'}
INSTRUMENTS = {'guitar': '吉他 · 指弹六线谱'}
DEVICES = {'mac': '本机 Mac（Apple 芯片）', 'gpu': remote.LABEL+'（局域网另一台电脑）', 'cloud': '云 GPU 服务器（SSH 隧道）',
           'gcp': 'Google Cloud RTX PRO 6000（按需启动，转完自动关机）'}
FILES = {
    'audio': 'source/song.wav', 'thumbnail': 'source/thumbnail.jpg', 'notes': 'transcription/notes.json',
    'muscriptor-midi': 'transcription/muscriptor.mid', 'gp5': 'arrangement/final/fingerstyle.gp5',
    'timing-midi': 'transcription/timing.mid', 'timing-report': 'transcription/timing.json',
    'model-midi': 'transcription/model.mid',
    'midi': 'arrangement/final/fingerstyle.mid', 'melody-midi': 'arrangement/final/melody.mid',
    'accompaniment-midi': 'arrangement/final/accompaniment.mid', 'text': 'arrangement/final/fingerstyle_tab.txt',
    'tab': 'arrangement/final/tab.json', 'rules-gp5': 'arrangement/rules/fingerstyle.gp5',
    'rules-midi': 'arrangement/rules/fingerstyle.mid', 'rules-text': 'arrangement/rules/fingerstyle_tab.txt',
}


class Cancelled(Exception):
    pass


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name+'.part')
    partial.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(partial, path)


def copy_artifact(source, dest):
    partial = dest.with_name(dest.name+'.part')
    try:
        shutil.copy2(source, partial)
        partial.replace(dest)
    finally:
        partial.unlink(missing_ok=True)


def read_json(path, default=None):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


class Store:
    def __init__(self, root=RUNTIME):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.video_locks = weakref.WeakValueDictionary()

    def video_lock(self, video_id):
        """Jobs for one video share its source audio and comparison grid."""
        with self.lock:
            return self.video_locks.setdefault(video_id, threading.Lock())

    def folder(self, job_id):
        if not job_id.isalnum() or len(job_id) > 40:
            raise KeyError(job_id)
        return self.root/job_id

    def get(self, job_id):
        job = read_json(self.folder(job_id)/'job.json')
        if job is None:
            raise KeyError(job_id)
        return job

    def save(self, job):
        with self.lock:
            job['updated_at'] = time.time()
            write_json(self.folder(job['id'])/'job.json', job)

    def update(self, job_id, fn):
        with self.lock:
            job = self.get(job_id)
            fn(job)
            self.save(job)
            return job

    def list(self, limit=20):
        jobs = [read_json(p/'job.json') for p in self.root.iterdir() if (p/'job.json').exists()]
        jobs = [j for j in jobs if j]
        jobs.sort(key=lambda j: -j['created_at'])
        return jobs[:limit]


def new_job(store, video, options):
    job_id = uuid.uuid4().hex[:12]
    job = {'id': job_id, 'state': 'queued', 'created_at': time.time(), 'video': {k: v for k, v in video.items() if k != 'description'},
           'options': options, 'steps': [{'id': key, 'label': label, 'state': 'pending', 'progress': 0., 'detail': ''} for key, label in STEPS],
           'error': None, 'published': None}
    store.folder(job_id).mkdir(parents=True)
    write_json(store.folder(job_id)/'source'/'info.json', video)
    store.save(job)
    return job


def with_vocal_pass(folder):
    """Transcriptions from before the vocal pass (workbench/vocals.py) lack its sung notes: make them again."""
    return 'sung_notes' in read_json(folder/'transcription'/'notes.json', {}).get('vocal_pass', {})


class Runner:
    """Dispatch jobs to independent FIFO workers for MuScriptor and Dettato."""

    def __init__(self, store, relay_keys=None):
        self.store = store
        self.relay_keys = relay_keys or dict
        self.cancelled = set()
        self.workers = {}

    def worker_for(self, job_id):
        model = self.store.get(job_id)['options'].get('transcriber', 'muscriptor-large')
        with self.store.lock:
            if model not in self.workers:
                self.workers[model] = ModelWorker(self.store, self.relay_keys, self.cancelled)
            return self.workers[model]

    def submit(self, job_id, key=None):
        self.worker_for(job_id).queue.put((job_id, key))

    def cancel(self, job_id):
        self.worker_for(job_id).cancel(job_id)

    def recover(self):
        """After a restart, a job whose audio is on another computer's worker carries on from there;
        anything else that was interrupted is marked failed."""
        for job in self.store.list(200):
            if job['state'] not in ('queued', 'running'):
                continue
            sent = read_json(self.store.folder(job['id'])/'transcription'/'remote.json', {})
            if sent.get('state') == 'running' and sent.get('worker_job') and job['options'].get('device') in remote.TARGETS:
                self.store.update(job['id'], lambda j: j.update(state='queued', error=None))
                self.submit(job['id'])
            else:
                self.store.update(job['id'], lambda j: j.update(state='failed', error='本机服务重启，任务已中断，可重新开始。'))


class ModelWorker:
    def __init__(self, store, relay_keys, cancelled):
        self.store, self.relay_keys, self.cancelled = store, relay_keys, cancelled
        self.queue = queue.Queue()
        self.keys = {}  # Page-supplied relay keys live only in memory.
        self.process = None
        threading.Thread(target=self.work, daemon=True).start()

    def cancel(self, job_id):
        self.cancelled.add(job_id)
        process = self.process
        if process and process.poll() is None and getattr(process, 'job_id', None) == job_id:
            process.kill()

    def work(self):
        while True:
            job_id, key = self.queue.get()
            try:
                if job_id in self.cancelled:
                    self.store.update(job_id, lambda j: j.update(state='cancelled'))
                    continue
                if key:
                    self.keys[job_id] = key
                Pipeline(self, job_id).run()
            except Exception:  # The worker must survive any single job.
                traceback.print_exc()
            finally:
                self.keys.pop(job_id, None)
                del key


class Pipeline:
    def __init__(self, runner, job_id):
        self.runner, self.store, self.id = runner, runner.store, job_id
        self.folder = self.store.folder(job_id)
        self.log_lines = []

    def log(self, text):
        line = f'{time.strftime("%H:%M:%S")} {text}'
        self.log_lines.append(line)
        with (self.folder/'log.txt').open('a', encoding='utf-8') as handle:
            handle.write(line+'\n')

    def step(self, key, state=None, progress=None, detail=None):
        def change(job):
            for item in job['steps']:
                if item['id'] == key:
                    if state: item['state'] = state
                    if progress is not None: item['progress'] = round(min(1., max(0., progress)), 3)
                    if detail is not None: item['detail'] = detail
                    if state == 'running': item['started_at'] = time.time()
                    if state in ('done', 'skipped', 'failed', 'warning'): item['finished_at'] = time.time()
        self.store.update(self.id, change)
        if self.id in self.runner.cancelled:
            raise Cancelled()

    def run(self):
        job = self.store.update(self.id, lambda j: j.update(state='running', started_at=time.time()))
        current = None
        try:
            for key, _ in STEPS:
                current = key
                getattr(self, 'do_'+key)(job)
            self.store.update(self.id, lambda j: j.update(state='done', finished_at=time.time()))
        except Cancelled:
            self.store.update(self.id, lambda j: j.update(state='cancelled', error='已取消。'))
        except Exception as exc:
            traceback.print_exc()
            message = str(exc) if isinstance(exc, (media.MediaError, arrange.ArrangeError, RuntimeError, ValueError)) else f'内部错误：{type(exc).__name__}'
            self.log('失败：'+message)
            try:
                self.step(current, 'failed', detail=message)
            except Cancelled:
                pass
            self.store.update(self.id, lambda j: j.update(state='failed', error=message))

    # 1. Audio and cover.
    def do_download(self, job):
        vid = job['video']['video_id']
        self.step('download', 'running', 0, '准备音频')
        with self.store.video_lock(vid):
            self.prepare_source(job, vid)

    def prepare_source(self, job, vid):
        self.step('download', detail='正在获取音频')
        source = self.folder/'source'
        if (source/'song.wav').exists():  # A job resumed after a restart.
            self.step('download', 'done', 1, '音频已在任务文件夹里')
        elif self.reuse(vid, ['source/song.wav']):
            self.step('download', 'done', 1, '沿用之前下载的音频')
        else:
            media.download_audio(vid, source, lambda f: self.step('download', progress=f*.9))
            self.step('download', 'done', 1, '音频已下载并转换为 WAV')
        media.save_thumbnail(job['video']['thumbnail'], source/'thumbnail.jpg')

    def reuse(self, vid, paths, accept=None):
        """Copy files from the newest earlier job of the same video, so a rerun skips slow steps.
        accept(folder) can turn down an earlier job's files (e.g. a transcription made before the vocal pass)."""
        for other in self.store.list(200):
            if other['id'] == self.id or other['video'].get('video_id') != vid:
                continue
            folder = self.store.folder(other['id'])
            if all((folder/p).exists() for p in paths) and (accept is None or accept(folder)):
                for p in paths:
                    (self.folder/p).parent.mkdir(parents=True, exist_ok=True)
                    copy_artifact(folder/p, self.folder/p)
                self.log(f'沿用任务 {other["id"]} 的 {", ".join(paths)}')
                return other['id']
        return None

    # 2. Model weights: a local-disk copy loads far faster than the network share.
    def do_model(self, job):
        target = job['options'].get('device', 'mac')
        if target in remote.TARGETS:
            self.step('model', 'running', .3, f'连接{remote.LABELS[target]}')
            found = remote.find(target, max_age=0)
            if not found['available']:
                raise RuntimeError(f"{remote.LABELS[target]}不可用：{found['detail']}")
            self.remote = found
            self.step('model', 'done', 1, f"{found['detail']}；权重在那台机器的硬盘上")
            return
        self.remote = None
        self.step('model', 'running', 0, '检查权重文件')
        if not WEIGHTS.exists():
            raise RuntimeError(f'找不到 MuScriptor 权重：{WEIGHTS}')
        LOCAL_CACHE.mkdir(parents=True, exist_ok=True)
        local = LOCAL_CACHE/'muscriptor-large.safetensors'
        size = WEIGHTS.stat().st_size
        if not local.exists() or local.stat().st_size != size:
            partial = local.with_suffix('.part')
            with WEIGHTS.open('rb') as src, partial.open('wb') as dst:
                copied = 0
                while chunk := src.read(64 << 20):
                    dst.write(chunk)
                    copied += len(chunk)
                    self.step('model', progress=copied/size, detail=f'首次使用，复制权重到本机硬盘 {copied >> 20}/{size >> 20} MB')
            os.replace(partial, local)
        self.weights = local
        self.step('model', 'done', 1, 'muscriptor-large（1.37B 参数，CC BY-NC 4.0）')

    # 3. Transcription in a separate process.
    def do_transcribe(self, job):
        out = self.folder/'transcription'
        out.mkdir(exist_ok=True)
        if self.reuse(job['video']['video_id'], ['transcription/notes.json', 'transcription/muscriptor.mid'], with_vocal_pass):
            notes = read_json(out/'notes.json')['notes']
            self.step('transcribe', 'done', 1, f'沿用之前的转录结果：{len(notes)} 个音')
            return
        if self.remote:
            return self.transcribe_remote(job, out)
        self.step('transcribe', 'running', 0, '载入模型')
        command = [sys.executable, '-m', 'workbench.transcribe_runner', str(self.weights), str(self.folder/'source'/'song.wav'), str(out)]
        started = time.time()
        with (out/'log.txt').open('w', encoding='utf-8') as log:
            process = subprocess.Popen(command, cwd=str(Path(__file__).resolve().parents[1]), stdout=subprocess.PIPE,
                                       stderr=log, text=True, bufsize=1)
            process.job_id = self.id
            self.runner.process = process
            try:
                if self.id in self.runner.cancelled:
                    raise Cancelled()
                for line in process.stdout:
                    try:
                        message = json.loads(line)
                    except ValueError:
                        continue
                    if message.get('stage') == 'loaded':
                        self.step('transcribe', detail=f'模型已载入（{message["seconds"]} 秒），开始逐段转录')
                    elif 'completed' in message:
                        done, total = message['completed'], message['total']
                        elapsed = time.time()-started
                        remaining = elapsed/done*(total-done) if done else 0
                        self.step('transcribe', progress=done/total, detail=f'第 {done}/{total} 段（每段 5 秒），约剩 {remaining/60:.1f} 分钟')
            except BaseException:
                process.kill()
                raise
            finally:
                process.stdout.close()
                process.wait()
                self.runner.process = None
        if self.id in self.runner.cancelled:
            raise Cancelled()
        if process.returncode or not (out/'notes.json').exists():
            tail = (out/'log.txt').read_text(encoding='utf-8', errors='replace').strip().splitlines()[-3:]
            raise RuntimeError('MuScriptor 转录失败：'+(' / '.join(tail)[-300:] or f'退出码 {process.returncode}'))
        notes = read_json(out/'notes.json')['notes']
        counts = collections.Counter(n['instrument'] for n in notes)
        self.step('transcribe', 'done', 1, f'{len(notes)} 个音，用时 {(time.time()-started)/60:.1f} 分钟；'+'、'.join(f'{k} {v}' for k, v in counts.most_common(5)))

    def transcribe_remote(self, job, out):
        """Upload song.wav to the GPU computer, mirror its progress, then copy its files back here."""
        client, name = self.remote['client'], self.remote['device'].get('name', remote.LABEL)
        wav = self.folder/'source'/'song.wav'
        size = wav.stat().st_size >> 20
        self.step('transcribe', 'running', 0, f'上传音频到 {name}（{size} MB）')
        started = time.time()
        shown = [0.]

        def uploaded(fraction):
            if fraction-shown[0] >= .1 or fraction >= 1:
                shown[0] = fraction
                self.step('transcribe', detail=f'上传音频到 {name}：{fraction*100:.0f}%')
        worker_id = self.resumable(client, out)
        if worker_id:
            self.log(f'本机服务重启后，继续等待 {name} 任务 {worker_id}')
            self.step('transcribe', detail=f'继续等待 {name} 上的转录')
        else:
            try:
                worker_id = client.upload(wav, job['video'].get('video_id', ''), uploaded)['id']
            except remote.RemoteError as exc:
                raise RuntimeError(f'上传失败：{exc}') from None
            self.log(f'{name} 任务 {worker_id}：已上传 {size} MB，用时 {time.time()-started:.1f} 秒')
        write_json(out/'remote.json', {'device': self.remote['device'], 'host': self.remote.get('host'), 'url': self.remote.get('url'),
                                       'worker_job': worker_id, 'state': 'running'})
        failures, began = 0, None
        try:
            while True:
                time.sleep(1)
                try:
                    status = client.status(worker_id)
                    failures = 0
                except remote.RemoteError as exc:
                    failures += 1
                    if failures >= 30:
                        raise RuntimeError(f'与 {name} 的连接中断：{exc}') from None
                    self.step('transcribe', detail=f'暂时连接不到 {name}，重试中（{failures}/30）')
                    continue
                state = status['state']
                if state == 'queued':
                    self.step('transcribe', detail=f'{name} 正在转录别的歌，排在第 {max(1, status.get("position", 1))} 位')
                elif state == 'running' and not status['total']:
                    self.step('transcribe', detail=f"{name}：{status['detail']}" if status.get('detail') else f'{name} 载入模型' if status['stage'] == 'loading'
                              else f'{name}：模型已载入（{status["load_seconds"]} 秒），开始逐段转录')
                elif state == 'running':
                    done, total = status['completed'], status['total']
                    began = began or time.time()-.001
                    remaining = (time.time()-began)/done*(total-done) if done else 0
                    self.step('transcribe', progress=done/total, detail=f'{name}：第 {done}/{total} 段（每段 5 秒），约剩 {remaining/60:.1f} 分钟')
                elif state == 'done':
                    break
                elif state in ('failed', 'cancelled'):
                    raise RuntimeError(f"{name} 转录失败：{status.get('error') or state}")
        except Cancelled:
            try:
                client.cancel(worker_id)
            except remote.RemoteError:
                pass
            raise
        self.step('transcribe', detail=f'从 {name} 取回转录结果')
        for file_name in ('log.txt', 'muscriptor.mid', 'notes.json'):  # notes.json last: its presence means complete.
            try:
                client.download(worker_id, file_name, out/file_name)
            except remote.RemoteError as exc:
                raise RuntimeError(f'取回 {file_name} 失败：{exc}') from None
        body = read_json(out/'notes.json')
        write_json(out/'remote.json', {'device': self.remote['device'], 'host': self.remote.get('host'), 'url': self.remote.get('url'),
                                       'worker_job': worker_id, 'state': 'done', 'gpu_seconds': body.get('elapsed_seconds'),
                                       'load_seconds': status.get('load_seconds'), 'total_seconds': round(time.time()-started, 1)})
        notes = body['notes']
        counts = collections.Counter(n['instrument'] for n in notes)
        self.step('transcribe', 'done', 1, f'{name} 转录 {len(notes)} 个音，用时 {(time.time()-started)/60:.1f} 分钟（含传输）；'
                  + '、'.join(f'{k} {v}' for k, v in counts.most_common(5)))

    def resumable(self, client, out):
        """The worker job this Mac job already sent, when the same worker still has it."""
        sent = read_json(out/'remote.json', {})
        if sent.get('state') != 'running' or sent.get('url') != self.remote.get('url'):
            return None
        try:
            status = client.status(sent['worker_job'])
        except remote.RemoteError:
            return None
        return sent['worker_job'] if status['state'] in ('queued', 'running', 'done') else None

    def prepare_model_review(self, job):
        """Explicit quality mode: re-infer only suspicious seams in a cancellable child.

        The usual analysis path can consume a prepared review without loading a model.
        This method is enabled only by the explicit job option, including future UI jobs.
        """
        if job['options'].get('model_review') is not True:
            return
        transcription = self.folder/'transcription'
        old_report = read_json(transcription/'model_review.json', {})
        old_notes = read_json(transcription/'reviewed_notes.json', {})
        if (isinstance(old_report, dict) and old_report.get('status') == 'applied'
                and isinstance(old_notes, dict) and isinstance(old_notes.get('notes'), list)):
            return
        raw = read_json(transcription/'notes.json')['notes']
        candidates = seam_review.boundary_candidates(raw)
        if not candidates:
            write_json(transcription/'model_review.json',
                       {'status': 'not_needed', 'version': seam_review.VERSION,
                        'candidate_notes': 0, 'changed_notes': 0, 'removed_notes': 0})
            return
        process = None
        try:
            weights = LOCAL_CACHE/'muscriptor-large.safetensors'
            if not weights.exists():
                weights = WEIGHTS
            if not weights.exists():
                raise RuntimeError('找不到本机 MuScriptor 权重，模型复核未执行')
            self.step('analyse', progress=.08, detail=f'准备复核 {len(candidates)} 个分段边界短音')
            audio = self.folder/'source'/'song.wav'
            try:
                self._prepared_timing_features = timing.prepare_features(audio, LOCAL_CACHE.parent/'timing')
            except Exception as exc:
                self._prepared_timing_error = exc
                raise
            vocal_audio = timing.feature_folder(audio, LOCAL_CACHE.parent/'timing')/'vocals.wav'
            if not vocal_audio.exists():
                raise RuntimeError('缺少复核所需的人声音频缓存')
            output = transcription/'model-reviews'/uuid.uuid4().hex[:12]
            output.mkdir(parents=True)
            command = [sys.executable, '-m', 'workbench.review_runner', str(weights), str(audio),
                       str(transcription/'notes.json'), str(output), '--vocal-audio', str(vocal_audio)]
            self.step('analyse', progress=.12, detail='模型正在用两个错位窗口复核分段边界')
            with (transcription/'model_review.log').open('w', encoding='utf-8') as log:
                process = subprocess.Popen(command, cwd=str(ROOT), stdout=log,
                                           stderr=subprocess.STDOUT, text=True)
                process.job_id = self.id
                self.runner.process = process
                # Cancellation may have arrived while Popen was starting, before the
                # worker could see this process handle and terminate it itself.
                if self.id in self.runner.cancelled:
                    process.kill()
                    process.wait()
                    raise Cancelled()
                code = process.wait()
            if self.id in self.runner.cancelled:
                raise Cancelled()
            if code:
                raise RuntimeError(f'模型复核进程退出（{code}），已保留原始转录')
            if not all((output/name).exists() for name in ('reviewed_notes.json', 'model_review.json')):
                raise RuntimeError('模型复核没有生成完整结果，已保留原始转录')
            for name in ('reviewed_notes.json', 'model_review.json'):
                shutil.copy2(output/name, transcription/name)
        except Cancelled:
            raise
        except Exception as exc:
            write_json(transcription/'model_review.json',
                       {'status': 'unavailable', 'version': seam_review.VERSION,
                        'candidate_notes': len(candidates), 'changed_notes': 0,
                        'removed_notes': 0, 'error': str(exc)})
            self.log('模型复核未执行，保留原转录：'+str(exc))
        finally:
            if process is not None and getattr(self.runner, 'process', None) is process:
                self.runner.process = None

    # 4. Tempo, downbeat and key.
    def do_analyse(self, job):
        self.step('analyse', 'running', .05, '对照人声与伴奏，核对转录起音')
        self.prepare_model_review(job)
        transcription = self.folder/'transcription'
        original = read_json(transcription/'notes.json')
        self.notes = original['notes']
        model_report = read_json(transcription/'model_review.json', {})
        reviewed = read_json(transcription/'reviewed_notes.json', {})
        model_summary = {'status': 'not_run', 'changed_notes': 0}
        (transcription/'model.mid').unlink(missing_ok=True)
        # A completed review is an input, never a reason to rerun the model here. A stale
        # report or one missing its derived notes must not be advertised as a new MIDI.
        if job['options'].get('model_review', True) and isinstance(model_report, dict):
            if model_report.get('status') == 'applied' and isinstance(reviewed, dict) and isinstance(reviewed.get('notes'), list):
                self.notes = reviewed['notes']
                model_summary = {k: v for k, v in model_report.items()
                                 if k not in ('notes', 'changes', 'uncertain', 'windows', 'probes', 'reference_edits')}
            elif model_report:
                model_summary = {k: v for k, v in model_report.items()
                                 if k not in ('notes', 'changes', 'uncertain', 'windows', 'probes', 'reference_edits')}
                if model_report.get('status') == 'applied' or not model_report.get('status'):
                    model_summary.update(status='unavailable', error='模型复核未完成或缺少复核音符文件')
                model_summary['changed_notes'] = 0
        elif not job['options'].get('model_review', True):
            model_summary['status'] = 'disabled'
        report = {'timing': {'status': 'disabled', 'changed_notes': 0}, 'piano_cleanup': None,
                  'vocal_alignment': {'status': 'disabled', 'changed_notes': 0, 'changed_boundaries': 0}}
        # Raw model artifacts stay immutable. Derived notes feed both analysis and the arranger.
        for name in ('timed_notes.json', 'timing.mid', 'timing.json'):
            (transcription/name).unlink(missing_ok=True)
        if job['options'].get('timing', 'audio') != 'off':
            try:
                if hasattr(self, '_prepared_timing_error'):
                    raise self._prepared_timing_error
                features = getattr(self, '_prepared_timing_features', None)
                if features is None:
                    features = timing.prepare_features(self.folder/'source'/'song.wav', LOCAL_CACHE.parent/'timing')
            except Exception as exc:
                # A missing separator/model must not discard an otherwise usable transcription.
                report['timing'] = {'status': 'unavailable', 'changed_notes': 0, 'error': str(exc)}
                report['vocal_alignment'].update(status='unavailable', error=str(exc))
                self.log('音频校正未执行，保留校时前音符：'+str(exc))
            else:
                self.step('analyse', progress=.35, detail='根据同音高起音证据校正时间，保留不确定音符')
                # Long-window spectral rises are suitable for accompaniment attacks but
                # can move vocals to the later vowel swell. Use independent F0 transitions.
                accompaniment = {'accompaniment': features['accompaniment']} if 'accompaniment' in features else {}
                self.notes, report['timing'] = timing.refine_onsets(self.notes, accompaniment)
                report['timing']['status'] = 'applied'
                if features.get('vocals_f0') is not None:
                    self.notes, report['vocal_alignment'] = vocal_alignment.align_vocals(self.notes, features['vocals_f0'])
                    report['vocal_alignment']['status'] = 'unavailable' if report['vocal_alignment'].get('skipped') else 'applied'
                else:
                    report['vocal_alignment'].update(status='unavailable', skipped='missing_f0_features')
                if job['options'].get('piano_cleanup', True) and 'accompaniment' in features:
                    self.notes, report['piano_cleanup'] = cleanup_piano(self.notes, features['accompaniment'])
                write_json(transcription/'timed_notes.json', dict(original, notes=self.notes, refinement='timing.json'))
                timing.write_transcription_midi(transcription/'timing.mid', self.notes, transcription/'muscriptor.mid')
        if model_summary['status'] == 'applied':
            # The model-review download is this version's final transcription, including
            # any following vocal/comping timing corrections. Raw MIDI remains available.
            timing.write_transcription_midi(transcription/'model.mid', self.notes, transcription/'muscriptor.mid')
        write_json(transcription/'timing.json', report)
        self.analysis = analyse(self.notes)
        # The first model to finish analysis publishes the grid before its peer chooses one.
        with self.store.video_lock(job['video']['video_id']):
            audio = self.folder/'source'/'song.wav'
            if job['options'].get('timing') != 'off' and audio.is_file() and 'audio_grid' not in self.analysis:
                try:
                    self.analysis.update(calibrate_grid(audio, self.analysis))
                except Exception as exc:
                    self.log('音频节拍核对未完成，沿用转录拍点：'+str(exc))
            self.analysis['model_review'] = model_summary
            self.analysis['timing'] = {k: v for k, v in report['timing'].items() if k not in ('changes', 'release_adjustments')}
            self.analysis['vocal_alignment'] = {k: v for k, v in report['vocal_alignment'].items() if k not in ('changes', 'uncertain')}
            if report['piano_cleanup'] is not None:
                self.analysis['piano_cleanup'] = {k: v for k, v in report['piano_cleanup'].items() if k not in ('changes', 'uncertain')}
            write_json(self.folder/'analysis.json', self.analysis)
        a = self.analysis
        detail = f"{a['bpm']:g} BPM，{a['key']['name']} 调（{'大调' if a['key']['mode'] == 'major' else '小调'}）"
        if report['timing']['status'] == 'unavailable':
            self.step('analyse', 'warning', 1, detail+'；音频校正未执行，已保留校时前音符')
        else:
            self.step('analyse', 'done', 1, detail+f"；校正起音 {report['timing'].get('changed_onsets', report['timing']['changed_notes'])} 个")

    # 5. Rule draft (and the plain fingering) for comparison and as the model's candidates.
    def do_arrange(self, job):
        self.step('arrange', 'running', .1, '搜索变调夹和指位')
        title = job['video']['suggestion']['title'] or job['video']['title']
        self.title = f'{title} - fingerstyle'
        state = arrange.arrange_rules(self.notes, self.analysis, self.title, log=self.log)
        state['candidates'] = arrange.embellishment_candidates(state['placed'], state['grid'])
        self.state = state
        save_arrangement_state(self.folder, state)
        g = state['grid']
        for name, placed in (('rules', state['placed']), ('plain', state['plain'])):
            data, text, problems, fingering = arrange.checked(placed, state['capo'], state['bars'], state['chords'], g, self.title)
            folder = self.folder/'arrangement'/name
            arrange.export(folder, placed, data, text, state['capo'], state['bars'], state['chords'], g, self.title)
            write_json(folder/'tab.json', data)
            write_json(folder/'check.json', arrange.report_for(data, problems, fingering))
        write_json(self.folder/'arrangement'/'candidates.json', state['candidates'])
        roles = collections.Counter(e['role'] for e in state['placed'])
        self.step('arrange', 'done', 1, f"变调夹 {state['capo']} 品，{state['bars']} 小节；旋律 {roles['melody']}、低音 {roles['bass']}、"
                  f"内声部 {roles['fill']}、装饰音 {roles['ornament']}；加花候选 {len(state['candidates'])} 个")

    # 6. The arranging model picks embellishments; without a key the rule draft is used as is.
    def do_embellish(self, job):
        arranger = job['options']['arranger']
        candidates = self.state['candidates']
        all_ids = [c['id'] for c in candidates]
        self.selection = {'model': arranger, 'status': 'rules', 'keep': all_ids, 'sections': [], 'summary': '', 'error': None}
        if arranger == 'rules':
            self.step('embellish', 'skipped', 1, '未调用模型：保留全部规则加花')
            return
        key = self.runner.keys.pop(self.id, None) or self.runner.relay_keys().get(arranger)
        if not key:
            self.selection.update(status='no_key', error='没有中转站密钥，已改用规则加花。')
            self.step('embellish', 'warning', 1, '没有中转站密钥：保留全部规则加花')
            return
        self.step('embellish', 'running', .3, f'把 {len(candidates)} 个候选发送给 {arranger}')
        try:
            result = embellish.request_selection(key, job['video']['suggestion']['title'] or job['video']['title'], self.analysis, self.state, arranger)
        except embellish.EmbellishError as exc:
            self.selection.update(status='failed', error=str(exc))
            self.step('embellish', 'warning', 1, str(exc))
            return
        finally:
            key = None
        write_json(self.folder/'arrangement'/'embellish_request.json', result.pop('request'))
        self.selection.update(status='model', keep=result['keep'], sections=result['sections'], summary=result['summary'],
                              usage=result.get('usage', {}))
        self.step('embellish', 'done', 1, f"模型保留 {len(result['keep'])}/{len(candidates)} 个加花")

    # 7. Apply, re-check, export and report.
    def do_check(self, job):
        self.step('check', 'running', .2, '应用加花并重新检查')
        folder = self.folder/'arrangement'/'final'
        data, report, chosen = apply_embellishment(folder, self.state, self.selection, self.title, self.analysis['key']['name'], log=self.log)
        _ensure_tab_lyrics(data, self.folder, job)
        write_json(folder/'tab.json', data)
        write_json(folder/'check.json', report)
        write_json(folder/'embellish.json', chosen)
        problems = report['problems']
        detail = '0 个问题，按规则判断可以弹奏' if not problems else f'{len(problems)} 个问题'
        self.step('check', 'done' if not problems else 'warning', 1, detail)


def apply_embellishment(folder, state, selection, title, key_name, log=print):
    """Apply an embellishment choice to the rule arrangement, re-check it and export it into `folder`."""
    chosen = arrange.apply_selection(state, selection['keep'], title, log=log)
    g = state['grid']
    problems = arrange.check(chosen['data'], chosen['text'])[0]
    report = arrange.report_for(chosen['data'], problems, chosen['fingering'])
    arrange.export(folder, chosen['placed'], chosen['data'], chosen['text'], state['capo'], state['bars'], state['chords'], g, title)
    kept, restored = set(chosen['kept']), set(chosen['restored'])
    candidates = [dict(c, kept=c['id'] in kept, restored=c['id'] in restored) for c in state['candidates']]
    level = arrange.difficulty_level(report, state['bars'], state['bars']*16*g.step)
    data = dict(chosen['data'], title=title, key=key_name, level=level, melody_info=state['melody_info'])
    return data, report, dict(selection, kept=chosen['kept'], restored=chosen['restored'], candidates=candidates)


def save_arrangement_state(folder, state):
    """Keep the full rule arrangement (with fields tab.json leaves out) so another model can embellish it later."""
    g = state['grid']
    write_json(folder/'arrangement'/'state.json', {
        'grid': {'bpm': g.bpm, 't0': g.t0, 'chords': g.chords, 'tonic': g.tonic, 'beats': list(g.beats)},
        **{k: state[k] for k in ('capo', 'bars', 'chords', 'placed', 'candidates', 'melody_info')}})


# Most refined first: the notes the arranger was given for each kind of job.
ARRANGED_NOTES = ('vocal_refined_notes.json', 'mix_refined_notes.json', 'timed_notes.json', 'reviewed_notes.json',
                  'vocal_guided_notes.json', 'notes.json')


def arrangement_state(folder, title):
    """The rule arrangement models choose embellishments from, or None when it cannot be restored exactly.

    New jobs keep it in arrangement/state.json. For older jobs the arranger is run again on the saved
    notes, and the result is used only if it reproduces the saved rule tab and candidates exactly.
    """
    arranged = folder/'arrangement'
    saved = read_json(arranged/'state.json')
    if saved:
        grid = saved['grid']
        g = arrange.Grid(grid['bpm'], grid['t0'], {k: tuple(v) for k, v in grid['chords'].items()}, grid['tonic'], tuple(grid['beats']))
        state = dict(saved, grid=g)
    else:
        analysis, rules = read_json(folder/'analysis.json'), read_json(arranged/'rules'/'tab.json')
        saved_candidates = read_json(arranged/'candidates.json')
        name = next((n for n in ARRANGED_NOTES if (folder/'transcription'/n).is_file()), None)
        if not (analysis and rules and saved_candidates is not None and name):
            return None
        try:
            state = arrange.arrange_rules(read_json(folder/'transcription'/name)['notes'], analysis, title, log=lambda *_: None)
        except (arrange.ArrangeError, KeyError, TypeError, ValueError):
            return None
        state['candidates'] = arrange.embellishment_candidates(state['placed'], state['grid'])
        rebuilt = arrange.checked(state['placed'], state['capo'], state['bars'], state['chords'], state['grid'], title)[0]
        if rebuilt['events'] != rules['events'] or [c['id'] for c in state['candidates']] != [c['id'] for c in saved_candidates]:
            return None
    state['data'], state['text'], _, state['fingering'] = arrange.checked(
        state['placed'], state['capo'], state['bars'], state['chords'], state['grid'], title)
    return state


EMBELLISHMENT_BASES = {'plain': '不加花', 'rules': '全部规则加花'}


class EmbellishmentUnavailable(Exception):
    pass


def embellishment_options(folder, keys):
    """The embellishment versions the tab can switch between; other models are generated on first use."""
    own = read_json(folder/'arrangement'/'final'/'embellish.json') or {}
    own_model = own.get('model') if own.get('status') == 'model' else None
    options = [{'id': 'final', 'label': f"{embellish.MODELS[own_model]['label']} 加花" if own_model in embellish.MODELS else '全部规则加花',
                'ready': True}]
    for model, info in embellish.MODELS.items():
        if model != own_model:
            options.append({'id': model, 'label': f"{info['label']} 加花", 'model': model,
                            'ready': (folder/'arrangement'/'models'/model/'tab.json').is_file(), 'key': bool(keys.get(model))})
    if own_model:
        options.append({'id': 'rules', 'label': EMBELLISHMENT_BASES['rules'], 'ready': True})
    options.append({'id': 'plain', 'label': EMBELLISHMENT_BASES['plain'], 'ready': True})
    return options


def embellishment_version(folder, variant):
    """{tab, check, embellish} of one embellishment version, or None if it has not been made yet."""
    arranged = folder/'arrangement'
    final, own = read_json(arranged/'final'/'tab.json'), read_json(arranged/'final'/'embellish.json') or {}
    if not final:
        return None
    if variant == 'final':
        return {'variant': variant, 'tab': final, 'check': read_json(arranged/'final'/'check.json'), 'embellish': own}
    if variant in EMBELLISHMENT_BASES:
        source = arranged/variant
        candidates = own.get('candidates') or read_json(arranged/'candidates.json') or []
        keep = [c['id'] for c in candidates] if variant == 'rules' else []
        chosen = {'model': None, 'status': 'rules' if variant == 'rules' else 'none', 'keep': keep, 'kept': keep, 'restored': [],
                  'sections': [], 'summary': '', 'error': None,
                  'candidates': [dict(c, kept=variant == 'rules', restored=False) for c in candidates]}
    elif variant in embellish.MODELS:
        source = arranged/'models'/variant
        chosen = read_json(source/'embellish.json')
    else:
        return None
    tab, check = read_json(source/'tab.json'), read_json(source/'check.json')
    if not (tab and check and chosen):
        return None
    seconds = tab['bars']*16*tab['step_seconds']
    # The sung melody is the same in every version, so the lyrics and song facts carry over.
    extra = {k: final[k] for k in ('title', 'key', 'melody_info', 'lyrics', 'lyrics_version') if k in final}
    tab = dict(tab, **extra, level=tab.get('level') or arrange.difficulty_level(check, tab['bars'], seconds))
    return {'variant': variant, 'tab': tab, 'check': check, 'embellish': chosen}


_embellishing = collections.defaultdict(threading.Lock)


def embellish_with_model(store, job, model, keys):
    """Have another model choose embellishments for a finished job, once; later calls read the saved result."""
    folder = store.folder(job['id'])
    with _embellishing[(job['id'], model)]:
        ready = embellishment_version(folder, model)
        if ready:
            return ready
        final = read_json(folder/'arrangement'/'final'/'tab.json') or {}
        title = final.get('title') or 'fingerstyle'
        state = arrangement_state(folder, title)
        if state is None:
            raise EmbellishmentUnavailable('这份谱由旧版编配生成，无法在原谱上换模型加花；重新转换这首歌后就可以切换。')
        key = keys.get(model)
        if not key:
            raise EmbellishmentUnavailable(f"没有 {embellish.MODELS[model]['label']} 的中转站密钥，请先在 .env 里配置。")
        analysis = read_json(folder/'analysis.json')
        song = job['video']['suggestion']['title'] or job['video']['title']
        result = embellish.request_selection(key, song, analysis, state, model)
        out = folder/'arrangement'/'models'/model
        write_json(out/'embellish_request.json', result.pop('request'))
        selection = {'model': model, 'status': 'model', 'keep': result['keep'], 'sections': result['sections'],
                     'summary': result['summary'], 'usage': result.get('usage', {}), 'error': None}
        data, report, chosen = apply_embellishment(out, state, selection, title, analysis['key']['name'], log=lambda *_: None)
        write_json(out/'check.json', report)
        write_json(out/'embellish.json', chosen)
        write_json(out/'tab.json', data)
    return embellishment_version(folder, model)


def _ensure_tab_lyrics(tab, folder, job=None, *, persist=False, allow_network=True):
    """Attach syllable-aligned `lyrics` to `tab` if not already present."""
    if not isinstance(tab, dict) or not tab.get('events'):
        return tab
    if isinstance(tab.get('lyrics'), list) and tab['lyrics'] and tab.get('lyrics_version') == lyrics.ALIGN_VERSION:
        return tab
    try:
        src_info = read_json(folder/'source'/'info.json') or {}
        job_data = job or read_json(folder/'job.json') or {}
        job_video = job_data.get('video') or {}
        video_info = {**src_info, **job_video}
        if not video_info.get('description') and src_info.get('description'):
            video_info['description'] = src_info['description']
        if not video_info.get('suggestion') and src_info.get('suggestion'):
            video_info['suggestion'] = src_info['suggestion']
        vid = str(video_info.get('video_id') or '')
        can_net = bool(allow_network and media.VIDEO_ID.match(vid))
        aligned = lyrics.lyrics_for_tab(
            tab, video_info, cache_dir=LOCAL_CACHE.parent/'lyrics', allow_network=can_net,
        )
        if aligned:
            tab['lyrics'] = aligned
            tab['lyrics_version'] = lyrics.ALIGN_VERSION
            if persist:
                tab_path = folder/'arrangement'/'final'/'tab.json'
                if tab_path.is_file():
                    write_json(tab_path, tab)
    except Exception:
        pass
    return tab


def accompaniment_tab(folder, style):
    """Prepare a listening edition on demand, including for jobs finished before this mode existed."""
    tab = read_json(folder/'arrangement'/'final'/'tab.json')
    if not tab:
        return None
    _ensure_tab_lyrics(tab, folder, persist=True)
    transcription = folder/'transcription'
    form = (read_json(folder/'arrangement'/'final'/'embellish.json') or {}).get('sections') or []
    files = ['timed_notes.json']
    review = (read_json(folder/'analysis.json') or {}).get('model_review') or {}
    if review.get('status') == 'applied':
        files.append('reviewed_notes.json')
    files.append('notes.json')
    out = None
    for name in files:
        data = read_json(transcription/name)
        if isinstance(data, dict) and isinstance(data.get('notes'), list):
            out = singalong.make_tab(tab, data['notes'], style, form)
            break
    if out is None:
        out = singalong.make_tab(tab, None, style, form)
    if isinstance(out, dict) and tab.get('lyrics') and 'lyrics' not in out:
        out['lyrics'] = tab['lyrics']
    return out


def result(store, job_id):
    """Everything the review page needs, read back from the files on disk."""
    job = store.get(job_id)
    folder = store.folder(job_id)
    final = folder/'arrangement'/'final'
    versions = []
    if job.get('version_family'):
        # Family members remain reachable even after they fall out of the recent-job list.
        versions = [j for j in store.list(None) if j.get('version_family') == job['version_family']]
    tab = _ensure_tab_lyrics(read_json(final/'tab.json'), folder, job, persist=True)
    return {'job': job, 'analysis': read_json(folder/'analysis.json'), 'tab': tab,
            'versions': versions,
            'rules_tab': read_json(folder/'arrangement'/'rules'/'tab.json'), 'check': read_json(final/'check.json'),
            'embellish': read_json(final/'embellish.json'), 'video': read_json(folder/'source'/'info.json'),
            'files': {name: (folder/path).exists() for name, path in FILES.items()}}
