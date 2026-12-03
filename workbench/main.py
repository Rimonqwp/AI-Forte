"""Local workbench API: paste a YouTube link or upload a song file, transcribe here with MuScriptor, arrange, review.

Run: python -m uvicorn workbench.main:app --host 127.0.0.1 --port 8010
Listens on this machine only. Each embellishment model has its own relay key in .env (WORKBENCH_OPUS_KEY,
WORKBENCH_GEMINI_KEY; WORKBENCH_RELAY_KEY is the fallback for both), or the page sends one for one job.
Keys are never written to disk by this service or returned by it.
"""
import hashlib
import importlib.util
import os
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from sql_service.score_identity import VERSION_ID

from . import admin, embellish, jobs, media, piano_cloud, remote, score_versions, settings, song_titles, user_tags
from .embellish import MODELS, EmbellishError

ROOT = Path(__file__).resolve().parents[1]


ENV = ROOT/'.env'


def read_env(path=None):
    """{name: value} from the plain KEY=VALUE lines of .env."""
    try:
        lines = (path or ENV).read_text(encoding='utf-8').splitlines()
    except OSError:
        return {}
    pairs = (line.strip().partition('=') for line in lines)
    return {name.strip(): value.strip().strip('"\'') for name, sep, value in pairs if sep and name and not name.startswith('#')}


def load_env(path=None):
    """Existing environment variables win."""
    for name, value in read_env(path).items():
        os.environ.setdefault(name, value)


def relay_keys():
    """{model: key or None}: the model's own key, else the shared WORKBENCH_RELAY_KEY. Read from .env at
    every use, so a key saved there works without restarting; .env wins over the process environment."""
    env = {**os.environ, **read_env()}
    shared = env.get('WORKBENCH_RELAY_KEY') or env.get('HAPPYAPI_KEY') or None
    return {model: env.get(info['key_env']) or shared for model, info in MODELS.items()}


@asynccontextmanager
async def lifespan(app):
    load_env()
    app.state.store = jobs.Store()
    app.state.runner = jobs.Runner(app.state.store, relay_keys)
    app.state.runner.recover()
    yield


app = FastAPI(title='谱芽岛转谱工作台', lifespan=lifespan)


@app.middleware('http')
async def private(request, call_next):
    response = await call_next(request)
    response.headers.setdefault('Cache-Control', 'no-store')
    return response


_viewers, _viewers_lock = {}, threading.Lock()


def claims_of(request: Request):
    """The verified account behind a request, or None. The review page polls, so a checked token is remembered."""
    token = request.headers.get('authorization', '')
    if not token:
        return None
    key = hashlib.sha256(token.encode()).digest()
    with _viewers_lock:
        known = _viewers.get(key)
    if known and known[0] > time.time():
        return known[1]
    try:
        claims = admin.verify_bearer(request)
    except HTTPException:
        return None
    if (claims.get('firebase') or {}).get('sign_in_provider') == 'anonymous':
        return None
    with _viewers_lock:
        if len(_viewers) > 500:
            _viewers.clear()
        _viewers[key] = (min(time.time()+300, claims.get('exp') or time.time()+300), claims)
    return claims


class Viewer:
    def __init__(self, claims):
        self.uid = claims.get('uid') if claims else None
        self.name = (claims.get('name') or None) if claims else None
        self.admin = bool(claims) and admin.is_admin_claims(claims)

    def owns(self, job):
        # Conversions from before accounts belong to nobody in particular and stay open, as they were.
        return not job.get('owner_uid') or job['owner_uid'] == self.uid

    def see(self, job):
        return jobs.visible(app.state.store, job, self.uid, self.admin)

    def account(self, job):
        """Where this person's corrections of the job are kept: None beside the job, a key of their own otherwise."""
        if self.owns(job):
            return None
        if not self.uid:
            raise HTTPException(401, '请先登录账号，再保存对这份谱的修改。')
        return jobs.account_key(self.uid)


def viewer(request: Request):
    return Viewer(claims_of(request))


@app.get('/api/workbench/health')
def health():
    keys = relay_keys()
    default = settings.default_arranger()
    return {'ok': True, 'weights': jobs.WEIGHTS.exists(), 'relay_key': any(keys.values()),
            'arrangers': [{'id': k, 'label': v, 'default': k == default, 'key': bool(keys.get(k)),
                           'key_env': (MODELS[k]['key_env'] or None) if k in MODELS else None}
                          for k, v in settings.arranger_labels(enabled_only=True).items()],
            'instruments': [{'id': k, 'label': v} for k, v in jobs.INSTRUMENTS.items()],
            'transcriber': 'muscriptor-large', 'transcribers': jobs.TRANSCRIBERS, 'devices': devices()}


def devices():
    """The enabled transcription devices in the order set in the admin console, with their live status."""
    default = settings.default_device()
    items = []
    for entry in settings.devices(enabled_only=True):
        target = entry['id']
        if entry.get('kind') == 'mac':
            local_models = (['muscriptor-large'] if jobs.WEIGHTS.exists() else []) + (['dettato'] if importlib.util.find_spec('dettato') else [])
            items.append({'id': target, 'label': entry['label'], 'available': bool(local_models), 'default': target == default,
                          'transcribers': local_models, 'detail': 'MuScriptor 使用 Apple MPS，Dettato 使用 CPU'})
            continue
        if target in ('cloud', 'gcp') and not remote.config(target):
            continue  # Offered only once WORKBENCH_CLOUD_SSH / WORKBENCH_GCP_JOB is set.
        found = remote.find(target, wait=False)
        items.append({'id': target, 'label': entry['label'], 'available': found['available'], 'default': target == default,
                      'detail': found['detail'], 'device': (found.get('device') or {}).get('name'),
                      'transcribers': found.get('transcribers', ['muscriptor-large'])})
    return items


@app.get('/api/workbench/video')
def video(url: str = Query(max_length=500)):
    try:
        info = media.fetch_info(url)
    except media.MediaError as exc:
        raise HTTPException(400, str(exc)) from None
    info.pop('description', None)
    return info


@app.post('/api/workbench/uploads', status_code=201)
async def upload(request: Request, filename: str = Query(min_length=1, max_length=255)):
    """The raw file is the request body (no multipart), streamed to disk and hashed on the way."""
    try:
        media.check_upload_name(filename)
    except media.MediaError as exc:
        raise HTTPException(415, str(exc)) from None
    declared = int(request.headers.get('content-length') or 0)
    if declared > media.MAX_UPLOAD_BYTES:
        raise HTTPException(413, f'文件超过 {media.MAX_UPLOAD_BYTES//1024//1024} MB。')
    media.UPLOADS.mkdir(parents=True, exist_ok=True)
    partial = media.UPLOADS/f'incoming-{uuid.uuid4().hex}.part'
    digest, size = hashlib.sha256(), 0
    try:
        with partial.open('wb') as handle:
            async for chunk in request.stream():
                size += len(chunk)
                if size > media.MAX_UPLOAD_BYTES:
                    raise HTTPException(413, f'文件超过 {media.MAX_UPLOAD_BYTES//1024//1024} MB。')
                digest.update(chunk)
                handle.write(chunk)
        if not size:
            raise HTTPException(400, '上传的文件是空的。')
        info = await run_in_threadpool(media.save_upload, partial, filename, digest.hexdigest(), size)
    except media.MediaError as exc:
        raise HTTPException(422, str(exc)) from None
    finally:
        partial.unlink(missing_ok=True)
    info.pop('description', None)
    return info


@app.get('/api/workbench/uploads/{upload_id}')
def read_upload(upload_id: str):
    try:
        info = media.upload_info(upload_id)
    except media.MediaError as exc:
        raise HTTPException(404, str(exc)) from None
    info.pop('description', None)
    return info


@app.get('/api/workbench/uploads/{upload_id}/cover')
def upload_cover(upload_id: str):
    try:
        path = media.upload_folder(upload_id)/'cover.jpg'
    except media.MediaError:
        raise HTTPException(404, '没有封面。') from None
    if not path.is_file():
        raise HTTPException(404, '没有封面。')
    return FileResponse(path, media_type='image/jpeg')


class JobRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    url: str | None = Field(default=None, max_length=500)
    upload_id: str | None = Field(default=None, max_length=40)
    instrument: str = 'guitar'
    arranger: str | None = Field(default=None, max_length=80)  # None: the default set in the admin console.
    device: str | None = Field(default=None, max_length=80)
    model_review: bool = True
    transcriber: Literal['muscriptor-large', 'dettato', 'both'] = 'muscriptor-large'
    dettato_input: Literal['vocal', 'mix', 'mix-refined', 'vocal-refined'] = 'vocal'
    piano_mode: Literal['solo', 'original'] = 'solo'
    relay_key: str | None = Field(default=None, max_length=300)
    owner_uid: str | None = Field(default=None, max_length=128)
    owner_name: str | None = Field(default=None, max_length=120)
    again: bool = False  # Convert once more although this very conversion already exists.


@app.post('/api/workbench/jobs', status_code=201)
def create(body: JobRequest, response: Response, who: Viewer = Depends(viewer)):
    if who.uid:  # The signed-in account, rather than whatever the page says it is.
        body.owner_uid, body.owner_name = who.uid, body.owner_name if body.owner_uid == who.uid else who.name
    if body.instrument not in jobs.INSTRUMENTS:
        raise HTTPException(422, '暂时只支持吉他指弹六线谱和钢琴双手谱。')
    if body.instrument == 'piano':
        return create_piano(body, response, who)
    body.arranger = body.arranger or settings.default_arranger()
    body.device = body.device or settings.default_device()
    if body.arranger not in settings.arranger_labels(enabled_only=True):
        raise HTTPException(422, '这个加花模型不存在或已停用。')
    if body.device not in {d['id'] for d in settings.devices(enabled_only=True)}:
        raise HTTPException(422, '这个转录设备不存在或已停用。')
    selected = list(jobs.TRANSCRIBERS) if body.transcriber == 'both' else [body.transcriber]
    wanted = {'instrument': 'guitar', 'arranger': body.arranger, 'models': selected, 'dettato_input': body.dettato_input,
              'model_review': body.model_review}
    existing = reusable(body, wanted, response, who)
    if existing:
        return existing
    if body.device in remote.TARGETS:
        found = remote.find(body.device, max_age=0)
        if not found['available']:
            raise HTTPException(422, f"{remote.LABELS[body.device]}不可用：{found['detail']}")
        if any(m not in found.get('transcribers', ['muscriptor-large']) for m in selected):
            raise HTTPException(422, '所选设备未安装所需的转录模型。')
    info = source_info(body)
    with app.state.store.lock:  # Two people sending one link together start one conversion.
        existing = reusable(body, wanted, response, who)
        if existing:
            return existing
        return start_guitar(body, info, selected)


def reusable(body, wanted, response, who):
    vid = None if body.again or not body.url else media.video_id(body.url)
    job = vid and score_versions.same_conversion(app.state.store, ('youtube', vid), wanted)
    if job:
        response.status_code = 200
        return dict(who.see(job), reused=True)


def start_guitar(body, info, selected):
    job = jobs.new_job(app.state.store, info, {'instrument': body.instrument, 'arranger': body.arranger,
                                               'transcriber': selected[0], 'device': body.device,
                                               'model_review': body.model_review, 'dettato_input': body.dettato_input},
                       owner_uid=body.owner_uid or None, owner_name=body.owner_name or None)
    app.state.runner.submit(job['id'], body.relay_key)
    if len(selected) == 2:
        jobs.queue_model(app.state.runner, job, selected[1], body.relay_key)
    if 'dettato' in selected:
        for mode in jobs.DETTATO_INPUTS:
            if mode != body.dettato_input:
                jobs.queue_model(app.state.runner, job, 'dettato', body.relay_key, input_mode=mode)
    return job


def create_piano(body, response, who):
    """A piano job: its models run on Google Cloud only, so no other device is accepted or fallen back to."""
    body.arranger = body.arranger or settings.default_arranger()
    if body.arranger not in settings.arranger_labels(enabled_only=True):
        raise HTTPException(422, '这个加花模型不存在或已停用。')
    wanted = {'instrument': 'piano', 'arranger': body.arranger}
    existing = reusable(body, wanted, response, who)
    if existing:
        return existing
    body.device = body.device or 'gcp'
    if body.device != 'gcp':
        raise HTTPException(422, '钢琴谱只在 Google Cloud 上转录。')
    try:
        piano_cloud.find()
    except RuntimeError as exc:
        raise HTTPException(422, str(exc)) from None
    info = source_info(body)
    with app.state.store.lock:
        existing = reusable(body, wanted, response, who)
        if existing:
            return existing
        job = jobs.new_job(app.state.store, info, {
            'instrument': 'piano', 'piano_mode': body.piano_mode, 'arranger': body.arranger, 'transcriber': 'muscriptor-large',
            'device': 'gcp', 'model_review': False}, owner_uid=body.owner_uid or None, owner_name=body.owner_name or None)
        app.state.runner.submit(job['id'], body.relay_key)
    return job


def source_info(body):
    if not body.url and not body.upload_id:
        raise HTTPException(422, '请先粘贴 YouTube 链接或上传音频文件。')
    try:
        info = media.upload_info(body.upload_id) if body.upload_id else media.fetch_info(body.url)
    except media.MediaError as exc:
        raise HTTPException(400, str(exc)) from None
    if not info['allowed']:
        raise HTTPException(422, info['reason'] or '这个视频不能转换。')
    return info


@app.get('/api/workbench/jobs')
def list_jobs(limit: int = Query(12, ge=1, le=200), owner_uid: str | None = Query(default=None, max_length=128), who: Viewer = Depends(viewer)):
    return {'items': [who.see(job) for job in app.state.store.list(limit, owner_uid=owner_uid)]}


@app.get('/api/workbench/source')
def source_state(url: str = Query(max_length=500)):
    """What already exists for a public link: a finished conversion, one under way, or neither."""
    vid = media.video_id(url)
    if vid is None:
        raise HTTPException(400, '只支持单个 YouTube 视频链接。')
    found = score_versions.for_source(app.state.store, ('youtube', vid))
    return {'platform': 'youtube', 'video_id': vid, 'done': found['done'] and found['done']['id'], 'active': found['active'] and found['active']['id'],
            'title': next((job['video'].get('title') for job in found.values() if job), None)}


@app.get('/api/workbench/jobs/{job_id}/metadata')
def song_metadata(job_id: str):
    """Blank song facts from the Apple catalog. Never an error: the review page goes on without them."""
    return song_titles.missing_facts(get_job(job_id)['video'])


@app.get('/api/workbench/jobs/{job_id}/versions')
def score_version_list(job_id: str):
    """Every score of this recording, with the identity the catalogue knows it by once it is published."""
    job = get_job(job_id)
    source = score_versions.source_of(job)
    return {'platform': source and source[0], 'video_id': source and source[1], 'items': score_versions.versions(app.state.store, job)}


def get_job(job_id):
    try:
        return app.state.store.get(job_id)
    except KeyError:
        raise HTTPException(404, '任务不存在。') from None


def guitar_job(job_id):
    """The job, for the endpoints that only a guitar tab has."""
    job = get_job(job_id)
    if jobs.is_piano(job):
        raise HTTPException(409, '这是钢琴谱任务，没有这项吉他功能。')
    return job


def piano_job(job_id):
    """The finished job, for the endpoints that only a piano score has."""
    job = get_job(job_id)
    if not jobs.is_piano(job):
        raise HTTPException(409, '这不是钢琴谱任务。')
    if job['state'] != 'done':
        raise HTTPException(409, '任务还没有完成。')
    return job


@app.get('/api/workbench/jobs/{job_id}')
def read(job_id: str, who: Viewer = Depends(viewer)):
    job = get_job(job_id)
    return dict(who.see(job), comparison=None if jobs.is_piano(job) else jobs.comparison(app.state.store, job))


@app.get('/api/workbench/jobs/{job_id}/piano/{mode}')
def read_piano(job_id: str, mode: Literal['solo', 'original'], level: Literal['none', 'easy', 'medium', 'hard'] = 'none'):
    piano_job(job_id)
    out = jobs.piano().version(app.state.store.folder(job_id), mode, level)
    if out is None:
        raise HTTPException(404, '这首歌没有这种钢琴谱。' if level == 'none' else '这个难易度还没有生成。')
    return dict(out, version_id=score_versions.identity(out['tab']))


class LevelsRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    arranger: str | None = Field(default=None, max_length=80)  # None: the default set in the admin console.


@app.post('/api/workbench/jobs/{job_id}/piano/{mode}/levels')
def make_piano_levels(job_id: str, mode: Literal['solo', 'original'], body: LevelsRequest):
    """Plan and build the difficulty levels of a finished piano score."""
    piano_job(job_id)
    arranger = body.arranger or settings.default_arranger()
    if arranger not in settings.arranger_labels(enabled_only=True):
        raise HTTPException(422, '这个加花模型不存在或已停用。')
    folder = app.state.store.folder(job_id)
    try:
        jobs.piano().make_levels(folder, mode, arranger, relay_keys().get(arranger))
    except RuntimeError as exc:
        raise HTTPException(404, str(exc)) from None
    return jobs.piano().levels_info(folder, mode)


@app.get('/api/workbench/jobs/{job_id}/models')
def model_states(job_id: str):
    return jobs.comparison(app.state.store, guitar_job(job_id))


@app.post('/api/workbench/jobs/{job_id}/models/{model}')
def start_model(job_id: str, model: Literal['muscriptor-large', 'dettato'], who: Viewer = Depends(viewer)):
    return who.see(jobs.queue_model(app.state.runner, guitar_job(job_id), model))


@app.post('/api/workbench/jobs/{job_id}/dettato/{mode}')
def dettato_edition(job_id: str, mode: Literal['vocal', 'mix', 'mix-refined', 'vocal-refined'], who: Viewer = Depends(viewer)):
    return who.see(jobs.queue_model(app.state.runner, guitar_job(job_id), 'dettato', input_mode=mode))


@app.get('/api/workbench/jobs/{job_id}/result')
def read_result(job_id: str, who: Viewer = Depends(viewer)):
    job = get_job(job_id)
    if job['state'] != 'done':
        raise HTTPException(409, '任务还没有完成。')
    out = jobs.result(app.state.store, job_id)
    out['job'], out['versions'] = who.see(out['job']), [who.see(item) for item in out['versions']]
    out['version_id'] = score_versions.identity(out['tab'])
    out['embellishments'] = [] if jobs.is_piano(job) else jobs.embellishment_options(app.state.store.folder(job_id), relay_keys())
    return out


@app.get('/api/workbench/jobs/{job_id}/embellishments/{variant}')
def read_embellishment(job_id: str, variant: str):
    if guitar_job(job_id)['state'] != 'done':
        raise HTTPException(409, '任务还没有完成。')
    out = jobs.embellishment_version(app.state.store.folder(job_id), variant)
    if out is None:
        raise HTTPException(404, '这个加花版本还没有生成。')
    return dict(out, version_id=score_versions.identity(out['tab']))


@app.post('/api/workbench/jobs/{job_id}/embellishments/{model}')
def make_embellishment(job_id: str, model: str):
    """Ask another arranging model to choose embellishments for this finished tab (one relay call, then cached)."""
    job = guitar_job(job_id)
    if job['state'] != 'done':
        raise HTTPException(409, '任务还没有完成。')
    if model not in MODELS:
        raise HTTPException(404, '没有这个加花模型。')
    if not MODELS[model]['enabled']:
        raise HTTPException(409, '这个加花模型已被管理员停用。')
    try:
        out = jobs.embellish_with_model(app.state.store, job, model, relay_keys())
        return dict(out, version_id=score_versions.identity(out['tab']))
    except jobs.EmbellishmentUnavailable as exc:
        raise HTTPException(409, str(exc)) from None
    except EmbellishError as exc:
        raise HTTPException(502, str(exc)) from None


@app.get('/api/workbench/jobs/{job_id}/accompaniment')
def read_accompaniment(job_id: str, style: Literal['auto', 'strum', 'arpeggio'] = 'auto'):
    if guitar_job(job_id)['state'] != 'done':
        raise HTTPException(409, '任务还没有完成。')
    tab = jobs.accompaniment_tab(app.state.store.folder(job_id), style)
    if tab is None:
        raise HTTPException(404, '找不到这份任务的六线谱。')
    return dict(tab, version_id=score_versions.identity(tab))


class EditedNote(BaseModel):
    model_config = ConfigDict(extra='forbid')
    step: int = Field(ge=0, le=200_000)
    string: int = Field(ge=1, le=6)
    fret: int = Field(ge=0, le=24)
    steps: int = Field(ge=1, le=64)
    pitch: int | None = Field(default=None, ge=0, le=127)
    role: Literal['melody', 'bass', 'fill', 'ornament']
    source: str | None = Field(default=None, max_length=40)
    tech: Literal['hammer', 'pull', 'slide', 'harmonic'] | None = None
    vibrato: bool = False
    strum: Literal['down', 'up'] | None = None
    strum_order: int | None = Field(default=None, ge=0, le=5)
    strum_steps: float | None = Field(default=None, gt=0, le=4)
    manual: bool = True


class TabEdits(BaseModel):
    model_config = ConfigDict(extra='forbid')
    remove: list[str] = Field(default_factory=list, max_length=20_000)
    add: list[EditedNote] = Field(default_factory=list, max_length=20_000)


def edit_job(job_id, variant):
    job = guitar_job(job_id)
    if job['state'] != 'done':
        raise HTTPException(409, '任务还没有完成。')
    if not jobs.edit_variant_ok(variant):
        raise HTTPException(404, '没有这个加花版本。')
    return job


@app.get('/api/workbench/jobs/{job_id}/edits/{variant}')
def read_edits(job_id: str, variant: str, who: Viewer = Depends(viewer)):
    job = edit_job(job_id, variant)
    if not who.owns(job) and not who.uid:
        return {'remove': [], 'add': [], 'updated_at': None}
    return jobs.read_edits(app.state.store.folder(job_id), variant, who.account(job))


@app.put('/api/workbench/jobs/{job_id}/edits/{variant}')
def save_edits(job_id: str, variant: str, body: TabEdits, who: Viewer = Depends(viewer)):
    account = who.account(edit_job(job_id, variant))
    folder = app.state.store.folder(job_id)
    slots = [slot for slot in body.remove if slot.count(':') == 1 and all(part.isdigit() for part in slot.split(':'))]
    if len(slots) != len(body.remove):
        raise HTTPException(422, '删除的音符位置格式不对。')
    taken = set()
    for note in body.add:
        if (note.step, note.string) in taken:
            raise HTTPException(422, f'第 {note.step // 16 + 1} 小节同一根弦的同一位置有两个音。')
        taken.add((note.step, note.string))
    edits = {'remove': sorted(set(slots)), 'add': [note.model_dump() for note in sorted(body.add, key=lambda n: (n.step, n.string))]}
    saved = jobs.save_edits(folder, variant, edits, account)
    if account:
        jobs.remember_visitor(app.state.store, job_id, who.uid)
    return saved


@app.post('/api/workbench/jobs/{job_id}/cancel')
def cancel(job_id: str, who: Viewer = Depends(viewer)):
    job = get_job(job_id)
    if not (who.owns(job) or who.admin):
        raise HTTPException(403, '这个任务由其他账号发起，只有发起者可以取消。')
    if job['state'] not in ('queued', 'running'):
        raise HTTPException(409, '任务已经结束。')
    app.state.runner.cancel(job_id)
    return {'cancelling': True}


class Published(BaseModel):
    model_config = ConfigDict(extra='forbid')
    song_id: str = Field(max_length=100)
    arrangement_id: str = Field(max_length=100)
    piano_mode: Literal['solo', 'original'] | None = None
    piano_level: Literal['none', 'easy', 'medium', 'hard'] = 'none'


@app.post('/api/workbench/jobs/{job_id}/published')
def mark_published(job_id: str, body: Published, who: Viewer = Depends(viewer)):
    """A shortcut for lists on this machine; whether a version is public is answered by the catalogue."""
    get_job(job_id)
    entry = body.model_dump(exclude={'piano_mode', 'piano_level'})

    def change(job):
        job['published'] = entry
        if body.piano_mode and jobs.is_piano(job):  # Both kinds of score of one song can be published, at each level.
            name = body.piano_mode if body.piano_level == 'none' else f'{body.piano_mode}-{body.piano_level}'
            job['piano_published'] = {**(job.get('piano_published') or {}), name: entry}
    app.state.store.update(job_id, change)
    if who.uid:
        jobs.remember_visitor(app.state.store, job_id, who.uid)
    return who.see(get_job(job_id))


class SongDraft(BaseModel):
    """Publish-form edits saved as they are typed; song facts are shared by every run of the same song."""
    model_config = ConfigDict(extra='forbid')
    title: str = Field(default='', max_length=100)
    artist: str = Field(default='', max_length=100)
    original_artist: str | None = Field(default=None, max_length=100)
    lyricist: str = Field(default='', max_length=100)
    composer: str = Field(default='', max_length=100)
    language: str = Field(default='', max_length=20)
    style: str = Field(default='', max_length=20)
    tags: str = Field(default='', max_length=200)
    subtitle: str = Field(default='', max_length=120)
    description: str = Field(default='', max_length=120)
    level: int = Field(default=3, ge=1, le=5)
    version_id: str | None = Field(default=None, pattern=VERSION_ID)
    reviewed: bool = False  # Sent by older pages. A check is never kept: it is made anew for each score.


@app.put('/api/workbench/jobs/{job_id}/draft')
def save_draft(job_id: str, body: SongDraft, who: Viewer = Depends(viewer)):
    job = get_job(job_id)
    draft = body.model_dump(exclude={'reviewed', 'version_id'})
    if who.account(job):
        jobs.save_account_draft(app.state.store, job, who.uid, draft, body.version_id)
        jobs.remember_visitor(app.state.store, job_id, who.uid)
    else:
        jobs.save_song_draft(app.state.store, job_id, draft, body.version_id)
    return who.see(get_job(job_id))


@app.get('/api/workbench/jobs/{job_id}/files/{name}')
def file(job_id: str, name: str):
    job = get_job(job_id)
    if name not in jobs.FILES:
        raise HTTPException(404, '文件不存在。')
    path = app.state.store.folder(job_id)/jobs.FILES[name]
    if not path.exists():
        raise HTTPException(404, '文件还没有生成。')
    prefix = name.rsplit('-', 1)[0] if jobs.is_piano(job) else jobs.transcriber(job)
    filename = None if name in ('audio', 'thumbnail') else f'{prefix}-{job_id}-{path.name}'
    return FileResponse(path, filename=filename)


class AdminRoleRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    admin: bool


class AdminUserUpdateRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    display_name: str | None = None
    email: str | None = None
    email_verified: bool | None = None
    phone_number: str | None = None
    photo_url: str | None = None
    password: str | None = None
    delete_password: bool | None = None
    delete_provider: str | None = None
    disabled: bool | None = None
    level: int | None = None


class LoginEventRequest(BaseModel):
    at: int | None = None
    provider: str | None = None
    device: str | None = None


@app.post('/api/workbench/auth/login-event')
def record_auth_login_event(request: Request, body: LoginEventRequest):
    claims = admin.verify_bearer(request)
    return admin.record_login_event(
        app.state.store,
        request,
        claims,
        at=body.at,
        provider=body.provider,
        device=body.device,
    )


@app.get('/api/workbench/admin/me')
def admin_me(request: Request):
    claims = admin.verify_bearer(request)
    try:
        admin.record_login_event(app.state.store, request, claims)
    except Exception:
        pass
    email = (claims.get('email') or '').strip()
    return {
        'is_admin': admin.is_admin_claims(claims),
        'uid': claims.get('uid') or claims.get('sub') or '',
        'email': email,
        'name': claims.get('name') or '',
        'built_in_admin': email.lower() in admin.BUILT_IN_ADMINS,
    }


@app.get('/api/workbench/admin/overview')
def admin_overview(refresh: bool = False, _claims: dict = Depends(admin.require_admin)):
    return admin.build_overview(app.state.store, relay_keys, devices, force=refresh)


@app.get('/api/workbench/admin/jobs/{job_id}/detail')
def admin_job_detail(job_id: str, _claims: dict = Depends(admin.require_admin)):
    return admin.read_job_detail(app.state.store, job_id)


@app.delete('/api/workbench/admin/jobs/{job_id}')
def admin_delete_job(job_id: str, _claims: dict = Depends(admin.require_admin)):
    return admin.delete_workbench_job(app.state.store, job_id)


@app.post('/api/workbench/admin/users/{uid}/role')
def admin_set_role(uid: str, body: AdminRoleRequest, claims: dict = Depends(admin.require_admin)):
    actor_uid = claims.get('uid') or claims.get('sub') or ''
    return admin.set_user_admin_role(uid, body.admin, actor_uid)


@app.patch('/api/workbench/admin/users/{uid}')
def admin_update_user(uid: str, body: AdminUserUpdateRequest, claims: dict = Depends(admin.require_admin)):
    actor_uid = claims.get('uid') or claims.get('sub') or ''
    updates = body.model_dump(exclude_unset=True)
    return admin.update_user_account(uid, updates, actor_uid)


@app.delete('/api/workbench/admin/users/{uid}')
def admin_delete_user(uid: str, claims: dict = Depends(admin.require_admin)):
    actor_uid = claims.get('uid') or claims.get('sub') or ''
    return admin.delete_user_account(uid, actor_uid)


@app.delete('/api/workbench/admin/users/{uid}/logins')
def admin_delete_user_logins(uid: str, at: int | None = None, provider: str | None = None, _claims: dict = Depends(admin.require_admin)):
    return admin.delete_login_events(app.state.store, uid, at=at, provider=provider)


class AdminTagRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=24)
    color: Literal['coral', 'sage', 'purple', 'teal', 'sand', 'orange'] = 'purple'


class AdminUserTagsRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    tag_ids: list[str] = Field(max_length=20)


@app.get('/api/workbench/admin/tags')
def admin_list_tags(_claims: dict = Depends(admin.require_admin)):
    return {'tags': user_tags.snapshot(app.state.store.root)['tags']}


@app.post('/api/workbench/admin/tags', status_code=201)
def admin_create_tag(body: AdminTagRequest, _claims: dict = Depends(admin.require_admin)):
    return user_tags.create(app.state.store.root, body.name, body.color)


@app.patch('/api/workbench/admin/tags/{tag_id}')
def admin_update_tag(tag_id: str, body: AdminTagRequest, _claims: dict = Depends(admin.require_admin)):
    return user_tags.update(app.state.store.root, tag_id, body.name, body.color)


@app.delete('/api/workbench/admin/tags/{tag_id}')
def admin_delete_tag(tag_id: str, _claims: dict = Depends(admin.require_admin)):
    return user_tags.delete(app.state.store.root, tag_id)


class AdminUserBatchRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    uids: list[str] = Field(min_length=1, max_length=500)
    add_tag_ids: list[str] = Field(default_factory=list, max_length=20)
    remove_tag_ids: list[str] = Field(default_factory=list, max_length=200)
    level: int | None = Field(default=None, ge=1, le=99)
    disabled: bool | None = None
    admin: bool | None = None


@app.post('/api/workbench/admin/users/batch')
def admin_batch_users(body: AdminUserBatchRequest, claims: dict = Depends(admin.require_admin)):
    account = {key: value for key, value in (('level', body.level), ('disabled', body.disabled)) if value is not None}
    if not (body.add_tag_ids or body.remove_tag_ids or account or body.admin is not None):
        raise HTTPException(422, '请至少选择一项要批量修改的内容。')
    actor_uid = claims.get('uid') or claims.get('sub') or ''
    return admin.batch_update_users(app.state.store, body.uids, actor_uid, add_tags=body.add_tag_ids,
                                    remove_tags=body.remove_tag_ids, account=account, make_admin=body.admin)


@app.put('/api/workbench/admin/users/{uid}/tags')
def admin_assign_tags(uid: str, body: AdminUserTagsRequest, _claims: dict = Depends(admin.require_admin)):
    return admin.set_user_tags(app.state.store, uid, body.tag_ids)


# ---------- Admin: embellishment models and transcription devices ----------

class AdminModelItem(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    id: str | None = Field(default=None, max_length=64)
    model: str = Field(max_length=120)
    label: str = Field(max_length=60)
    endpoint: str = Field(max_length=300)
    enabled: bool = True
    api_key: str | None = Field(default=None, max_length=400)
    clear_key: bool = False


class AdminRules(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    label: str = Field(max_length=60)
    enabled: bool = True


class AdminModelsRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    models: list[AdminModelItem] = Field(max_length=30)
    rules: AdminRules
    default_arranger: str = Field(max_length=64)


class AdminDeviceItem(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    id: str | None = Field(default=None, max_length=64)
    kind: Literal['mac', 'gpu', 'cloud', 'gcp', 'worker', 'ssh']
    label: str = Field(max_length=80)
    enabled: bool = True
    url: str | None = Field(default=None, max_length=300)
    token: str | None = Field(default=None, max_length=300)
    clear_token: bool = False
    ssh: str | None = Field(default=None, max_length=200)
    ssh_key: str | None = Field(default=None, max_length=300)
    home: str | None = Field(default=None, max_length=200)


class AdminDevicesRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    devices: list[AdminDeviceItem] = Field(max_length=30)
    default_device: str = Field(max_length=64)


def admin_settings_view():
    view = settings.admin_view(ENV)
    status = {d['id']: d for d in devices()}
    for row in view['devices']:
        live = status.get(row['id'])
        if live:
            row['status'] = {k: live.get(k) for k in ('available', 'detail', 'device', 'transcribers')}
        elif row['enabled'] and row['kind'] in ('cloud', 'gcp'):
            row['status'] = {'available': False, 'detail': '未在 .env 配置，工作台中不会显示', 'device': None, 'transcribers': []}
        else:
            row['status'] = None
    return view


@app.get('/api/workbench/admin/settings')
def admin_read_settings(_claims: dict = Depends(admin.require_admin)):
    return admin_settings_view()


@app.put('/api/workbench/admin/settings/models')
def admin_save_models(body: AdminModelsRequest, _claims: dict = Depends(admin.require_admin)):
    try:
        settings.update_models(body.model_dump(), ENV)
    except settings.SettingsError as exc:
        raise HTTPException(422, str(exc)) from None
    return admin_settings_view()


@app.put('/api/workbench/admin/settings/devices')
def admin_save_devices(body: AdminDevicesRequest, _claims: dict = Depends(admin.require_admin)):
    try:
        settings.update_devices(body.model_dump(), ENV)
    except settings.SettingsError as exc:
        raise HTTPException(422, str(exc)) from None
    remote.forget()
    return admin_settings_view()


@app.post('/api/workbench/admin/settings/models/{model_id}/test')
def admin_test_model(model_id: str, _claims: dict = Depends(admin.require_admin)):
    """One tiny chat request through the relay, to check the address, key and model ID together."""
    if model_id not in MODELS:
        raise HTTPException(404, '没有这个加花模型，请先保存。')
    info = MODELS[model_id]
    key = relay_keys().get(model_id)
    if not key:
        return {'ok': False, 'detail': '没有可用的 API Key：请为这个模型填写密钥，或在 .env 设置 WORKBENCH_RELAY_KEY。'}
    url = settings.endpoint_url(info['endpoint'])
    payload = {'model': info['model'], 'max_tokens': 16, 'messages': [{'role': 'user', 'content': 'ping'}]}
    started = time.time()
    try:
        response = embellish.requests.post(url, headers={'Authorization': 'Bearer '+key}, json=payload,
                                           timeout=(10, 60), allow_redirects=False)
    except embellish.requests.RequestException as exc:
        return {'ok': False, 'detail': f'无法连接接口地址（{type(exc).__name__}）。'}
    elapsed = round(time.time()-started, 2)
    if response.status_code in (401, 403):
        return {'ok': False, 'detail': '接口拒绝了 API Key。', 'elapsed': elapsed}
    if 'model_not_found' in response.text or response.status_code == 404:
        return {'ok': False, 'detail': f"这个密钥没有开通模型 {info['model']}，或接口地址不对（HTTP {response.status_code}）。", 'elapsed': elapsed}
    if response.status_code == 429:
        return {'ok': False, 'detail': '额度不足或请求过于频繁（HTTP 429）。', 'elapsed': elapsed}
    if not response.ok:
        return {'ok': False, 'detail': f'接口返回错误（HTTP {response.status_code}）。', 'elapsed': elapsed}
    try:
        data = response.json()
        data['choices'][0]['message']
    except (ValueError, KeyError, IndexError, TypeError):
        return {'ok': False, 'detail': '接口有响应，但返回的不是 Chat Completions 格式。', 'elapsed': elapsed}
    return {'ok': True, 'detail': f"连接正常，{info['model']} 在 {elapsed} 秒内返回。", 'elapsed': elapsed}


@app.post('/api/workbench/admin/settings/devices/{device_id}/test')
def admin_test_device(device_id: str, _claims: dict = Depends(admin.require_admin)):
    entry = settings.device(device_id)
    if not entry:
        raise HTTPException(404, '没有这个设备，请先保存。')
    if entry.get('kind') == 'mac':
        local = next((d for d in devices() if d['id'] == device_id), None)
        if local is None:
            local_models = (['muscriptor-large'] if jobs.WEIGHTS.exists() else []) + (['dettato'] if importlib.util.find_spec('dettato') else [])
            local = {'available': bool(local_models), 'transcribers': local_models, 'detail': 'MuScriptor 使用 Apple MPS，Dettato 使用 CPU'}
        return {k: local.get(k) for k in ('available', 'detail', 'transcribers')} | {'device': 'Apple 芯片'}
    found = remote.find(device_id, max_age=0)
    return {'available': found['available'], 'detail': found['detail'], 'device': (found.get('device') or {}).get('name'),
            'memory_gb': (found.get('device') or {}).get('memory_gb'), 'host': found.get('host'),
            'transcribers': found.get('transcribers', [])}
