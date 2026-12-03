"""Database-backed public catalog and authenticated community endpoints."""
import base64
import binascii
import json
import re
import unicodedata
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator
from sqlalchemy import func, inspect, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app import relational_schema as relational

from . import content_schema as s
from .score_identity import VERSION_ID, version_id

OFFICIAL_AI_TAG = '官方 AI 乐谱'
CATEGORIES = {'乐谱选择', '练习方法', '学歌指导', '指法技巧', '演奏分享',
              '钢琴演奏', '吉他弹唱', '尤克里里', '翻唱', '合奏', '比赛作品', '学习交流'}


def normalize(value):
    return ''.join(unicodedata.normalize('NFKC', value).lower().split())


def now():
    return datetime.now(timezone.utc).isoformat()


def insert_once(db, table, values):
    db.execute(upsert(db, table).values(**values).on_conflict_do_nothing())


def upsert(db, table):
    return (pg_insert if db.dialect.name == 'postgresql' else sqlite_insert)(table)


def seed_catalog(engine):
    """Explicit idempotent import: never replace edits or invent community activity."""
    data = json.loads(Path(__file__).with_name('catalog_seed.json').read_text(encoding='utf-8'))
    song_rows, version_rows = [], []
    with engine.begin() as db:
        for position, item in enumerate(data['songs']):
            row = {key: item.get(key) for key in ('id', 'title', 'artist', 'instrument', 'cover', 'date', 'badge', 'color')}
            row.update(level=item.get('level', 2), key=item.get('key', 'C'), bpm=item.get('bpm', 80),
                tags=item.get('tags', []), types=item.get('types', ['五线谱', '简谱', '和弦谱', item['instrument'] + '谱']),
                style=item.get('style', '流行'), language=item.get('language', '华语'),
                home=item.get('home', False), demo=True, position=position,
                search_text=normalize(' '.join([item['title'], item['artist'], item['instrument'], '五线谱 简谱 和弦谱 乐谱'])))
            song_rows.append(row)
            for version in data['versions']:
                row = {key: version.get(key, '') for key in ('id', 'performanceId', 'author', 'avatar', 'instrument', 'type', 'key', 'subtitle', 'badge', 'description', 'sheet')}
                row.update(song_id=item['id'], level=version['level'], certified=version.get('certified', False),
                    authorLevel=version.get('authorLevel'), demo=True, created_at=now())
                version_rows.append(row)
        insert = pg_insert if db.dialect.name == 'postgresql' else sqlite_insert
        db.execute(insert(s.songs).values(song_rows).on_conflict_do_nothing())
        db.execute(insert(s.arrangements).values(version_rows).on_conflict_do_nothing())


def require_row(db, table, target_id, lock=False):
    query = select(table).where(table.c.id == target_id)
    if lock:
        query = query.with_for_update()
    row = db.execute(query).mappings().first()
    if row is None:
        raise HTTPException(404, '内容不存在或已删除。')
    return dict(row)


def require_owner(row, user):
    if row['uid'] != user['uid']:
        raise HTTPException(403, '只能修改自己发布的内容。')


class CleanBody(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class PostWrite(CleanBody):
    title: str = Field(min_length=5, max_length=100)
    body: str = Field(min_length=10, max_length=5000)
    category: str
    song_id: str | None = Field(default=None, max_length=100)

    @field_validator('category')
    @classmethod
    def category_known(cls, value):
        if value not in CATEGORIES:
            raise ValueError('讨论分类无效')
        return value


class CommentWrite(CleanBody):
    text: str = Field(min_length=1, max_length=2000)
    parent_id: str | None = Field(default=None, max_length=100)


class Toggle(CleanBody):
    active: bool = Field(strict=True)


class PracticeOpening(CleanBody):
    event_id: str = Field(pattern=r'^[a-f0-9]{32}$')


class RatingWrite(CleanBody):
    value: int | None = Field(ge=1, le=5, strict=True)


OPEN_STRINGS = {1: 64, 2: 59, 3: 55, 4: 50, 5: 45, 6: 40}
HARMONICS = {12: 12, 7: 19, 5: 24}
LANGUAGES = {'华语', '粤语', '英语', '日语', '韩语', '其他'}


class SongMeta(CleanBody):
    title: str = Field(min_length=1, max_length=100)
    artist: str = Field(min_length=1, max_length=100)
    original_artist: str = Field(default='', max_length=100)
    lyricist: str = Field(default='', max_length=100)
    composer: str = Field(default='', max_length=100)
    language: str = '华语'
    style: str = Field(default='流行', min_length=1, max_length=20)
    tags: list[str] = Field(default_factory=list, max_length=8)

    @field_validator('language')
    @classmethod
    def language_known(cls, value):
        if value not in LANGUAGES:
            raise ValueError('语言无效')
        return value

    @field_validator('tags')
    @classmethod
    def tags_short(cls, value):
        value = list(dict.fromkeys(tag.strip() for tag in value if tag.strip()))
        if any(len(tag) > 12 for tag in value):
            raise ValueError('标签最多 12 个字')
        return value


UPLOAD_ID = r'up[0-9a-f]{18}'
COVER_BYTES = 400*1024


class SourceMeta(CleanBody):
    # youtube: a public video; upload: a song file the publisher transcribed on their own workbench.
    platform: Literal['youtube', 'upload'] = 'youtube'
    video_id: str = Field(pattern=rf'^(?:[A-Za-z0-9_-]{{11}}|{UPLOAD_ID})$')
    video_title: str = Field(min_length=1, max_length=300)
    channel: str = Field(default='', max_length=200)
    channel_url: str = Field(default='', max_length=500)
    duration: int = Field(ge=1, le=600)
    upload_date: str | None = Field(default=None, pattern=r'^\d{4}-\d{2}-\d{2}$')
    thumbnail: str = Field(default='', max_length=200)

    @model_validator(mode='after')
    def youtube_only(self):
        if self.platform == 'upload':
            # Nothing is hot-linked: the cover travels with the request and is served by this service.
            if not re.fullmatch(UPLOAD_ID, self.video_id) or self.thumbnail or self.channel_url:
                raise ValueError('上传音频的来源信息无效')
            return self
        # Covers are hot-linked, so only YouTube's own thumbnail host for this very video is allowed.
        if not re.fullmatch(rf'https://i\.ytimg\.com/vi/{re.escape(self.video_id)}/(maxresdefault|hqdefault)\.jpg', self.thumbnail):
            raise ValueError('封面必须是该视频的 YouTube 缩略图')
        if self.channel_url and not re.fullmatch(r'https://www\.youtube\.com/[A-Za-z0-9@/_.-]{1,200}', self.channel_url):
            raise ValueError('频道链接无效')
        return self


class ArrangementMeta(CleanBody):
    subtitle: str = Field(min_length=2, max_length=60)
    description: str = Field(default='', max_length=120)
    level: int = Field(ge=1, le=5)
    key: str = Field(min_length=1, max_length=12)


class ScoreEvent(BaseModel):
    model_config = ConfigDict(extra='forbid')
    step: int = Field(ge=0, le=20000)
    string: int = Field(ge=1, le=6)
    fret: int = Field(ge=0, le=24)
    pitch: int = Field(ge=28, le=100)
    role: Literal['melody', 'bass', 'fill', 'ornament']
    steps: int = Field(ge=1, le=512)
    source: str | None = Field(default=None, max_length=40)
    tech: Literal['hammer', 'pull', 'slide', 'harmonic'] | None = None
    vibrato: bool = False
    # Chord strokes from the arranger and notes corrected by hand on the workbench.
    strum: Literal['down', 'up'] | None = None
    strum_order: int | None = Field(default=None, ge=0, le=5)
    strum_steps: float | None = Field(default=None, gt=0, le=4)
    manual: bool = False
    # How loud a note of an accompaniment edition is played.
    gain: float | None = Field(default=None, gt=0, le=2)


class ScoreBody(BaseModel):
    model_config = ConfigDict(extra='ignore')
    format: Literal['guitar-tab-v1']
    capo: int = Field(ge=0, le=7)
    bpm: float = Field(ge=40, le=240)
    step_seconds: float = Field(gt=0, le=1)
    t0: float = Field(ge=-30, le=30)
    bars: int = Field(ge=1, le=400)
    chords: list[str] = Field(max_length=800)
    events: list[ScoreEvent] = Field(min_length=1, max_length=6000)

    @model_validator(mode='after')
    def consistent(self):
        if abs(self.step_seconds-60/self.bpm/4) > 1e-6:
            raise ValueError('速度与网格不一致')
        if any(len(name) > 8 for name in self.chords):
            raise ValueError('和弦名称无效')
        for e in self.events:
            interval = HARMONICS.get(e.fret) if e.tech == 'harmonic' else e.fret
            if interval is None or OPEN_STRINGS[e.string]+self.capo+interval != e.pitch:
                raise ValueError('谱面音高与弦品不一致')
            if e.step >= self.bars*16:
                raise ValueError('音符超出小节范围')
        return self


class PianoNote(BaseModel):
    model_config = ConfigDict(extra='forbid')
    step: int = Field(ge=0, le=20000)
    steps: int = Field(ge=1, le=512)
    pitch: int = Field(ge=21, le=108)
    hand: Literal['L', 'R']
    role: Literal['melody', 'bass', 'inner', 'accompaniment']
    velocity: int = Field(ge=1, le=127)
    source: str | None = Field(default=None, max_length=40)


class PianoPedal(BaseModel):
    model_config = ConfigDict(extra='forbid')
    step: int = Field(ge=0, le=20000)
    steps: int = Field(ge=1, le=20000)


class PianoSpot(BaseModel):
    model_config = ConfigDict(extra='forbid')
    step: int = Field(ge=0, le=20000)


class PianoDynamic(PianoSpot):
    mark: Literal['pp', 'p', 'mp', 'mf', 'f', 'ff']


class PianoSpan(PianoSpot):
    steps: int = Field(ge=1, le=20000)


class PianoHairpin(PianoSpan):
    kind: Literal['crescendo', 'diminuendo']


class PianoHandSpot(PianoSpot):
    hand: Literal['L', 'R']


class PianoGrace(PianoHandSpot):
    into: int = Field(ge=21, le=108)
    pitches: list[Annotated[int, Field(ge=21, le=108)]] = Field(min_length=1, max_length=8)
    kind: Literal['grace', 'slide']


class PianoText(PianoSpot):
    text: Literal['rit.', 'a tempo']


class PianoStretch(PianoSpan):
    seconds: float = Field(ge=0, le=10)


class PianoExpression(BaseModel):
    """How a level is played: loudness, small notes, stops and the time they take."""
    model_config = ConfigDict(extra='forbid')
    dynamics: list[PianoDynamic] = Field(default_factory=list, max_length=400)
    hairpins: list[PianoHairpin] = Field(default_factory=list, max_length=200)
    graces: list[PianoGrace] = Field(default_factory=list, max_length=400)
    rolls: list[PianoHandSpot] = Field(default_factory=list, max_length=400)
    fermatas: list[PianoHandSpot] = Field(default_factory=list, max_length=200)
    stops: list[PianoSpan] = Field(default_factory=list, max_length=200)
    texts: list[PianoText] = Field(default_factory=list, max_length=200)
    stretches: list[PianoStretch] = Field(default_factory=list, max_length=800)


class PianoScoreBody(BaseModel):
    model_config = ConfigDict(extra='ignore')
    format: Literal['piano-score-v1']
    mode: Literal['solo', 'original']
    bpm: float = Field(ge=40, le=240)
    step_seconds: float = Field(gt=0, le=1)
    t0: float = Field(ge=-30, le=30)
    bars: int = Field(ge=1, le=400)
    fifths: int = Field(ge=-7, le=7)
    chords: list[str] = Field(max_length=800)
    beats: list[float] = Field(default_factory=list, max_length=1601)
    pedals: list[PianoPedal] = Field(default_factory=list, max_length=6000)
    notes: list[PianoNote] = Field(min_length=1, max_length=9000)
    level_id: Literal['easy', 'medium', 'hard'] | None = None
    expression: PianoExpression | None = None

    @model_validator(mode='after')
    def consistent(self):
        if abs(self.step_seconds-60/self.bpm/4) > 1e-6:
            raise ValueError('速度与网格不一致')
        if any(len(name) > 8 for name in self.chords):
            raise ValueError('和弦名称无效')
        if any(not a < b for a, b in zip(self.beats, self.beats[1:])):
            raise ValueError('拍点顺序无效')
        if any(x.step+x.steps > self.bars*16 for x in [*self.notes, *self.pedals]):
            raise ValueError('音符超出小节范围')
        return self


# How a published score shows up in the catalogue: instrument, kind, sheet and search words.
KINDS = {
    'guitar-tab-v1': ('吉他', '吉他谱', 'workbench-tab', '吉他谱 六线谱 指弹 乐谱'),
    'piano-score-v1': ('钢琴', '钢琴谱', 'workbench-piano', '钢琴谱 五线谱 双手 乐谱'),
}
GUITAR_SUBTITLE = re.compile(r'(.*?)\s*(指弹版|弹唱版)(?:（(.*?)）?)?')


def system_details(subtitle: str, score_format: str) -> str:
    """The details of an AI score say how it was made; what a publisher typed is never shown.
    Same wording as classroom/src/version-copy.js."""
    if score_format == 'piano-score-v1':
        return '右手弹旋律与和音，左手弹低音和伴奏。' if '独奏改编' in subtitle else '还原录音里的钢琴，分左右手。'
    match = GUITAR_SUBTITLE.fullmatch(subtitle.strip())
    source, kind, making = match.groups(default='') if match else ('', '', '')
    lines = [f'主旋律：{source}'] if source else []
    if kind == '指弹版' and (fancy := making.removesuffix('加花').strip()):
        short = re.sub(r'\s*\d+(?:\.\d+)*\s*', ' ', re.sub(r'^(?:Claude|Gemini)\s+', '', fancy)).strip()
        lines.append('加花：'+('无' if fancy == '不' else short or fancy))
    elif kind == '弹唱版' and making:
        lines.append('伴奏：'+making)
    return ' · '.join(lines) or '旋律保留原曲音高，加入低音、分解和弦与击勾滑泛音。'


class ModelCredits(CleanBody):
    transcription: str = Field(min_length=1, max_length=60)
    arrangement: str = Field(min_length=1, max_length=60)


class WorkbenchVersion(CleanBody):
    # The generated score the publisher reviewed. Hand corrections are published with it but keep its identity.
    id: str = Field(pattern=VERSION_ID)
    label: str = Field(default='', max_length=120)
    edited: bool = False


class WorkbenchPublish(CleanBody):
    song: SongMeta
    source: SourceMeta
    arrangement: ArrangementMeta
    score: ScoreBody | PianoScoreBody = Field(discriminator='format')
    models: ModelCredits
    version: WorkbenchVersion | None = None
    cover: str | None = Field(default=None, max_length=COVER_BYTES*4//3+8)
    _cover_bytes: bytes = PrivateAttr(b'')

    @model_validator(mode='after')
    def version_matches_score(self):
        if self.version is None:
            return self
        if self.version.id.partition('-')[0] != ('piano' if self.score.format == 'piano-score-v1' else 'guitar'):
            raise ValueError('版本与谱面的乐器不一致')
        if not self.version.edited and self.version.id != version_id(self.score.model_dump()):
            raise ValueError('提交的谱面与所选版本不一致')
        return self

    @model_validator(mode='after')
    def cover_for_uploads(self):
        if self.source.platform == 'youtube':
            if self.cover is not None:
                raise ValueError('YouTube 歌曲沿用视频缩略图')
            return self
        try:
            image = base64.b64decode(self.cover or '', validate=True)
        except (binascii.Error, ValueError):
            image = b''
        if not image.startswith(b'\xff\xd8\xff') or len(image) > COVER_BYTES:
            raise ValueError('封面必须是不超过 400 KB 的 JPEG 图片')
        self._cover_bytes = image
        return self


def cover_path(song_id):
    return f'/api/account/content/covers/{song_id}.jpg'


def public_source(row, original_artist=None):
    source = {key: value for key, value in dict(row).items() if key not in ('song_id', 'published_by')}
    return {**source, 'original_artist': original_artist} if original_artist else source


def publisher_name(uid, name):
    return name.strip()[:100] if name and name.strip() not in ('', '音乐同学') else '谱友 ' + sha256(uid.encode()).hexdigest()[:8]


def publisher_profiles(db, uids):
    """The public name and picture of each account that has a profile. Its email stays private."""
    table = relational.account_profiles
    if not uids or not inspect(db).has_table(table.name):
        return {}
    rows = db.execute(select(table.c.uid, table.c.display_name, table.c.photo_url).where(table.c.uid.in_(uids)))
    return {row.uid: ('' if '@' in row.display_name else row.display_name.strip(),
                      row.photo_url if row.photo_url.startswith('https://') else '') for row in rows}


def public_versions(db, song_id=None, user=None):
    query = select(s.arrangements, s.scores.c.uid.label('publisher_uid')).outerjoin(s.scores,
        (s.scores.c.song_id == s.arrangements.c.song_id) & (s.scores.c.arrangement_id == s.arrangements.c.id))
    if song_id is not None:
        query = query.where(s.arrangements.c.song_id == song_id)
    member_uid = user['uid'] if user and user.get('firebase', {}).get('sign_in_provider') != 'anonymous' else None
    versions = []
    records = db.execute(query.order_by(s.arrangements.c.song_id, s.arrangements.c.id)).mappings().all()
    people = publisher_profiles(db, {record['publisher_uid'] for record in records if record['publisher_uid']})
    for record in records:
        version = dict(record)
        uid = version.pop('publisher_uid')
        version['owned'] = bool(uid and uid == member_uid)
        if uid:
            profile_name, photo = people.get(uid, ('', ''))
            version['publisherName'] = publisher_name(uid, profile_name or version['author'])
            if photo:
                version['publisherPhoto'] = photo
        versions.append(version)
    return versions


def publication_list(db, platform, source_id, user=None):
    """The catalogue song for one source and which workbench version each of its scores is."""
    records = {(row['song_id'], row['arrangement_id']): row for row in db.execute(select(s.publications).where(
        s.publications.c.platform == platform, s.publications.c.source_id == source_id)).mappings()}
    song_id = next((key[0] for key in records), None) or db.scalar(select(s.song_sources.c.song_id).where(
        s.song_sources.c.platform == platform, s.song_sources.c.video_id == source_id))
    if song_id is None:
        return None, []
    recorded = set(db.scalars(select(s.publications.c.arrangement_id).where(s.publications.c.song_id == song_id)))
    stored = dict(db.execute(select(s.scores.c.arrangement_id, s.scores.c.body).where(s.scores.c.song_id == song_id)).all())
    versions = []
    for version in public_versions(db, song_id, user):
        record = records.get((song_id, version['id']))
        # A score without a record predates it: its content says which version it is. A score recorded under
        # another source of the same song belongs to that source.
        if record is None and version['id'] not in recorded and version['id'] in stored:
            identity = version_id(stored[version['id']])
        else:
            identity = record['version_id'] if record else None
        versions.append(dict(version, version_id=identity, label=record['label'] if record else ''))
    return song_id, versions


def total_practice():
    counts = s.practice_counts.c
    return select(func.coalesce(func.sum(counts.count), 0)).where(counts.song_id == s.songs.c.id).scalar_subquery()


def rating_query(table):
    return select(func.avg(table.c.value).label('rating'), func.count().label('n'))


def rating_fields(rating, count):
    return {'rating': round(float(rating), 2) if count else None, 'ratingCount': count}


def favorite_counts(db, ids):
    """How many accounts saved each song or any of its versions, or None where accounts are not stored."""
    items = relational.account_items
    if not inspect(db).has_table(items.name):
        return None
    return dict(db.execute(select(items.c.target_id, func.count(items.c.uid.distinct()))
        .where(items.c.state_key.in_(('favorites', 'practice-favorites')), items.c.target_id.in_(ids)).group_by(items.c.target_id)).all())


def attach_metrics(db, songs, versions=None):
    if not songs:
        return
    ids = [song['id'] for song in songs]
    counts = s.practice_counts.c
    totals, by_version = {}, {}
    for song_id, version_id, count in db.execute(select(counts.song_id, counts.arrangement_id, counts.count).where(counts.song_id.in_(ids))):
        totals[song_id] = totals.get(song_id, 0) + count
        by_version[song_id, version_id] = count
    song_ratings = s.song_ratings
    averages = {song_id: (rating, count) for rating, count, song_id in db.execute(
        rating_query(song_ratings).add_columns(song_ratings.c.song_id).where(song_ratings.c.song_id.in_(ids)).group_by(song_ratings.c.song_id))}
    favorites = favorite_counts(db, ids)
    for song in songs:
        song['totalPracticeCount'] = totals.get(song['id'], 0)
        if favorites is not None:
            song['favoriteCount'] = favorites.get(song['id'], 0)
        song.update(rating_fields(*averages.get(song['id'], (None, 0))))
    if versions is None:
        return
    ratings = s.arrangement_ratings
    averages = {(song_id, version_id): (rating, count) for rating, count, song_id, version_id in db.execute(
        rating_query(ratings).add_columns(ratings.c.song_id, ratings.c.arrangement_id)
        .where(ratings.c.song_id.in_(ids)).group_by(ratings.c.song_id, ratings.c.arrangement_id))}
    for version in versions:
        key = (version['song_id'], version['id'])
        version['practiceCount'] = by_version.get(key, 0)
        version.update(rating_fields(*averages.get(key, (None, 0))))


def require_arrangement(db, song_id, version_id):
    row = db.scalar(select(s.arrangements.c.id).where(s.arrangements.c.song_id == song_id, s.arrangements.c.id == version_id))
    if row is None:
        raise HTTPException(404, '乐谱版本不存在或已删除。')


def rating_target(db, song_id, version_id):
    if version_id is None:
        require_row(db, s.songs, song_id)
        return s.song_ratings, {'song_id': song_id}
    require_arrangement(db, song_id, version_id)
    return s.arrangement_ratings, {'song_id': song_id, 'arrangement_id': version_id}


def target_filters(table, fields):
    return [table.c[key] == value for key, value in fields.items()]


def rating_result(db, table, target, uid=None):
    filters = target_filters(table, target)
    own_rating = func.max(table.c.value).filter(table.c.uid == uid).label('my_rating')
    rating, count, mine = db.execute(rating_query(table).add_columns(own_rating).where(*filters)).one()
    return dict(rating_fields(rating, count), myRating=mine)


def create_router(identity):
    router = APIRouter(prefix='/api/account/content', tags=['曲库与社区'])

    def optional_identity(request: Request):
        return identity(request) if request.headers.get('authorization') else None

    def member(user=Depends(identity)):
        if user.get('firebase', {}).get('sign_in_provider') == 'anonymous':
            raise HTTPException(403, '请先登录账号再参与社区。')
        return user

    def author(user):
        return (user.get('name') or '音乐同学')[:100]

    def summary(db, rows, user):
        if not rows:
            return []
        ids = [row['id'] for row in rows]
        counts = dict(db.execute(select(s.comments.c.post_id, func.count()).where(s.comments.c.post_id.in_(ids)).group_by(s.comments.c.post_id)).all())
        likes = dict(db.execute(select(s.post_likes.c.target_id, func.count()).where(s.post_likes.c.target_id.in_(ids)).group_by(s.post_likes.c.target_id)).all())
        liked, saved = set(), set()
        if user:
            liked = set(db.scalars(select(s.post_likes.c.target_id).where(s.post_likes.c.uid == user['uid'], s.post_likes.c.target_id.in_(ids))))
            saved = set(db.scalars(select(s.bookmarks.c.target_id).where(s.bookmarks.c.uid == user['uid'], s.bookmarks.c.target_id.in_(ids))))
        return [{key: value for key, value in dict(row, excerpt=row['body'][:180],
            likes=likes.get(row['id'], 0), comments=counts.get(row['id'], 0),
            liked=row['id'] in liked, saved=row['id'] in saved,
            owned=bool(user and row['uid'] == user['uid'])).items() if key != 'uid'} for row in rows]

    @router.get('/catalog')
    def catalog(request: Request, user=Depends(optional_identity)):
        with request.app.state.engine.connect() as db:
            songs = [dict(row) for row in db.execute(select(s.songs).order_by(s.songs.c.position, s.songs.c.id)).mappings()]
            versions = public_versions(db, user=user)
            originals = dict(db.execute(select(s.original_artists.c.song_id, s.original_artists.c.name)).all())
            sources = {row['song_id']: public_source(row, originals.get(row['song_id'])) for row in db.execute(select(s.song_sources)).mappings()}
            attach_metrics(db, songs, versions)
        for song in songs:
            song.pop('search_text', None)
            if song['id'] in sources:
                song['source'] = sources[song['id']]
        return {'songs': songs, 'versions': versions}

    @router.get('/songs')
    def search_songs(request: Request, q: str = Query('', max_length=120),
                     type: str = Query('全部', max_length=30), sort: str = '综合推荐', published: bool = False,
                     limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0, le=100000)):
        query = select(s.songs)
        if published:
            query = query.where(s.songs.c.demo.is_(False))
        if normalize(q):
            query = query.where(s.songs.c.search_text.contains(normalize(q), autoescape=True))
        if type != '全部':
            query = query.where(select(s.arrangements.c.id).where(s.arrangements.c.song_id == s.songs.c.id,
                (s.arrangements.c.type == type) | (s.arrangements.c.instrument + '谱' == type)).exists())
        order = {'难度从低到高': s.songs.c.level.asc(), '难度从高到低': s.songs.c.level.desc(),
                 '最新上传': s.songs.c.position.desc(), '综合推荐': s.songs.c.position.asc(),
                 '最热门': total_practice().desc()}
        if sort not in order:
            raise HTTPException(422, '排序方式无效。')
        with request.app.state.engine.connect() as db:
            total = db.scalar(select(func.count()).select_from(query.subquery()))
            items = [dict(row) for row in db.execute(query.order_by(order[sort], s.songs.c.id).limit(limit).offset(offset)).mappings()]
            attach_metrics(db, items)
        for item in items:
            item.pop('search_text', None)
        return {'items': items, 'total': total, 'offset': offset, 'limit': limit, 'published': published}

    @router.get('/songs/{song_id}')
    def song_detail(song_id: str, request: Request, user=Depends(optional_identity)):
        with request.app.state.engine.connect() as db:
            song = require_row(db, s.songs, song_id)
            song.pop('search_text', None)
            versions = public_versions(db, song_id, user)
            attach_metrics(db, [song], versions)
            count = db.scalar(select(func.count()).select_from(s.posts).where(s.posts.c.song_id == song_id))
            source = db.execute(select(s.song_sources).where(s.song_sources.c.song_id == song_id)).mappings().first()
            original = db.scalar(select(s.original_artists.c.name).where(s.original_artists.c.song_id == song_id))
        if source:
            song['source'] = public_source(source, original)
        return {'song': song, 'versions': versions, 'discussionCount': count}

    @router.post('/songs/{song_id}/versions/{version_id}/practice')
    def record_practice(song_id: str, version_id: str, body: PracticeOpening, request: Request):
        target = {'song_id': song_id, 'arrangement_id': version_id}
        events, counts = s.practice_events, s.practice_counts
        with request.app.state.engine.begin() as db:
            require_arrangement(db, song_id, version_id)
            recorded = db.scalar(upsert(db, events).values(**target, event_id=body.event_id)
                .on_conflict_do_nothing().returning(events.c.event_id))
            if recorded:
                db.execute(upsert(db, counts).values(**target, count=1).on_conflict_do_update(
                    index_elements=[counts.c.song_id, counts.c.arrangement_id], set_={'count': counts.c.count + 1}))
            version_count = func.max(counts.c.count).filter(counts.c.arrangement_id == version_id)
            song_count, practice_count = db.execute(select(func.sum(counts.c.count), version_count)
                .where(counts.c.song_id == song_id)).one()
        return {'practiceCount': practice_count, 'totalPracticeCount': song_count}

    @router.get('/songs/{song_id}/rating')
    def read_rating(song_id: str, request: Request, version_id: str | None = None, user=Depends(optional_identity)):
        uid = user['uid'] if user and user.get('firebase', {}).get('sign_in_provider') != 'anonymous' else None
        with request.app.state.engine.connect() as db:
            table, target = rating_target(db, song_id, version_id)
            return rating_result(db, table, target, uid)

    @router.put('/songs/{song_id}/rating')
    def write_rating(song_id: str, body: RatingWrite, request: Request, version_id: str | None = None, user=Depends(member)):
        with request.app.state.engine.begin() as db:
            table, target = rating_target(db, song_id, version_id)
            voter = dict(target, uid=user['uid'])
            if body.value is None:
                db.execute(table.delete().where(*target_filters(table, voter)))
            else:
                db.execute(upsert(db, table).values(**voter, value=body.value).on_conflict_do_update(
                    index_elements=list(table.primary_key.columns), set_={'value': body.value}))
            return rating_result(db, table, target, user['uid'])

    @router.post('/workbench/publish', status_code=201)
    def publish_workbench(body: WorkbenchPublish, request: Request, response: Response, user=Depends(member)):
        """A reviewed workbench tab joins the public catalogue; the same video reuses its song entry.
        An uploaded file reuses the song published from the same file, else a song with the same title and artist.
        Each version is published once: a repeat answers with the first record and keeps its publisher."""
        version = body.version.id if body.version else version_id(body.score.model_dump())
        upload = body.source.platform == 'upload'
        song_id = ('up-' if upload else 'yt-')+body.source.video_id
        arrangement_id = 'ws-'+uuid4().hex[:12]
        created = now()
        meta, source = body.song, body.source
        instrument, kind, sheet, words = KINDS[body.score.format]
        song_tags = [OFFICIAL_AI_TAG, *[tag for tag in meta.tags if tag != OFFICIAL_AI_TAG]][:8]
        with request.app.state.engine.begin() as db:
            # A sign-in without a name in its token still has the name of its profile.
            name = publisher_name(user['uid'], user.get('name') or publisher_profiles(db, {user['uid']}).get(user['uid'], ('', ''))[0])
            if upload and db.scalar(select(s.songs.c.id).where(s.songs.c.id == song_id)) is None:
                wanted = (normalize(meta.title), normalize(meta.artist))
                song_id = next((row.id for row in db.execute(select(s.songs.c.id, s.songs.c.title, s.songs.c.artist))
                                if (normalize(row.title), normalize(row.artist)) == wanted), song_id)
            position = (db.scalar(select(func.max(s.songs.c.position))) or 0)+1
            # Two first publishes of one song meet here: the second waits for the first, then joins its song.
            created_song = db.execute(upsert(db, s.songs).values(
                id=song_id, title=meta.title, artist=meta.artist, instrument=instrument, level=body.arrangement.level,
                key=body.arrangement.key, bpm=round(body.score.bpm), cover=cover_path(song_id) if upload else source.thumbnail, date=None, badge=OFFICIAL_AI_TAG,
                color='purple', style=meta.style, language=meta.language, tags=song_tags, types=[kind],
                home=False, demo=False, position=position,
                search_text=normalize(' '.join([meta.title, meta.artist, meta.original_artist, instrument, meta.lyricist, meta.composer, source.channel,
                                                name, *song_tags, words]))).on_conflict_do_nothing().returning(s.songs.c.id)).first() is not None
            existing = db.execute(select(s.songs.c.id, s.songs.c.search_text, s.songs.c.tags, s.songs.c.types).where(s.songs.c.id == song_id).with_for_update()).first()
            if not created_song:
                # The song row is locked, so nobody else can publish this version before the check is acted on.
                _, published = publication_list(db, source.platform, source.video_id, user)
                same = next((item for item in published if item['version_id'] == version), None)
                if same:
                    response.status_code = 200
                    return {'song_id': same['song_id'], 'arrangement_id': same['id'], 'created_song': False, 'duplicate': True,
                            'version_id': version, 'publisherName': same.get('publisherName', same['author']), 'owned': same['owned']}
            else:
                if upload:
                    db.execute(s.song_covers.insert().values(song_id=song_id, content_type='image/jpeg', body=body._cover_bytes, created_at=created))
                db.execute(s.song_sources.insert().values(
                    song_id=song_id, platform=source.platform, video_id=source.video_id,
                    source_url='' if upload else 'https://www.youtube.com/watch?v='+source.video_id, video_title=source.video_title,
                    channel=source.channel, channel_url=source.channel_url, duration_seconds=source.duration,
                    upload_date=source.upload_date, thumbnail=source.thumbnail, lyricist=meta.lyricist,
                    composer=meta.composer, published_by=user['uid'], published_by_name=name, created_at=created))
                if meta.original_artist and normalize(meta.original_artist) != normalize(meta.artist):
                    db.execute(s.original_artists.insert().values(song_id=song_id, name=meta.original_artist))
            if not created_song:
                updates = {}
                existing_tags = list(existing.tags or [])
                if OFFICIAL_AI_TAG not in existing_tags:
                    updates['tags'] = [OFFICIAL_AI_TAG, *existing_tags][:8]
                if kind not in (existing.types or []):
                    updates['types'] = [*(existing.types or []), kind]
                next_search = existing.search_text or ''
                for extra in (name, OFFICIAL_AI_TAG, *((instrument, *words.split()) if 'types' in updates else ())):
                    if normalize(extra) not in next_search:
                        next_search += normalize(' ' + extra)
                if next_search != (existing.search_text or ''):
                    updates['search_text'] = next_search
                if updates:
                    db.execute(s.songs.update().where(s.songs.c.id == song_id).values(**updates))
            db.execute(s.arrangements.insert().values(
                song_id=song_id, id=arrangement_id, performanceId='original', author=name, avatar='acous',
                instrument=instrument, type=kind, key=body.arrangement.key, subtitle=body.arrangement.subtitle,
                badge=OFFICIAL_AI_TAG, description=system_details(body.arrangement.subtitle, body.score.format),
                sheet=sheet, level=body.arrangement.level, certified=False, authorLevel=None, demo=False,
                created_at=created))
            db.execute(s.scores.insert().values(
                song_id=song_id, arrangement_id=arrangement_id, format=body.score.format,
                body=body.score.model_dump(), transcription_model=body.models.transcription,
                arrangement_model=body.models.arrangement, uid=user['uid'], created_at=created))
            db.execute(s.publications.insert().values(
                platform=source.platform, source_id=source.video_id, version_id=version, song_id=song_id,
                arrangement_id=arrangement_id, label=body.version.label if body.version else '', created_at=created))
        return {'song_id': song_id, 'arrangement_id': arrangement_id, 'created_song': created_song, 'duplicate': False,
                'version_id': version, 'publisherName': name, 'owned': True}

    @router.get('/workbench/publications')
    def workbench_publications(request: Request, video_id: str = Query(pattern=rf'^(?:[A-Za-z0-9_-]{{11}}|{UPLOAD_ID})$'),
                               platform: Literal['youtube', 'upload'] = 'youtube', user=Depends(optional_identity)):
        """Which versions of one source are public. Workbench status marks come from here and nowhere else."""
        with request.app.state.engine.connect() as db:
            song_id, versions = publication_list(db, platform, video_id, user)
            song = require_row(db, s.songs, song_id) if song_id else None
        if song:
            song.pop('search_text', None)
        return {'song': song, 'versions': versions}

    @router.get('/covers/{song_id}.jpg')
    def read_cover(song_id: str, request: Request):
        with request.app.state.engine.connect() as db:
            row = db.execute(select(s.song_covers).where(s.song_covers.c.song_id == song_id)).mappings().first()
        if row is None:
            raise HTTPException(404, '没有这张封面。')
        return Response(row['body'], media_type=row['content_type'], headers={'Cache-Control': 'public, max-age=86400'})

    @router.get('/scores/{song_id}/{arrangement_id}')
    def read_score(song_id: str, arrangement_id: str, request: Request):
        with request.app.state.engine.connect() as db:
            row = db.execute(select(s.scores).where(s.scores.c.song_id == song_id, s.scores.c.arrangement_id == arrangement_id)).mappings().first()
        if row is None:
            raise HTTPException(404, '这个版本没有可显示的谱面。')
        return {key: value for key, value in dict(row).items() if key != 'uid'}

    @router.get('/posts')
    def list_posts(request: Request, song_id: str | None = None, category: str | None = None,
                   q: str = Query('', max_length=120), limit: int = Query(20, ge=1, le=100),
                   offset: int = Query(0, ge=0, le=100000), user=Depends(optional_identity)):
        query = select(s.posts)
        if song_id:
            query = query.where(s.posts.c.song_id == song_id)
        if category:
            query = query.where(s.posts.c.category == category)
        if q.strip():
            query = query.where(s.posts.c.title.contains(q.strip(), autoescape=True) | s.posts.c.body.contains(q.strip(), autoescape=True))
        with request.app.state.engine.connect() as db:
            total = db.scalar(select(func.count()).select_from(query.subquery()))
            rows = db.execute(query.order_by(s.posts.c.created_at.desc(), s.posts.c.id.desc()).limit(limit).offset(offset)).mappings().all()
            return {'items': summary(db, rows, user), 'total': total, 'offset': offset, 'limit': limit}

    @router.post('/posts', status_code=201)
    def publish(body: PostWrite, request: Request, user=Depends(member)):
        row = dict(body.model_dump(), id=uuid4().hex, uid=user['uid'], author=author(user), created_at=now(), updated_at=now())
        with request.app.state.engine.begin() as db:
            if body.song_id:
                require_row(db, s.songs, body.song_id)
            db.execute(s.posts.insert().values(**row))
            return summary(db, [row], user)[0]

    @router.get('/posts/{post_id}')
    def get_post(post_id: str, request: Request, user=Depends(optional_identity)):
        with request.app.state.engine.connect() as db:
            return summary(db, [require_row(db, s.posts, post_id)], user)[0]

    @router.delete('/posts/{post_id}')
    def delete_post(post_id: str, request: Request, user=Depends(member)):
        with request.app.state.engine.begin() as db:
            require_owner(require_row(db, s.posts, post_id, lock=True), user)
            db.execute(s.posts.delete().where(s.posts.c.id == post_id))
        return {'deleted': True}

    @router.get('/posts/{post_id}/comments')
    def list_comments(post_id: str, request: Request, limit: int = Query(50, ge=1, le=100),
                      offset: int = Query(0, ge=0, le=100000), user=Depends(optional_identity)):
        with request.app.state.engine.connect() as db:
            require_row(db, s.posts, post_id)
            query = select(s.comments).where(s.comments.c.post_id == post_id)
            total = db.scalar(select(func.count()).select_from(query.subquery()))
            rows = db.execute(query.order_by(s.comments.c.created_at, s.comments.c.id).limit(limit).offset(offset)).mappings().all()
            ids = [r['id'] for r in rows]
            likes = dict(db.execute(select(s.comment_likes.c.target_id, func.count()).where(s.comment_likes.c.target_id.in_(ids)).group_by(s.comment_likes.c.target_id)).all())
            liked = set(db.scalars(select(s.comment_likes.c.target_id).where(s.comment_likes.c.uid == user['uid'], s.comment_likes.c.target_id.in_(ids)))) if user else set()
            parents = {r['id']: r['author'] for r in db.execute(
                select(s.comments.c.id, s.comments.c.author).where(
                    s.comments.c.id.in_([r['parent_id'] for r in rows if r['parent_id']]))).mappings()}
            items = [{k: v for k, v in dict(row, likes=likes.get(row['id'], 0), liked=row['id'] in liked,
                owned=bool(user and row['uid'] == user['uid']), to=parents.get(row['parent_id'], '')).items() if k != 'uid'} for row in rows]
        return {'items': items, 'total': total, 'offset': offset, 'limit': limit}

    @router.post('/posts/{post_id}/comments', status_code=201)
    def reply(post_id: str, body: CommentWrite, request: Request, user=Depends(member)):
        with request.app.state.engine.begin() as db:
            require_row(db, s.posts, post_id, lock=True)
            if body.parent_id:
                parent = require_row(db, s.comments, body.parent_id, lock=True)
                if parent['post_id'] != post_id:
                    raise HTTPException(422, '引用的回复不属于当前帖子。')
            row = dict(id=uuid4().hex, post_id=post_id, uid=user['uid'], author=author(user),
                text=body.text, parent_id=body.parent_id, created_at=now())
            db.execute(s.comments.insert().values(**row))
        return {'id': row['id']}

    @router.delete('/comments/{comment_id}')
    def delete_comment(comment_id: str, request: Request, user=Depends(member)):
        with request.app.state.engine.begin() as db:
            require_owner(require_row(db, s.comments, comment_id, lock=True), user)
            db.execute(s.comments.delete().where(s.comments.c.id == comment_id))
        return {'deleted': True}

    def toggle(db, table, target, target_id, user, active):
        require_row(db, target, target_id, lock=True)
        if active:
            insert_once(db, table, {'uid': user['uid'], 'target_id': target_id})
        else:
            db.execute(table.delete().where(table.c.uid == user['uid'], table.c.target_id == target_id))
        count = db.scalar(select(func.count()).select_from(table).where(table.c.target_id == target_id))
        return {'active': active, 'count': count}

    @router.put('/posts/{post_id}/like')
    def like_post(post_id: str, body: Toggle, request: Request, user=Depends(member)):
        with request.app.state.engine.begin() as db:
            return toggle(db, s.post_likes, s.posts, post_id, user, body.active)

    @router.put('/comments/{comment_id}/like')
    def like_comment(comment_id: str, body: Toggle, request: Request, user=Depends(member)):
        with request.app.state.engine.begin() as db:
            return toggle(db, s.comment_likes, s.comments, comment_id, user, body.active)

    @router.put('/posts/{post_id}/bookmark')
    def bookmark(post_id: str, body: Toggle, request: Request, user=Depends(member)):
        with request.app.state.engine.begin() as db:
            return toggle(db, s.bookmarks, s.posts, post_id, user, body.active)

    return router
