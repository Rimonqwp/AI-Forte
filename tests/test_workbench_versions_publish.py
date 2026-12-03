"""One record per published version: identity, independent credits, retries, races and older records."""
import copy
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select

from sql_service import content_schema as s
from sql_service.content import create_router, seed_catalog
from sql_service.score_identity import version_id
from tests.test_content_api import ALICE, BASE, BOB, GUEST, client, content_database  # noqa: F401  (fixtures)
from tests.test_workbench_content import VIDEO, payload, score


def other_score():
    changed = score()
    changed['events'] = changed['events'][:3]
    return changed


def body(tab=None, label='吉他 · 指弹', **changes):
    tab = tab or score()
    return payload(score=tab, version={'id': version_id(tab), 'label': label}, **changes)


def publications(client, headers=None, video=VIDEO):
    response = client.get(BASE+'/workbench/publications', params={'video_id': video}, headers=headers or {})
    assert response.status_code == 200, response.text
    return response.json()


def test_identity_ignores_what_is_not_on_the_page():
    tab = score()
    same = copy.deepcopy(tab)
    same.update(bpm=128.0, t0=3.0, title='x', lyrics=['a'])
    same['events'].reverse()
    for item in same['events']:
        item.update(source='other', strum=None, manual=True)
    assert version_id(same) == version_id(tab) and version_id(tab).startswith('guitar-')
    for change in ({'capo': 2}, {'chords': ['Bb', 'C']}, {'events': tab['events'][:3]}):
        assert version_id({**tab, **change}) != version_id(tab)
    piano = {'format': 'piano-score-v1', 'mode': 'solo', 'level_id': 'easy', 'bars': 1, 'bpm': 90, 'fifths': 0, 'chords': ['C'],
             'notes': [{'step': 0, 'steps': 4, 'pitch': 60, 'hand': 'R', 'role': 'melody', 'velocity': 80}]}
    assert len({version_id(piano), version_id({**piano, 'level_id': 'hard'}), version_id({**piano, 'mode': 'original'})}) == 3


def test_each_version_keeps_its_own_publisher_in_one_song(client):
    assert publications(client) == {'song': None, 'versions': []}
    first = client.post(BASE+'/workbench/publish', headers=BOB, json=body())
    assert first.status_code == 201 and first.json()['duplicate'] is False
    only = publications(client)['versions']
    assert [(v['publisherName'], v['version_id'], v['label']) for v in only] == [('阿泽', version_id(score()), '吉他 · 指弹')]
    second = client.post(BASE+'/workbench/publish', headers=ALICE, json=body(other_score(), '吉他 · 弹唱'))
    assert second.status_code == 201 and second.json()['song_id'] == first.json()['song_id']
    seen = publications(client, ALICE)
    assert seen['song']['id'] == 'yt-'+VIDEO and 'search_text' not in seen['song']
    credits = {v['version_id']: (v['publisherName'], v['owned']) for v in seen['versions']}
    assert credits == {version_id(score()): ('阿泽', False), version_id(other_score()): ('小雨', True)}
    assert all('uid' not in v and 'publisher_uid' not in v for v in seen['versions'])


def test_a_repeat_keeps_the_first_record_and_publisher(client, content_database):
    first = client.post(BASE+'/workbench/publish', headers=BOB, json=body()).json()
    again = client.post(BASE+'/workbench/publish', headers=ALICE, json=body())
    assert again.status_code == 200
    assert again.json() == {**first, 'created_song': False, 'duplicate': True, 'owned': False}
    edited = copy.deepcopy(score())
    edited['events'] = edited['events'][1:]
    mine = client.post(BASE+'/workbench/publish', headers=ALICE, json=payload(
        score=edited, version={'id': version_id(score()), 'edited': True}))
    assert mine.status_code == 200 and mine.json()['arrangement_id'] == first['arrangement_id']
    plain = client.post(BASE+'/workbench/publish', headers=ALICE, json=payload())
    assert plain.json()['duplicate'] is True
    with content_database.connect() as db:
        assert db.scalar(select(func.count()).select_from(s.publications)) == 1
        assert db.scalar(select(func.count()).select_from(s.scores)) == 1


def test_the_score_must_be_the_version_it_claims(client):
    wrong = body()
    wrong['version']['id'] = version_id(other_score())
    assert client.post(BASE+'/workbench/publish', headers=ALICE, json=wrong).status_code == 422
    for bad in ('piano-'+'0'*32, 'guitar-xyz'):
        wrong['version'] = {'id': bad, 'edited': True}
        assert client.post(BASE+'/workbench/publish', headers=ALICE, json=wrong).status_code == 422
    assert client.post(BASE+'/workbench/publish', headers=GUEST, json=body()).status_code == 403
    assert client.post(BASE+'/workbench/publish', json=body()).status_code == 401
    assert publications(client)['song'] is None
    assert client.get(BASE+'/workbench/publications', params={'video_id': 'x'}).status_code == 422


def test_older_records_are_confirmed_by_content_only(client, content_database):
    old = client.post(BASE+'/workbench/publish', headers=BOB, json=payload()).json()
    with content_database.begin() as db:
        db.execute(s.publications.delete())
    confirmed = publications(client)['versions']
    assert [(v['id'], v['version_id'], v['publisherName']) for v in confirmed] == [(old['arrangement_id'], version_id(score()), '阿泽')]
    again = client.post(BASE+'/workbench/publish', headers=ALICE, json=body())
    assert again.json()['duplicate'] is True and again.json()['publisherName'] == '阿泽'
    assert client.post(BASE+'/workbench/publish', headers=ALICE, json=body(other_score())).status_code == 201


def test_deleting_a_score_lets_it_be_published_again(client, content_database):
    first = client.post(BASE+'/workbench/publish', headers=BOB, json=body()).json()
    with content_database.begin() as db:
        db.execute(s.arrangements.delete().where(s.arrangements.c.id == first['arrangement_id']))
    again = client.post(BASE+'/workbench/publish', headers=ALICE, json=body())
    assert again.status_code == 201 and again.json()['publisherName'] == '小雨'


@pytest.mark.parametrize('same', [True, False])
def test_simultaneous_publishes(tmp_path, same):
    engine = create_engine(f'sqlite:///{tmp_path/"c.sqlite3"}', connect_args={'check_same_thread': False, 'timeout': 30})

    @event.listens_for(engine, 'connect')
    def foreign_keys(connection, _):
        connection.execute('PRAGMA foreign_keys=ON')

    s.metadata.create_all(engine)
    seed_catalog(engine)

    def who(request: Request):
        uid = request.headers['authorization'].split()[1]
        return {'uid': uid, 'name': uid, 'firebase': {'sign_in_provider': 'password'}}

    app = FastAPI()
    app.state.engine = engine
    app.include_router(create_router(who))
    client = TestClient(app)

    def send(n):
        tab = score() if same else {**score(), 'capo': 3, 'chords': ['Bb', f'F{n}']}
        return client.post(BASE+'/workbench/publish', headers={'Authorization': f'Bearer user{n}'}, json=body(tab))

    with ThreadPoolExecutor(8) as pool:
        replies = list(pool.map(send, range(8)))
    codes = sorted(r.status_code for r in replies)
    assert codes == ([200]*7+[201] if same else [201]*8), [r.text for r in replies]
    with engine.connect() as db:
        assert db.scalar(select(func.count()).select_from(s.songs).where(s.songs.c.id == 'yt-'+VIDEO)) == 1
        assert db.scalar(select(func.count()).select_from(s.scores)) == (1 if same else 8)
    winner = next(r.json() for r in replies if r.status_code == 201)
    if same:
        assert {r.json()['publisherName'] for r in replies} == {winner['publisherName']}
    engine.dispose()
