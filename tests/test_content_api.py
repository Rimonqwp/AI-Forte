"""Real SQL/HTTP checks for catalog, identity, ownership and community persistence."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.pool import StaticPool

from sql_service import content_schema as s
from sql_service.content import seed_catalog
from sql_service.main import app


@pytest.fixture(params=['sqlite', 'postgresql'])
def content_database(request):
    if request.param == 'postgresql':
        engine = request.getfixturevalue('relational_database')
        s.metadata.create_all(engine)
    else:
        engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})

        @event.listens_for(engine, 'connect')
        def foreign_keys(connection, _):
            connection.execute('PRAGMA foreign_keys=ON')

        s.metadata.create_all(engine)
    seed_catalog(engine)
    yield engine
    if request.param == 'sqlite':
        engine.dispose()


@pytest.fixture
def client(content_database, monkeypatch):
    from sql_service.main import auth
    users = {
        'alice': {'uid': 'alice', 'name': '小雨', 'firebase': {'sign_in_provider': 'google.com'}},
        'bob': {'uid': 'bob', 'name': '阿泽', 'firebase': {'sign_in_provider': 'password'}},
        'guest': {'uid': 'guest', 'firebase': {'sign_in_provider': 'anonymous'}},
    }

    def verify(token, **_):
        if token not in users:
            raise ValueError('invalid token')
        return users[token]

    monkeypatch.setattr(auth, 'verify_id_token', verify)
    app.state.engine = content_database
    yield TestClient(app)


BASE = '/api/account/content'
ALICE = {'Authorization': 'Bearer alice'}
BOB = {'Authorization': 'Bearer bob'}
GUEST = {'Authorization': 'Bearer guest'}


def publish(client, **changes):
    response = client.post(BASE + '/posts', headers=ALICE, json={
        'title': '晴天和弦怎样练习', 'body': '每天慢练十五分钟，大家有什么练习建议？',
        'song_id': 'sunny', 'category': '练习方法', **changes})
    assert response.status_code == 201, response.text
    return response.json()['id']


def test_catalog_search_filter_and_idempotent_seed(client, content_database):
    data = client.get(BASE + '/catalog').json()
    assert len(data['songs']) == 13
    assert len(data['versions']) == 104
    assert all(v['demo'] for v in data['versions'])
    assert client.get(BASE + '/songs', params={'q': ' 周 杰 伦 '}).json()['total'] == 10
    assert client.get(BASE + '/songs', params={'q': '晴天'}).json()['items'][0]['id'] == 'sunny'
    assert client.get(BASE + '/songs', params={'q': '%'}).json()['total'] == 0
    page = client.get(BASE + '/songs', params={'type': '吉他谱', 'limit': 2, 'offset': 1}).json()
    assert page['total'] == 13 and len(page['items']) == 2
    assert client.get(BASE + '/songs', params={'sort': 'bogus'}).status_code == 422
    assert client.get(BASE + '/songs/missing').status_code == 404
    assert len(client.get(BASE + '/songs/sunny').json()['versions']) == 8
    with content_database.begin() as db:
        db.execute(s.songs.update().where(s.songs.c.id == 'sunny').values(title='保留人工修改'))
    seed_catalog(content_database)
    assert client.get(BASE + '/songs/sunny').json()['song']['title'] == '保留人工修改'


def test_login_validation_and_unknown_targets(client):
    payload = {'title': '有效的讨论标题', 'body': '这里是一段超过十个字的讨论内容。', 'category': '练习方法'}
    assert client.post(BASE + '/posts', json=payload).status_code == 401
    assert client.post(BASE + '/posts', headers=GUEST, json=payload).status_code == 403
    assert client.post(BASE + '/posts', headers=ALICE, json={**payload, 'uid': 'bob'}).status_code == 422
    assert client.post(BASE + '/posts', headers=ALICE, json={**payload, 'title': '     '}).status_code == 422
    assert client.post(BASE + '/posts', headers=ALICE, json={**payload, 'category': 'unknown'}).status_code == 422
    assert client.post(BASE + '/posts', headers=ALICE, json={**payload, 'song_id': 'missing'}).status_code == 404
    assert client.get(BASE + '/posts', headers={'Authorization': 'Bearer bad'}).status_code == 401


def test_post_reply_quote_reactions_ownership_and_cascades(client, content_database):
    post_id = publish(client)
    other_id = publish(client, song_id='rice')
    path = BASE + '/posts/' + post_id
    assert client.get(BASE + '/posts', params={'song_id': 'sunny'}).json()['total'] == 1
    assert client.get(path).json()['author'] == '小雨'
    assert 'uid' not in client.get(path).json()
    first = client.post(path + '/comments', headers=ALICE, json={'text': '先从慢速开始'}).json()['id']
    child = client.post(path + '/comments', headers=BOB, json={'text': '谢谢你的建议', 'parent_id': first}).json()['id']
    assert client.post(BASE + '/posts/' + other_id + '/comments', headers=ALICE,
                       json={'text': '跨帖子引用', 'parent_id': first}).status_code == 422
    assert client.post(path + '/comments', headers=ALICE, json={'text': '   '}).status_code == 422
    for _ in range(2):
        assert client.put(path + '/like', headers=BOB, json={'active': True}).json() == {'active': True, 'count': 1}
        assert client.put(path + '/bookmark', headers=BOB, json={'active': True}).status_code == 200
    assert client.get(path, headers=BOB).json()['liked'] is True
    assert client.get(path, headers=ALICE).json()['liked'] is False
    assert client.get(path, headers=BOB).json()['saved'] is True
    assert client.get(path).json()['comments'] == 2
    replies = client.get(path + '/comments', headers=ALICE, params={'limit': 1, 'offset': 1}).json()
    assert replies['total'] == 2 and replies['items'][0]['to'] == '小雨'
    assert client.delete(path, headers=BOB).status_code == 403
    assert client.delete(BASE + '/comments/' + first, headers=BOB).status_code == 403
    assert client.put(BASE + '/comments/' + first + '/like', headers=BOB, json={'active': True}).json()['count'] == 1
    assert client.delete(BASE + '/comments/' + first, headers=ALICE).status_code == 200
    assert client.get(path + '/comments').json()['items'][0]['parent_id'] is None
    assert client.delete(path, headers=ALICE).status_code == 200
    assert client.get(path).status_code == 404
    with content_database.connect() as db:
        for table in (s.comments, s.post_likes, s.comment_likes, s.bookmarks):
            assert db.scalar(select(func.count()).select_from(table)) == 0


def test_workbench_publish_accepts_workbench_scores(client):
    """Strummed chords, hand-corrected high frets and the generated version subtitle all pass validation."""
    from sql_service.content import WorkbenchPublish
    note = {'step': 0, 'string': 1, 'fret': 0, 'pitch': 66, 'role': 'melody', 'steps': 4, 'source': None, 'tech': None, 'vibrato': False}
    body = {
        'song': {'title': '至少還有你', 'artist': '林憶蓮', 'lyricist': '林夕', 'composer': 'Davy Chan', 'language': '华语', 'style': '流行', 'tags': ['指弹']},
        'source': {'video_id': 'pQlAWZLOpgo', 'video_title': '至少還有你', 'channel': 'Timeless Music', 'channel_url': '',
                   'duration': 279, 'upload_date': '2015-11-17', 'thumbnail': 'https://i.ytimg.com/vi/pQlAWZLOpgo/hqdefault.jpg'},
        'arrangement': {'subtitle': 'Dettato · 分离精修（高精度） 指弹版（Gemini 4 Carbon加花）', 'description': '', 'level': 4, 'key': 'E'},
        'score': {'format': 'guitar-tab-v1', 'capo': 2, 'bpm': 60, 'step_seconds': 0.25, 't0': 0, 'bars': 2, 'chords': ['E', 'A'],
                  'beats': [0, 1], 'lyrics': [], 'events': [
                      note,
                      dict(note, step=16, string=2, fret=0, pitch=61, strum='down', strum_order=1, strum_steps=0.12),
                      dict(note, step=20, fret=17, pitch=83, manual=True)]},
        'models': {'transcription': 'dettato', 'arrangement': 'gemini'},
    }
    parsed = WorkbenchPublish.model_validate(body)
    assert parsed.score.events[1].strum == 'down' and parsed.score.events[2].manual
    response = client.post(BASE + '/workbench/publish', headers=ALICE, json=body)
    assert response.status_code == 201, response.text
    song_id = response.json()['song_id']
    version = client.get(BASE + f'/songs/{song_id}', headers=BOB).json()['versions'][0]
    assert version['publisherName'] == '小雨' and not version['owned']
    assert not ({'uid', 'publisher_uid'} & version.keys())


def test_practice_openings_share_real_totals_and_deduplicate_retries(client, content_database):
    from concurrent.futures import ThreadPoolExecutor

    first = BASE + '/songs/sunny/versions/piano-easy/practice'
    second = BASE + '/songs/sunny/versions/guitar-sing/practice'
    event_id = 'a' * 32
    assert client.get(BASE + '/songs/sunny').json()['song']['totalPracticeCount'] == 0
    assert client.post(first, json={'event_id': event_id}).json() == {'practiceCount': 1, 'totalPracticeCount': 1}
    assert client.post(first, headers=GUEST, json={'event_id': event_id}).json()['practiceCount'] == 1
    assert client.post(first, headers=ALICE, json={'event_id': 'b' * 32}).json()['practiceCount'] == 2
    assert client.post(second, json={'event_id': 'c' * 32}).json() == {'practiceCount': 1, 'totalPracticeCount': 3}
    assert client.post(second.replace('guitar-sing', 'missing'), json={'event_id': event_id}).status_code == 404
    assert client.post(first, json={'event_id': 'bad'}).status_code == 422

    count = 3
    if content_database.dialect.name == 'postgresql':
        ids = ['d' * 32, 'd' * 32, 'e' * 32, 'f' * 32]
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(lambda id: client.post(first, json={'event_id': id}), ids))
        assert all(response.status_code == 200 for response in responses)
        count += 3
    catalog = client.get(BASE + '/catalog').json()
    assert next(song for song in catalog['songs'] if song['id'] == 'sunny')['totalPracticeCount'] == count
    assert next(version for version in catalog['versions'] if version['song_id'] == 'sunny' and version['id'] == 'piano-easy')['practiceCount'] == count - 1
    assert client.get(BASE + '/songs', params={'sort': '最热门'}).json()['items'][0]['totalPracticeCount'] == count


def test_song_and_version_ratings_use_separate_targets_and_one_vote_per_account(client):
    song = BASE + '/songs/sunny/rating'
    version = song + '?version_id=piano-easy'
    assert client.get(song).json() == {'rating': None, 'ratingCount': 0, 'myRating': None}
    assert client.put(song, json={'value': 4}).status_code == 401
    assert client.put(song, headers=GUEST, json={'value': 4}).status_code == 403
    assert client.put(song, headers=ALICE, json={'value': '5'}).status_code == 422
    assert client.put(song, headers=ALICE, json={'value': 5}).json()['myRating'] == 5
    assert client.put(song, headers=ALICE, json={'value': 4}).json()['ratingCount'] == 1
    assert client.put(song, headers=BOB, json={'value': 3}).json() == {'rating': 3.5, 'ratingCount': 2, 'myRating': 3}
    assert client.put(version, headers=ALICE, json={'value': 5}).json()['rating'] == 5
    assert client.get(version, headers=BOB).json()['myRating'] is None
    assert client.get(song + '?version_id=missing').status_code == 404
    summary = client.get(BASE + '/songs/sunny').json()
    assert summary['song']['rating'] == 3.5
    assert next(item for item in summary['versions'] if item['id'] == 'piano-easy')['ratingCount'] == 1
    assert client.put(version, headers=ALICE, json={'value': None}).json() == {'rating': None, 'ratingCount': 0, 'myRating': None}


def test_favorites_are_counted_once_per_account(client, content_database):
    from sqlalchemy import text
    rows = [('alice', 'favorites', 0, 'sunny', None), ('alice', 'practice-favorites', 0, 'sunny', 'v1'), ('alice', 'practice-favorites', 1, 'sunny', 'v2'),
            ('bob', 'favorites', 0, 'sunny', None), ('bob', 'likes', 0, 'star', None), ('bob', 'practice-favorites', 0, 'rice', 'v1')]
    with content_database.begin() as db:
        if db.dialect.name == 'sqlite':
            db.execute(text('CREATE TABLE account_items (uid TEXT, state_key TEXT, position INTEGER, target_id TEXT, related_id TEXT)'))
        else:
            for uid, key in {row[:2] for row in rows}:
                db.execute(text('INSERT INTO account_state_versions (uid, key, version) VALUES (:u, :k, 1)'), {'u': uid, 'k': key})
        for uid, key, position, target, related in rows:
            db.execute(text('INSERT INTO account_items (uid, state_key, position, target_id, related_id) VALUES (:u, :k, :p, :t, :r)'),
                       {'u': uid, 'k': key, 'p': position, 't': target, 'r': related})
    counts = {song['id']: song['favoriteCount'] for song in client.get(BASE+'/catalog').json()['songs']}
    assert (counts['sunny'], counts['rice'], counts['star']) == (2, 1, 0)
