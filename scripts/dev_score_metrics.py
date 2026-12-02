"""Serve local score metrics while reading the published catalogue through the normal API."""
import argparse
import sys
from pathlib import Path
from urllib.parse import quote

import httpx
import uvicorn
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.id_token import verify_firebase_token
from sqlalchemy import create_engine, event, select

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sql_service import content_schema as schema  # noqa: E402
from sql_service.content import attach_metrics, create_router, insert_once, normalize  # noqa: E402
from workbench.song_titles import confirm_title  # noqa: E402

PREFIX = '/api/account/content'
SONGS = PREFIX + '/songs'
UPSTREAM = 'https://puyadao.top'
PROJECT = 'puyadao-75dd0'
DATABASE = ROOT / '.runtime' / 'dev-score-metrics.sqlite3'


def read_upstream(request, path, params=None):
    headers = {key: request.headers[key] for key in ('authorization',) if key in request.headers}
    try:
        response = httpx.get(UPSTREAM + path, params=params, headers=headers, timeout=10)
    except httpx.RequestError as error:
        raise HTTPException(502, '暂时无法连接曲库。') from error
    try:
        data = response.json()
    except ValueError as error:
        raise HTTPException(502, '曲库返回了无法读取的数据。') from error
    if not response.is_success:
        raise HTTPException(response.status_code, data.get('detail', '暂时无法读取曲库。'))
    return data


def identity(request: Request):
    scheme, _, token = request.headers.get('authorization', '').partition(' ')
    if scheme.lower() != 'bearer' or not token:
        raise HTTPException(401, '需要登录身份。')
    try:
        identity = verify_firebase_token(token, GoogleRequest(), audience=PROJECT)
        if identity.get('iss') != f'https://securetoken.google.com/{PROJECT}' or not identity.get('sub'):
            raise ValueError('invalid identity')
    except (ValueError, GoogleAuthError) as error:
        raise HTTPException(401, '登录身份已失效。') from error
    return dict(identity, uid=identity['sub'])


def ensure_target(song_id: str, request: Request, version_id: str | None = None):
    engine = request.app.state.engine
    if version_id is None:
        target = select(schema.songs.c.id).where(schema.songs.c.id == song_id)
    else:
        table = schema.arrangements
        target = select(table.c.id).where(table.c.song_id == song_id, table.c.id == version_id)
    with engine.connect() as db:
        if db.scalar(target) is not None:
            return
    detail = read_upstream(request, f'{SONGS}/{quote(song_id, safe="")}')
    song = detail['song']
    added_song = {col.name: song[col.name] for col in schema.songs.columns if col.name in song}
    added_song['search_text'] = normalize(song['title'])
    with engine.begin() as db:
        insert_once(db, schema.songs, added_song)
        for version in detail['versions']:
            insert_once(db, schema.arrangements, {col.name: version[col.name] for col in schema.arrangements.columns if col.name in version})


def make_app(database=DATABASE):
    database.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f'sqlite:///{database}')

    @event.listens_for(engine, 'connect')
    def foreign_keys(connection, _):
        connection.execute('PRAGMA foreign_keys=ON')

    schema.metadata.create_all(engine, tables=[schema.songs, schema.arrangements, schema.practice_events,
                                               schema.practice_counts, schema.song_ratings, schema.arrangement_ratings])
    app = FastAPI(title='谱芽岛本机曲谱统计')
    app.state.engine = engine
    activity = APIRouter()
    paths = {SONGS + '/{song_id}/rating', SONGS + '/{song_id}/versions/{version_id}/practice'}
    activity.routes.extend(route for route in create_router(identity).routes if route.path in paths)
    app.include_router(activity, dependencies=[Depends(ensure_target)])

    @app.get('/health')
    def health():
        with engine.connect() as db:
            db.scalar(select(schema.practice_counts.c.count).limit(1))
        return {'ok': True}

    @app.get(PREFIX + '/catalog')
    @app.get(SONGS)
    @app.get(SONGS + '/{song_id}')
    def catalogue(request: Request):
        song_id = request.path_params.get('song_id')
        path = f'{SONGS}/{quote(song_id, safe="")}' if song_id else request.url.path
        data = read_upstream(request, path, request.query_params.multi_items())
        songs = [data['song']] if song_id else data.get('songs', data.get('items', []))
        for song in songs:
            source = song.get('source') or {}
            title = song['title']
            if source.get('platform') == 'youtube' and title in source.get('video_title', ''):
                song['title'] = confirm_title(title, song['artist'])
        with engine.connect() as db:
            attach_metrics(db, songs, data.get('versions'))
        return JSONResponse(data, headers={'Cache-Control': 'private, no-store'})

    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8029)
    parser.add_argument('--database', type=Path, default=DATABASE)
    args = parser.parse_args()
    uvicorn.run(make_app(args.database.expanduser()), host='127.0.0.1', port=args.port)
