"""Workbench jobs: one pipeline per transcription model, every intermediate file kept in the job folder.

Folder layout (.runtime/workbench/<job id>/):
  job.json                      state, steps, options, errors (never the relay key)
  source/info.json              YouTube or uploaded-file metadata; original.* audio; song.wav; thumbnail.jpg
  transcription/notes.json      notes in seconds; the selected model's native MIDI; log.txt
  transcription/remote.json     when the RTX 4060 Ti computer transcribed: its device and worker job id
  analysis.json                 tempo, downbeat, key, diatonic chords
  arrangement/rules/            rule draft with every technique: tab.json, txt, gp5, mid, check.json
  arrangement/plain/            the same fingering without any embellishment
  arrangement/final/            the version shown for review; embellish.json holds the model's choice
"""
import collections
import hashlib
import importlib.util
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

from . import arrange, dettato_runner, dettato_vocals, embellish, lyrics, media, remote, seam_review, settings, singalong, timing, vocal_alignment, vocal_refined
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
# Both lists are edited in the admin console (workbench/settings.py) and read again on every use.
ARRANGERS = settings.Live(settings.arranger_labels)
INSTRUMENTS = {'guitar': '吉他 · 指弹六线谱', 'piano': '钢琴 · 双手五线谱'}
TRANSCRIBERS = {'muscriptor-large': 'MuScriptor Large', 'dettato': 'Dettato'}
RAW_MIDI = {'muscriptor-large': 'muscriptor.mid', 'dettato': 'dettato.mid'}
DEVICES = settings.Live(settings.device_labels)
FILES = {
    'audio': 'source/song.wav', 'thumbnail': 'source/thumbnail.jpg', 'notes': 'transcription/notes.json',
    'muscriptor-midi': 'transcription/muscriptor.mid', 'dettato-midi': 'transcription/dettato.mid',
    'dettato-vocal-midi': 'transcription/vocal/dettato.mid', 'dettato-guided-midi': 'transcription/vocal-guided.mid',
    'dettato-lead-midi': 'transcription/vocal-lead.mid',
    'dettato-mix-refined-midi': 'transcription/mix-refined.mid',
    'dettato-vocal-refined-midi': 'transcription/vocal-refined.mid',
    'gp5': 'arrangement/final/fingerstyle.gp5',
    'timing-midi': 'transcription/timing.mid', 'timing-report': 'transcription/timing.json',
    'model-midi': 'transcription/model.mid',
    'midi': 'arrangement/final/fingerstyle.mid', 'melody-midi': 'arrangement/final/melody.mid',
    'accompaniment-midi': 'arrangement/final/accompaniment.mid', 'text': 'arrangement/final/fingerstyle_tab.txt',
    'tab': 'arrangement/final/tab.json', 'rules-gp5': 'arrangement/rules/fingerstyle.gp5',
    'rules-midi': 'arrangement/rules/fingerstyle.mid', 'rules-text': 'arrangement/rules/fingerstyle_tab.txt',
    **{f'piano-{mode}-{name}': f'arrangement/piano/{mode}/{path}' for mode in ('solo', 'original') for name, path in
       (('xml', 'piano.musicxml'), ('midi', 'piano.mid'), ('right', 'right.mid'), ('left', 'left.mid'))},
    **{f'piano-{mode}-{level}-{name}': f'arrangement/piano/{mode}/{level}/{path}' for mode in ('solo', 'original') for level in ('easy', 'medium', 'hard')
       for name, path in (('xml', 'piano.musicxml'), ('midi', 'piano.mid'), ('right', 'right.mid'), ('left', 'left.mid'))},
    'transkun-stem-midi': 'transcription/piano/piano-stem.mid', 'transkun-mix-midi': 'transcription/piano/piano-mix.mid',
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
        return corrected(job)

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

    def list(self, limit=20, owner_uid=None):
        jobs = [read_json(p/'job.json') for p in self.root.iterdir() if (p/'job.json').exists()]
        jobs = [j for j in jobs if j and (owner_uid is None or j.get('owner_uid') in (owner_uid, None) or owner_uid in j.get('visitors', ()))]
        jobs.sort(key=lambda j: -j['created_at'])
        return [corrected(job) for job in jobs[:limit]]


def corrected(job):
    return {**job, 'video': media.correct_suggestion(job['video'])} if job.get('video') else job


def transcriber(job):
    return job['options'].get('transcriber', 'muscriptor-large')


def is_piano(job):
    return job.get('options', {}).get('instrument') == 'piano'


def piano():
    """The piano pipeline (it imports this module)."""
    from . import piano_jobs
    return piano_jobs


def steps(model, instrument='guitar'):
    if instrument == 'piano':
        return [{'id': key, 'label': label, 'state': 'pending', 'progress': 0., 'detail': ''} for key, label in piano().STEPS]
    labels = {'model': '准备 '+TRANSCRIBERS[model]+' 模型', 'transcribe': TRANSCRIBERS[model]+' 转录'}
    return [{'id': key, 'label': labels.get(key, label), 'state': 'pending', 'progress': 0., 'detail': ''}
            for key, label in STEPS]


def new_job(store, video, options, job_id=None, comparison_parent=None, source_job=None, owner_uid=None, owner_name=None):
    job_id = job_id or uuid.uuid4().hex[:12]
    if options.get('transcriber') == 'dettato':
        options = dict(options, model_review=False, dettato_input=options.get('dettato_input', 'vocal'))
    job = {'id': job_id, 'state': 'queued', 'created_at': time.time(), 'video': {k: v for k, v in video.items() if k != 'description'},
           'options': options, 'steps': steps(options.get('transcriber', 'muscriptor-large'), options.get('instrument')),
           'error': None, 'published': None}
    if comparison_parent:
        job['comparison_parent'] = comparison_parent
    if source_job:
        job['dettato_source_job'] = source_job
    if owner_uid:
        job['owner_uid'] = owner_uid
    if owner_name:
        job['owner_name'] = owner_name
    store.folder(job_id).mkdir(parents=True, exist_ok=True)
    write_json(store.folder(job_id)/'source'/'info.json', video)
    store.save(job)
    return job


def peer_id(primary):
    return uuid.uuid5(uuid.NAMESPACE_URL, 'puyadao-workbench-model/'+primary).hex[:20]


def dettato_variant_id(original):
    return uuid.uuid5(uuid.NAMESPACE_URL, 'puyadao-dettato-input/'+original).hex[:20]


def dettato_input(job):
    # Completed jobs from before vocal separation contain a mix-only transcription.
    return job['options'].get('dettato_input', 'mix')


DETTATO_INPUTS = ('vocal', 'mix', 'mix-refined', 'vocal-refined')


def edition_id(primary, mode):
    first = dettato_input(primary)
    if mode == first:
        return primary['id']
    # Preserve the original two edition IDs, including jobs made before modes were stored.
    if {first, mode} == {'mix', 'vocal'}:
        return dettato_variant_id(primary['id'])
    return uuid.uuid5(uuid.NAMESPACE_URL, 'puyadao-dettato-input/'+primary['id']+'/'+mode).hex[:20]


def comparison(store, job):
    root = store.get(job['comparison_parent']) if job.get('comparison_parent') else job
    peer = read_json(store.folder(peer_id(root['id']))/'job.json')
    runs = {transcriber(run): run for run in (root, peer) if run}
    editions = {}
    det = runs.get('dettato')
    if det:
        for mode in DETTATO_INPUTS:
            run = det if mode == dettato_input(det) else read_json(store.folder(edition_id(det, mode))/'job.json')
            if run:
                editions[mode] = run
        if transcriber(job) == 'dettato':
            runs['dettato'] = job
        elif editions.get('vocal', {}).get('state') == 'done':
            runs['dettato'] = editions['vocal']
    return {'root': root['id'], 'dettato_inputs': [
        {'mode': mode, 'id': editions[mode]['id'], 'state': editions[mode]['state']} if mode in editions
        else {'mode': mode, 'id': None, 'state': 'missing'} for mode in DETTATO_INPUTS],
        'models': [
        {'model': model, 'id': runs[model]['id'], 'state': runs[model]['state']} if model in runs
        else {'model': model, 'id': None, 'state': 'missing'} for model in TRANSCRIBERS]}


def queue_model(runner, job, model, key=None, input_mode=None):
    store = runner.store
    with store.lock:
        group = comparison(store, job)
        slot = (next(item for item in group['dettato_inputs'] if item['mode'] == input_mode) if input_mode else
                next(item for item in group['models'] if item['model'] == model))
        if slot['id']:
            run = store.get(slot['id'])
            if run['state'] not in ('cancelled', 'failed'):
                return run
            run.update(state='queued', steps=steps(model), error=None)
            run.pop('finished_at', None)
            store.save(run)
            runner.cancelled.discard(run['id'])
        else:
            root = store.get(group['root'])
            video = comparison_video(store, root)
            options = dict(root['options'], transcriber=model)
            run_id, source_job = peer_id(root['id']), None
            if input_mode:
                options['dettato_input'] = input_mode
                primary_id = root['id'] if transcriber(root) == 'dettato' else peer_id(root['id'])
                primary = read_json(store.folder(primary_id)/'job.json')
                if primary:
                    source_job, run_id = primary_id, edition_id(primary, input_mode)
            run = new_job(store, video, options, run_id, comparison_parent=root['id'], source_job=source_job,
                          owner_uid=root.get('owner_uid'), owner_name=root.get('owner_name'))
        runner.submit(run['id'], key)
        return run


SONG_FIELDS = ('title', 'artist', 'original_artist', 'lyricist', 'composer', 'language', 'style', 'tags')


def save_song_draft(store, job_id, draft, version_id=None):
    """Keep the publish form's edits: song facts go to every run of the song (models and melody sources),
    the arrangement fields only to this run, kept apart per version."""
    song, arrangement = split_draft(draft)
    group = comparison(store, store.get(job_id))
    family = {group['root']} | {run['id'] for run in group['models'] + group['dettato_inputs'] if run['id']}
    for member in family - {job_id}:
        try:
            store.update(member, lambda j: j.update(song_draft=song))
        except KeyError:
            pass

    def change(job):
        job.update(song_draft=song, arrangement_draft=arrangement)
        if version_id:
            job['version_drafts'] = {**(job.get('version_drafts') or {}), version_id: arrangement}
    return store.update(job_id, change)


def split_draft(draft):
    # An older page sends no original singer: what was recognised stays.
    return {key: draft[key] for key in SONG_FIELDS if draft.get(key) is not None}, {key: value for key, value in draft.items() if key not in SONG_FIELDS}


# What somebody typed or corrected on a job is theirs; a public link shares only the conversion itself.
DRAFT_FIELDS = ('song_draft', 'arrangement_draft', 'version_drafts')


def account_key(uid):
    return hashlib.sha256(uid.encode()).hexdigest()[:24]


def account_draft_path(store, job, uid):
    video = job.get('video') or {}
    name = f"{'upload' if video.get('source') == 'upload' else 'youtube'}-{video.get('video_id') or job['id']}"
    return store.root/'drafts'/account_key(uid)/f'{name}.json'


def save_account_draft(store, job, uid, draft, version_id=None):
    path = account_draft_path(store, job, uid)
    song, arrangement = split_draft(draft)
    with store.lock:
        saved = read_json(path) or {}
        versions = saved.get('version_drafts') or {}
        if version_id:
            versions[version_id] = arrangement
        write_json(path, {'song_draft': song, 'arrangement_draft': arrangement, 'version_drafts': versions})


def visible(store, job, uid=None, admin=False):
    """The job as this account may see it: the maker's drafts for the maker, one's own for anybody else."""
    owner = job.get('owner_uid')
    out = {key: value for key, value in job.items() if key != 'visitors'}
    if not owner or owner == uid or admin:
        return out
    out = {key: value for key, value in out.items() if key not in DRAFT_FIELDS}
    return {**out, **(read_json(account_draft_path(store, job, uid)) or {})} if uid else out


def remember_visitor(store, job_id, uid):
    """A published or worked-on score stays in this account's list, whoever started the conversion."""
    def change(job):
        if job.get('owner_uid') and uid not in (job['owner_uid'], *job.get('visitors', ())):
            job['visitors'] = [*job.get('visitors', ()), uid]
    return store.update(job_id, change)


def comparison_video(store, root):
    video = media.correct_suggestion(read_json(store.folder(root['id'])/'source'/'info.json') or dict(root['video']))
    if root.get('version_family') and video.get('suggestion', {}).get('title'):
        suggestion = video['suggestion']
        video['suggestion'] = dict(suggestion, title=suggestion['title'].partition(' · ')[0])
    return video


def audio_digest(wav):
    digest = hashlib.sha256()
    with wav.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def dettato_cache(wav):
    return LOCAL_CACHE.parent/'transcriptions'/('dettato-'+dettato_runner.VERSION)/(audio_digest(wav)+'.mid')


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
        job = self.store.get(job_id)
        model = 'piano' if is_piano(job) else transcriber(job)  # Piano jobs never wait behind guitar ones.
        with self.store.lock:
            if model not in self.workers:
                self.workers[model] = ModelWorker(self.store, self.relay_keys, self.cancelled)
            return self.workers[model]

    def submit(self, job_id, key=None):
        self.worker_for(job_id).queue.put((job_id, key))

    def cancel(self, job_id):
        self.worker_for(job_id).cancel(job_id)

    def recover(self):
        """Resume queued jobs and active remote work, and report interrupted local work."""
        # A queued companion has not incurred compute or modified any artifacts.
        for job in reversed(self.store.list(200)):
            if job['state'] not in ('queued', 'running'):
                continue
            if job['state'] == 'queued':
                self.submit(job['id'])
                continue
            out = self.store.folder(job['id'])/'transcription'
            sent = [read_json(folder/'remote.json', {}) for folder in (out, out/'vocal', out/'piano')]
            if any(s.get('state') == 'running' and s.get('worker_job') for s in sent) and job['options'].get('device') in remote.TARGETS:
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
                kind = piano().PianoPipeline if is_piano(self.store.get(job_id)) else Pipeline
                kind(self, job_id).run()
            except Exception:  # The worker must survive any single job.
                traceback.print_exc()
            finally:
                self.keys.pop(job_id, None)
                del key


class Pipeline:
    STEPS = None  # A subclass's own steps; guitar jobs use the module's.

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
            for key, _ in self.STEPS or STEPS:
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
        reference_id = job.get('dettato_source_job') or job.get('comparison_parent') or peer_id(self.id)
        reference = self.store.folder(reference_id)/'source'
        if (source/'song.wav').exists():  # A job resumed after a restart.
            self.step('download', 'done', 1, '音频已在任务文件夹里')
        elif (reference/'song.wav').is_file():
            copy_artifact(reference/'song.wav', source/'song.wav')
            self.step('download', 'done', 1, '沿用对比版本的同一份音频')
        elif job['video'].get('source') == 'upload':
            uploaded = media.upload_folder(job['video']['upload_id'])
            if not (uploaded/'song.wav').is_file():
                raise media.MediaError('上传的音频已不存在，请重新上传。')
            source.mkdir(parents=True, exist_ok=True)
            copy_artifact(uploaded/'song.wav', source/'song.wav')
            self.step('download', 'done', 1, f"使用上传的 {job['video'].get('format') or ''} 文件".replace('  ', ' '))
        elif self.reuse(vid, ['source/song.wav']):
            self.step('download', 'done', 1, '沿用之前下载的音频')
        else:
            media.download_audio(vid, source, lambda f: self.step('download', progress=f*.9))
            self.step('download', 'done', 1, '音频已下载并转换为 WAV')
        if (reference/'thumbnail.jpg').is_file():
            shutil.copyfile(reference/'thumbnail.jpg', source/'thumbnail.jpg')
        elif (source/'thumbnail.jpg').is_file():
            pass
        elif job['video'].get('source') == 'upload':
            cover = media.upload_folder(job['video']['upload_id'])/'cover.jpg'
            if cover.is_file():
                shutil.copyfile(cover, source/'thumbnail.jpg')
        else:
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
        model = transcriber(job)
        self.remote = None
        if model == 'dettato':
            self.native_cache = dettato_cache(self.folder/'source'/'song.wav')
            if self.native_cache.is_file():
                self.step('model', 'done', 1, '找到这份音频的 Dettato 2.0 原始转录')
                return
        if target in remote.TARGETS:
            self.step('model', 'running', .3, f'连接{remote.LABELS[target]}')
            self.connect_remote(target, model)
            self.step('model', 'done', 1, self.remote['detail'])
            return
        if model == 'dettato':
            if not importlib.util.find_spec('dettato'):
                raise RuntimeError('本机缺少 Dettato，请运行 scripts/start_workbench.sh 安装')
            self.step('model', 'done', 1, 'Dettato 2.0 · 本机 CPU')
            return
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

    def connect_remote(self, target, model):
        found = remote.find(target, max_age=0)
        if not found['available']:
            raise RuntimeError(f"{remote.LABELS[target]}不可用：{found['detail']}")
        if model not in found.get('transcribers', ['muscriptor-large']):
            raise RuntimeError(f'{remote.LABELS[target]}还没有安装 {TRANSCRIBERS[model]}')
        self.remote = found

    # 3. Transcription in a separate process.
    def do_transcribe(self, job):
        out = self.folder/'transcription'
        out.mkdir(exist_ok=True)
        wav = self.folder/'source'/'song.wav'
        model = transcriber(job)
        if model == 'dettato':
            mix = self.dettato_take(job, wav, out, self.native_cache)
            if not mix:
                raise RuntimeError('Dettato 没有从原曲识别到音符')
            if dettato_input(job) == 'vocal':
                self.dettato_vocal_pass(job, wav, out, mix)
            else:
                self.step('transcribe', 'done', 1, f'原曲混音转录完成，共 {len(mix)} 个音')
            return
        digest = audio_digest(wav)
        def matching_take(folder):
            previous = folder/'source'/'song.wav'
            return with_vocal_pass(folder) and previous.is_file() and audio_digest(previous) == digest
        if self.reuse(job['video']['video_id'], ['transcription/notes.json', 'transcription/muscriptor.mid'], matching_take):
            notes = read_json(out/'notes.json')['notes']
            self.step('transcribe', 'done', 1, f'沿用之前的转录结果：{len(notes)} 个音')
            return
        if self.remote:
            self.transcribe_remote(job, out)
        else:
            self.transcribe_local(job, wav, out)

    def transcribe_local(self, job, wav, out):
        model = transcriber(job)
        self.step('transcribe', 'running', 0, '载入模型')
        module = ['workbench.dettato_runner'] if model == 'dettato' else ['workbench.transcribe_runner', str(self.weights)]
        command = [sys.executable, '-m', *module, str(wav), str(out)]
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
            raise RuntimeError(TRANSCRIBERS[model]+' 转录失败：'+(' / '.join(tail)[-300:] or f'退出码 {process.returncode}'))
        notes = read_json(out/'notes.json')['notes']
        counts = collections.Counter(n['instrument'] for n in notes)
        self.step('transcribe', 'done', 1, f'{len(notes)} 个音，用时 {(time.time()-started)/60:.1f} 分钟；'+'、'.join(f'{k} {v}' for k, v in counts.most_common(5)))

    def dettato_take(self, job, wav, out, cache):
        out.mkdir(parents=True, exist_ok=True)
        if cache.is_file():
            shutil.copyfile(cache, out/'dettato.mid')
            dettato_runner.write_notes(out)
        else:
            target = job['options'].get('device', 'mac')
            if target in remote.TARGETS:
                if not self.remote:
                    self.connect_remote(target, 'dettato')
                self.transcribe_remote(job, out, wav)
            else:
                self.transcribe_local(job, wav, out)
            cache.parent.mkdir(parents=True, exist_ok=True)
            partial = cache.with_suffix('.'+self.id+'.part')
            shutil.copyfile(out/'dettato.mid', partial)
            os.replace(partial, cache)
        return read_json(out/'notes.json')['notes']

    def dettato_vocal_pass(self, job, wav, out, mix):
        self.step('transcribe', 'running', .45, '用 Demucs 分离主唱，准备单独转录人声')
        cache_root = LOCAL_CACHE.parent/'timing'
        features = timing.prepare_features(wav, cache_root)
        self._prepared_timing_features = features
        stem = timing.feature_folder(wav, cache_root)/'vocals.wav'
        self.step('transcribe', progress=.55, detail='转录分离人声')
        cache = dettato_cache(stem)
        sung = self.dettato_take(job, stem, out/'vocal', cache)
        self.step('transcribe', 'running', .92, '对照原曲转录和人声音高，核对旋律缺口')
        notes, report = dettato_vocals.combine(mix, sung, features['vocals_f0'])
        report.update(mix_sha256=self.native_cache.stem, vocal_sha256=cache.stem)
        timing.write_transcription_midi(out/'vocal-guided.mid', notes, out/'dettato.mid', add_voice=True)
        timing.write_transcription_midi(out/'vocal-lead.mid', [n for n in notes if n['instrument'] == 'voice'],
                                        out/'vocal-guided.mid')
        write_json(out/'vocal_guided_notes.json', {'model': 'dettato', 'model_version': dettato_runner.VERSION,
                                                  'vocal_pass': report, 'notes': notes})
        self.step('transcribe', 'done', 1, f"分离人声保留 {report['kept_stem']} 个音，混音补回 {report['added_from_mix']} 个音")

    def transcribe_remote(self, job, out, wav=None):
        """Upload song.wav to the GPU computer, mirror its progress, then copy its files back here."""
        client, name = self.remote['client'], self.remote['device'].get('name', remote.LABEL)
        wav = wav or self.folder/'source'/'song.wav'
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
                kwargs = {'transcriber': 'dettato'} if transcriber(job) == 'dettato' else {}
                worker_id = client.upload(wav, job['video'].get('video_id', ''), uploaded, **kwargs)['id']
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
        for file_name in ('log.txt', RAW_MIDI[transcriber(job)], 'notes.json'):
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
        if transcriber(job) != 'muscriptor-large' or job['options'].get('model_review') is not True:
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
        guided = transcriber(job) == 'dettato' and dettato_input(job) == 'vocal'
        original = read_json(transcription/('vocal_guided_notes.json' if guided else 'notes.json'))
        template = transcription/('vocal-guided.mid' if guided else RAW_MIDI[transcriber(job)])
        self.notes = original['notes']
        model_report = read_json(transcription/'model_review.json', {})
        reviewed = read_json(transcription/'reviewed_notes.json', {})
        model_summary = {'status': 'not_run', 'changed_notes': 0}
        (transcription/'model.mid').unlink(missing_ok=True)
        # A completed review is an input, never a reason to rerun the model here. A stale
        # report or one missing its derived notes must not be advertised as a new MIDI.
        review_enabled = transcriber(job) == 'muscriptor-large' and job['options'].get('model_review', True)
        if review_enabled and isinstance(model_report, dict):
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
        elif not review_enabled:
            model_summary['status'] = 'disabled'
        report = {'timing': {'status': 'disabled', 'changed_notes': 0}, 'piano_cleanup': None,
                  'vocal_alignment': {'status': 'disabled', 'changed_notes': 0, 'changed_boundaries': 0}}
        # Raw model artifacts stay immutable. Derived notes feed both analysis and the arranger.
        for name in ('timed_notes.json', 'timing.mid', 'timing.json'):
            (transcription/name).unlink(missing_ok=True)
        refine_mix = transcriber(job) == 'dettato' and dettato_input(job) == 'mix-refined'
        refine_vocal = transcriber(job) == 'dettato' and dettato_input(job) == 'vocal-refined'
        self._refined_accompaniment = None
        if not refine_mix and not refine_vocal and job['options'].get('timing', 'audio') != 'off':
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
                timing.write_transcription_midi(transcription/'timing.mid', self.notes, template)
        if model_summary['status'] == 'applied':
            # The model-review download is this version's final transcription, including
            # any following vocal/comping timing corrections. Raw MIDI remains available.
            timing.write_transcription_midi(transcription/'model.mid', self.notes, transcription/'muscriptor.mid')
        write_json(transcription/'timing.json', report)
        self.analysis = analyse(self.notes, respect_vocals=True) if refine_vocal else analyse(self.notes)
        # The first model to finish analysis publishes the grid before its peer chooses one.
        # vocal-refined keeps its own vocal-density-aware tempo and always verifies beats against audio.
        with self.store.video_lock(job['video']['video_id']):
            if not refine_vocal:
                reference_id = job.get('dettato_source_job') or job.get('comparison_parent') or peer_id(self.id)
                reference = self.store.folder(reference_id)
                grid = read_json(reference/'analysis.json', {})
                wav = reference/'source'/'song.wav'
                if grid.get('beats') and wav.is_file() and audio_digest(wav) == audio_digest(self.folder/'source'/'song.wav'):
                    for field in ('bpm', 't0', 'step_seconds', 'beats', 'downbeat_share', 'key', 'chords', 'tonic_chord', 'audio_grid'):
                        if field in grid:
                            self.analysis[field] = grid[field]
                    self.analysis['grid_source_job'] = reference_id
            audio = self.folder/'source'/'song.wav'
            if job['options'].get('timing') != 'off' and audio.is_file() and 'audio_grid' not in self.analysis:
                try:
                    self.analysis.update(calibrate_grid(audio, self.analysis))
                except Exception as exc:
                    self.log('音频节拍核对未完成，沿用转录拍点：'+str(exc))
            self.analysis['model_review'] = model_summary
            if refine_mix:
                self.step('analyse', progress=.7, detail='直接从原曲混音核对主唱音高和唱音时值')
                self.refine_mix_melody()
            elif refine_vocal:
                self.step('analyse', progress=.55, detail='用 Demucs 分离人声精修主旋律并准备伴奏和声特征')
                self._vocal_refined_raw_notes = list(self.notes)
                self.refine_vocal_studio(job)
            if guided:
                self.analysis['dettato_vocal_pass'] = original['vocal_pass']
            self.analysis['timing'] = {k: v for k, v in report['timing'].items() if k not in ('changes', 'release_adjustments')}
            self.analysis['vocal_alignment'] = {k: v for k, v in report['vocal_alignment'].items() if k not in ('changes', 'uncertain')}
            if report['piano_cleanup'] is not None:
                self.analysis['piano_cleanup'] = {k: v for k, v in report['piano_cleanup'].items() if k not in ('changes', 'uncertain')}
            write_json(self.folder/'analysis.json', self.analysis)
        a = self.analysis
        detail = f"{a['bpm']:g} BPM，{a['key']['name']} 调（{'大调' if a['key']['mode'] == 'major' else '小调'}）"
        if refine_mix:
            self.step('analyse', 'done', 1, detail+f"；混音核对后保留 {a['mix_pitch']['lead_notes']} 个主旋律音")
        elif refine_vocal:
            vr = a['vocal_refined']
            self.step('analyse', 'done', 1, detail+f"；分离精修保留 {vr['lead_notes']} 个主旋律音"
                      +(f"（补回 {vr['instrumental'].get('recovered_peer_bass', 0)} 个贝斯音）" if vr.get('instrumental', {}).get('recovered_peer_bass') else ''))
        elif report['timing']['status'] == 'unavailable':
            self.step('analyse', 'warning', 1, detail+'；音频校正未执行，已保留校时前音符')
        else:
            self.step('analyse', 'done', 1, detail+f"；校正起音 {report['timing'].get('changed_onsets', report['timing']['changed_notes'])} 个")

    def _peer_muscriptor_notes(self, job, digest):
        """Return peer MuScriptor notes for the exact same audio if already transcribed."""
        try:
            group = comparison(self.store, job)
        except KeyError:
            return None
        for run in group.get('models', ()):
            if run.get('model') != 'muscriptor-large' or not run.get('id'):
                continue
            folder = self.store.folder(run['id'])
            wav = folder/'source'/'song.wav'
            notes_file = folder/'transcription'/'notes.json'
            if wav.is_file() and notes_file.is_file() and audio_digest(wav) == digest:
                body = read_json(notes_file)
                if isinstance(body, dict) and isinstance(body.get('notes'), list):
                    return body['notes']
        return None

    def refine_vocal_studio(self, job):
        audio = self.folder/'source'/'song.wav'
        source = self.folder/'transcription'
        digest = audio_digest(audio)
        cache_root = LOCAL_CACHE.parent/'timing'
        features = getattr(self, '_prepared_timing_features', None)
        if features is None:
            features = timing.prepare_features(audio, cache_root)
            self._prepared_timing_features = features
        self._refined_accompaniment = features.get('accompaniment')
        vocals_wav = timing.feature_folder(audio, cache_root)/'vocals.wav'
        analysis = self.analysis
        grid = arrange.Grid(analysis['bpm'], analysis['t0'], analysis['chords'], analysis['tonic_chord'],
                            tuple(analysis.get('beats', ())))
        articulation = {}
        inst_report = {}
        if any(n['instrument'] == 'voice' for n in self.notes):
            self.step('analyse', progress=.72, detail='在分离人声上提取高精度 RMVPE 音高与音节包络')
            vp, vc = vocal_refined.vocal_rmvpe(vocals_wav, LOCAL_CACHE.parent, digest)
            mp = mc = None
            try:
                mp, mc = mix_pitch.evidence(audio, LOCAL_CACHE.parent, digest)
            except Exception as exc:
                self.log('混音回退 F0 未加载，仅使用分离人声 RMVPE：'+str(exc))
            voc_f0 = features.get('vocals_f0') or {}
            self.notes = vocal_refined.score_vocal_notes(
                self.notes, grid, vp, vc,
                voc_rms=voc_f0.get('rms'), voc_times=voc_f0.get('times'),
                mix_pitch_arr=mp, mix_conf=mc,
                key_info=analysis.get('key'), report=articulation,
            )
        peer_notes = self._peer_muscriptor_notes(job, digest)
        self.notes = vocal_refined.fuse_instrumental_notes(
            self.notes, peer_notes, self._refined_accompaniment, report=inst_report,
        )
        lead = [n for n in self.notes if n['instrument'] == 'voice']
        analysis['vocal_refined'] = {
            'estimator': 'demucs-htdemucs+RMVPE',
            'mix_sha256': digest,
            'lead_notes': len(lead),
            'used_peer_ensemble': bool(peer_notes),
            'articulation': articulation,
            'instrumental': inst_report,
        }
        write_json(source/'vocal_refined_notes.json', {'notes': self.notes, 'vocal_refined': analysis['vocal_refined']})
        timing.write_transcription_midi(source/'vocal-refined.mid', self.notes, source/'dettato.mid', add_voice=True)
        timing.write_transcription_midi(source/'vocal-lead.mid', lead, source/'vocal-refined.mid')

    def refine_mix_melody(self):
        audio = self.folder/'source'/'song.wav'
        source = self.folder/'transcription'
        digest = audio_digest(audio)
        analysis = self.analysis
        grid = arrange.Grid(analysis['bpm'], analysis['t0'], analysis['chords'], analysis['tonic_chord'],
                            tuple(analysis.get('beats', ())))
        articulation = {}
        if any(n['instrument'] == 'voice' for n in self.notes):
            pitch, confidence = mix_pitch.evidence(audio, LOCAL_CACHE.parent, digest)
            self.notes = mix_pitch.score_notes(self.notes, grid, pitch, confidence, report=articulation)
        lead = [n for n in self.notes if n['instrument'] == 'voice']
        analysis['mix_pitch'] = {'estimator': 'RMVPE', 'mix_sha256': digest, 'lead_notes': len(lead),
                                 'articulation': articulation}
        write_json(source/'mix_refined_notes.json', {'notes': self.notes, 'mix_pitch': analysis['mix_pitch']})
        timing.write_transcription_midi(source/'mix-refined.mid', self.notes, source/'dettato.mid', add_voice=True)
        timing.write_transcription_midi(source/'vocal-lead.mid', lead, source/'mix-refined.mid')

    # 5. Rule draft (and the plain fingering) for comparison and as the model's candidates.
    def do_arrange(self, job):
        self.step('arrange', 'running', .1, '搜索变调夹和指位')
        title = job['video']['suggestion']['title'] or job['video']['title']
        self.title = f'{title} - fingerstyle'
        refine_vocal = transcriber(job) == 'dettato' and dettato_input(job) == 'vocal-refined'
        harmony_report = {}
        chord_estimator = None
        if refine_vocal:
            acc = getattr(self, '_refined_accompaniment', None)
            spelling = self.analysis.get('key', {}).get('spelling')
            chord_estimator = lambda ns, bars, g: vocal_refined.estimate_chords_refined(
                ns, bars, g, accompaniment=acc, spelling=spelling, report=harmony_report,
            )
        arrange_kwargs = {'chord_estimator': chord_estimator} if chord_estimator else {}
        try:
            state = arrange.arrange_rules(self.notes, self.analysis, self.title, log=self.log, **arrange_kwargs)
        except arrange.ArrangeError:
            # If keeping a faster vocal-resolution tempo proved unplayable on guitar, fall back
            # to the standard half-time grid while preserving separated-vocal RMVPE and refined chords.
            raw = getattr(self, '_vocal_refined_raw_notes', None)
            if not (refine_vocal and raw and self.analysis.get('bpm', 0) > 100):
                raise
            self.log('细拍速指位超出手位限制，回退至标准半速网格重新精修编配')
            fallback = analyse(raw, respect_vocals=False)
            audio = self.folder/'source'/'song.wav'
            if job['options'].get('timing') != 'off' and audio.is_file():
                try:
                    fallback.update(calibrate_grid(audio, fallback))
                except Exception as exc:
                    self.log('回退网格音频节拍核对未完成：'+str(exc))
            for field in ('model_review', 'timing', 'vocal_alignment', 'piano_cleanup'):
                if field in self.analysis:
                    fallback[field] = self.analysis[field]
            self.analysis = fallback
            self.notes = list(raw)
            self.refine_vocal_studio(job)
            harmony_report.clear()
            state = arrange.arrange_rules(self.notes, self.analysis, self.title, log=self.log,
                                          chord_estimator=chord_estimator)
        if refine_vocal and harmony_report:
            self.analysis['harmony_refined'] = harmony_report
            write_json(self.folder/'analysis.json', self.analysis)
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
        ready = (folder/'arrangement'/'models'/model/'tab.json').is_file()
        if model != own_model and (info.get('enabled', True) or ready):
            options.append({'id': model, 'label': f"{info['label']} 加花", 'model': model,
                            'ready': ready, 'key': bool(keys.get(model))})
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


def edits_path(folder, variant, account=None):
    """The job's own corrections, or those of another account that reuses its public-link result."""
    base = folder/'arrangement'/'edits'
    return (base/account if account else base)/f'{variant}.json'


def edit_variant_ok(variant):
    return variant == 'final' or variant in EMBELLISHMENT_BASES or variant in embellish.MODELS


def read_edits(folder, variant, account=None):
    """Hand corrections made on the review page for one embellishment version: notes removed by their
    'step:string' slot in the generated tab, and notes added (or re-entered) in their place."""
    data = read_json(edits_path(folder, variant, account)) or {}
    return {'remove': list(data.get('remove') or []), 'add': list(data.get('add') or []), 'updated_at': data.get('updated_at')}


def save_edits(folder, variant, edits, account=None):
    path = edits_path(folder, variant, account)
    if not edits['remove'] and not edits['add']:
        path.unlink(missing_ok=True)
        return {'remove': [], 'add': [], 'updated_at': None}
    value = dict(edits, updated_at=time.time())
    write_json(path, value)
    return value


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
        can_net = bool(allow_network and (media.VIDEO_ID.match(vid) or video_info.get('source') == 'upload'))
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


ACCOMPANIMENT_NOTES = ('timed_notes.json', 'reviewed_notes.json', 'vocal_refined_notes.json', 'mix_refined_notes.json',
                       'vocal_guided_notes.json', 'notes.json')


def accompaniment_tab(folder, style, *, allow_network=True):
    """Prepare a listening edition on demand, including for jobs finished before this mode existed."""
    tab = read_json(folder/'arrangement'/'final'/'tab.json')
    if not tab:
        return None
    _ensure_tab_lyrics(tab, folder, persist=allow_network, allow_network=allow_network)
    transcription = folder/'transcription'
    form = (read_json(folder/'arrangement'/'final'/'embellish.json') or {}).get('sections') or []
    review = (read_json(folder/'analysis.json') or {}).get('model_review') or {}
    files = [name for name in ACCOMPANIMENT_NOTES if name != 'reviewed_notes.json' or review.get('status') == 'applied']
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
    if is_piano(job):
        return piano().result(store, job)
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
