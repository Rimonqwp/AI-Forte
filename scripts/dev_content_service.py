"""Local catalogue service for trying workbench publishing without touching the real database.

Never deployed: it uses SQLite and treats every request as one signed-in test member, or as the member named by
a "Bearer dev-<name>" token, so publishing from several accounts can be tried.
Run: python scripts/dev_content_service.py [PORT]   then start Vite with
     PUYADAO_CONTENT_PROXY=http://127.0.0.1:8020
DEV_CONTENT_DATABASE names another SQLite file.
"""
import os
import sys
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from sqlalchemy import create_engine, event

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sql_service import content_schema  # noqa: E402
from sql_service.content import create_router, seed_catalog  # noqa: E402

DATABASE = Path(os.environ.get('DEV_CONTENT_DATABASE') or ROOT/'.runtime'/'dev-content.sqlite3')


def tester(request: Request):
    name = request.headers.get('authorization', '').removeprefix('Bearer ')
    if name.startswith('dev-') and len(name) < 40:
        return {'uid': name, 'name': name.removeprefix('dev-'), 'firebase': {'sign_in_provider': 'password'}}
    return {'uid': 'local-tester', 'name': '本机测试', 'firebase': {'sign_in_provider': 'password'}}


def make_app():
    DATABASE.parent.mkdir(exist_ok=True)
    engine = create_engine(f'sqlite:///{DATABASE}', connect_args={'check_same_thread': False})

    @event.listens_for(engine, 'connect')
    def foreign_keys(connection, _):
        connection.execute('PRAGMA foreign_keys=ON')

    content_schema.metadata.create_all(engine)
    seed_catalog(engine)
    app = FastAPI(title='谱芽岛本机曲库（测试）')
    app.state.engine = engine
    app.include_router(create_router(tester))
    return app


if __name__ == '__main__':
    uvicorn.run(make_app(), host='127.0.0.1', port=int(sys.argv[1]) if len(sys.argv) > 1 else 8020)
