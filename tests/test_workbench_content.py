"""Publishing a reviewed workbench tab into the catalogue: credits, cover, search and validation."""
import copy

import pytest

from tests.test_content_api import ALICE, BASE, BOB, GUEST, client, content_database  # noqa: F401  (fixtures)

VIDEO = '160VInRK-Gs'


def score():
    # Capo 3: string 2 fret 3 sounds 59+3+3 = 65; a natural harmonic at fret 12 on string 3 sounds 55+3+12.
    events = [
        {'step': 0, 'string': 5, 'fret': 1, 'pitch': 49, 'role': 'bass', 'steps': 8, 'source': None, 'tech': None, 'vibrato': False},
        {'step': 0, 'string': 2, 'fret': 3, 'pitch': 65, 'role': 'melody', 'steps': 4, 'source': 'voice', 'tech': None, 'vibrato': False},
        {'step': 4, 'string': 2, 'fret': 5, 'pitch': 67, 'role': 'melody', 'steps': 4, 'source': 'voice', 'tech': 'hammer', 'vibrato': False},
        {'step': 8, 'string': 3, 'fret': 12, 'pitch': 70, 'role': 'melody', 'steps': 8, 'source': 'voice', 'tech': 'harmonic', 'vibrato': False},
    ]
    return {'format': 'guitar-tab-v1', 'capo': 3, 'bpm': 128, 'step_seconds': 60/128/4, 't0': -0.8475, 'bars': 1,
            'chords': ['Bb', 'F'], 'events': events, 'title': 'ignored extra field'}


def payload(**changes):
    body = {
        'song': {'title': '123木頭人', 'artist': '吳映潔', 'lyricist': '某作词人', 'composer': '某作曲人',
                 'language': '华语', 'style': '流行', 'tags': ['指弹', 'AI 编配']},
        'source': {'video_id': VIDEO, 'video_title': '吳映潔 GEmma Wu【123木頭人】Official Lyric Video', 'channel': '福茂唱片',
                   'channel_url': 'https://www.youtube.com/channel/UCEsinqZjZ11w0T9ZvyKIr6A', 'duration': 196,
                   'upload_date': '2026-08-11', 'thumbnail': f'https://i.ytimg.com/vi/{VIDEO}/maxresdefault.jpg'},
        'arrangement': {'subtitle': '指弹版（AI 加花）', 'description': '旋律加低音与分解和弦。', 'level': 3, 'key': 'Bb'},
        'score': score(),
        'models': {'transcription': 'muscriptor-large', 'arrangement': 'claude-opus-5-5'},
    }
    for path, value in changes.items():
        target = body
        *parents, last = path.split('.')
        for name in parents:
            target = target[name]
        target[last] = value
    return body


def test_publish_creates_searchable_song_with_cover_and_credits(client):
    response = client.post(BASE+'/workbench/publish', headers=ALICE, json=payload())
    assert response.status_code == 201, response.text
    result = response.json()
    assert result['song_id'] == 'yt-'+VIDEO and result['arrangement_id'].startswith('ws-') and result['created_song']

    catalog = client.get(BASE+'/catalog').json()
    song = next(item for item in catalog['songs'] if item['id'] == result['song_id'])
    assert song['cover'] == f'https://i.ytimg.com/vi/{VIDEO}/maxresdefault.jpg'
    assert song['demo'] is False and song['home'] is False and song['types'] == ['吉他谱']
    assert song['source']['lyricist'] == '某作词人' and song['source']['composer'] == '某作曲人'
    assert song['source']['channel'] == '福茂唱片' and song['source']['published_by_name'] == '小雨'
    assert 'published_by' not in song['source']
    version = next(item for item in catalog['versions'] if item['id'] == result['arrangement_id'])
    assert version['author'] == '小雨' and version['sheet'] == 'workbench-tab' and version['demo'] is False
    assert version['owned'] is False

    alice_catalog = client.get(BASE+'/catalog', headers=ALICE).json()
    alice_version = next(item for item in alice_catalog['versions'] if item['id'] == result['arrangement_id'])
    assert alice_version['owned'] is True

    bob_catalog = client.get(BASE+'/catalog', headers=BOB).json()
    bob_version = next(item for item in bob_catalog['versions'] if item['id'] == result['arrangement_id'])
    assert bob_version['owned'] is False

    for term in ('123木頭人', '吳映潔', '福茂', '小雨', '某作曲人', '六线谱'):
        found = client.get(BASE+'/songs', params={'q': term}).json()['items']
        assert result['song_id'] in [item['id'] for item in found], term

    stored = client.get(f"{BASE}/scores/{result['song_id']}/{result['arrangement_id']}").json()
    assert stored['transcription_model'] == 'muscriptor-large' and stored['arrangement_model'] == 'claude-opus-5-5'
    assert stored['body']['events'] == score()['events'] and 'title' not in stored['body'] and 'uid' not in stored


def test_a_cover_is_published_with_its_singer_and_the_original_singer(client):
    body = payload(**{'song.artist': '藍心羽', 'song.original_artist': '菲道爾'})
    song_id = client.post(BASE+'/workbench/publish', headers=ALICE, json=body).json()['song_id']
    catalog = client.get(BASE+'/catalog').json()
    for song in (next(item for item in catalog['songs'] if item['id'] == song_id), client.get(f'{BASE}/songs/{song_id}').json()['song']):
        assert song['artist'] == '藍心羽' and song['source']['original_artist'] == '菲道爾'
    for term in ('藍心羽', '菲道爾'):
        assert song_id in [item['id'] for item in client.get(BASE+'/songs', params={'q': term}).json()['items']], term


def test_the_singer_of_an_original_recording_is_credited_once(client):
    body = payload(**{'song.original_artist': payload()['song']['artist']})
    song_id = client.post(BASE+'/workbench/publish', headers=ALICE, json=body).json()['song_id']
    assert 'original_artist' not in client.get(f'{BASE}/songs/{song_id}').json()['song']['source']


def test_second_arranger_adds_a_version_without_replacing_the_song(client):
    first = client.post(BASE+'/workbench/publish', headers=ALICE, json=payload()).json()
    second = client.post(BASE+'/workbench/publish', headers=BOB, json=payload(**{'song.title': '改过的名字', 'score.chords': ['Bb', 'C']}))
    assert second.status_code == 201 and second.json()['song_id'] == first['song_id'] and not second.json()['created_song']
    detail = client.get(BASE+'/songs/'+first['song_id']).json()
    assert detail['song']['title'] == '123木頭人' and len(detail['versions']) == 2
    assert {v['author'] for v in detail['versions']} == {'小雨', '阿泽'}
    assert first['song_id'] in [i['id'] for i in client.get(BASE+'/songs', params={'q': '阿泽'}).json()['items']]


def test_publish_requires_a_signed_in_member(client):
    assert client.post(BASE+'/workbench/publish', json=payload()).status_code == 401
    assert client.post(BASE+'/workbench/publish', headers=GUEST, json=payload()).status_code == 403


def test_publish_rejects_foreign_covers_and_inconsistent_tabs(client):
    bad = [
        payload(**{'source.thumbnail': 'https://evil.example/cover.jpg'}),
        payload(**{'source.thumbnail': 'https://i.ytimg.com/vi/aaaaaaaaaaa/hqdefault.jpg'}),
        payload(**{'source.channel_url': 'javascript:alert(1)'}),
        payload(**{'song.language': '火星语'}),
        payload(**{'arrangement.level': 6}),
        payload(**{'score.step_seconds': 0.2}),
    ]
    wrong_pitch = payload()
    wrong_pitch['score']['events'][1]['pitch'] = 66
    bad_harmonic = payload()
    bad_harmonic['score']['events'][3].update(fret=9, pitch=67)
    beyond = payload()
    beyond['score']['events'][0]['step'] = 16
    extra_field = payload()
    extra_field['score']['events'][0]['finger'] = 1
    for body in bad+[wrong_pitch, bad_harmonic, beyond, extra_field]:
        response = client.post(BASE+'/workbench/publish', headers=ALICE, json=copy.deepcopy(body))
        assert response.status_code == 422, response.text
    assert client.get(BASE+'/scores/yt-'+VIDEO+'/missing').status_code == 404


@pytest.mark.parametrize('subtitle,details', [
    ('Dettato · 混音直转（优化） 指弹版（Gemini 4 Carbon加花）', '主旋律：Dettato · 混音直转（优化） · 加花：Carbon'),
    ('MuScriptor Large 指弹版（不加花）', '主旋律：MuScriptor Large · 加花：无'),
    ('MuScriptor Large 指弹版（Claude Opus 5.5加花）', '主旋律：MuScriptor Large · 加花：Opus'),
    ('MuScriptor Large 弹唱版（轻扫弦）', '主旋律：MuScriptor Large · 伴奏：轻扫弦'),
    ('自己起的名字', '旋律保留原曲音高，加入低音、分解和弦与击勾滑泛音。'),
])
def test_details_are_written_by_the_system_not_the_publisher(client, subtitle, details):
    body = payload(**{'arrangement.subtitle': subtitle, 'arrangement.description': '发布者自己写的介绍'})
    result = client.post(BASE+'/workbench/publish', headers=ALICE, json=body).json()
    version = next(item for item in client.get(BASE+'/catalog').json()['versions'] if item['id'] == result['arrangement_id'])
    assert version['description'] == details and version['subtitle'] == subtitle


def test_publisher_is_shown_by_profile_and_never_by_email(client, content_database):
    from sqlalchemy import text
    result = client.post(BASE+'/workbench/publish', headers=ALICE, json=payload()).json()

    def shown():
        version = next(item for item in client.get(BASE+'/catalog').json()['versions'] if item['id'] == result['arrangement_id'])
        return version['publisherName'], version.get('publisherPhoto')

    assert shown() == ('小雨', None)
    with content_database.begin() as db:
        if db.dialect.name == 'sqlite':
            db.execute(text('CREATE TABLE account_profiles (uid TEXT PRIMARY KEY, display_name TEXT, photo_url TEXT, email TEXT, created_at TEXT, updated_at TEXT)'))
        db.execute(text("INSERT INTO account_profiles (uid, display_name, photo_url, email, created_at, updated_at) "
                        "VALUES ('alice', '小雨的吉他', 'https://img.example/a.png', 'alice@example.com', '2026-12-01T00:00:00+00:00', '2026-12-01T00:00:00+00:00')"))
    assert shown() == ('小雨的吉他', 'https://img.example/a.png')
    with content_database.begin() as db:
        db.execute(text("UPDATE account_profiles SET display_name='alice@example.com', photo_url='data:image/png;base64,x'"))
    assert shown() == ('小雨', None)
    assert 'alice@example.com' not in client.get(BASE+'/catalog').text


def test_search_can_be_limited_to_published_songs(client):
    everything = client.get(BASE+'/songs').json()
    assert everything['total'] == 13 and everything['published'] is False
    empty = client.get(BASE+'/songs', params={'published': 'true'}).json()
    assert empty['published'] is True and empty['total'] == 0 and empty['items'] == []
    result = client.post(BASE+'/workbench/publish', headers=ALICE, json=payload()).json()
    found = client.get(BASE+'/songs', params={'published': 'true'}).json()
    assert found['total'] == 1 and [item['id'] for item in found['items']] == [result['song_id']]


UPLOAD = 'up'+'0123456789abcdef01'
JPEG = b'\xff\xd8\xff\xe0'+b'\0'*200+b'\xff\xd9'


def upload_payload(**changes):
    import base64
    body = payload(**changes)
    body['source'] = {'platform': 'upload', 'video_id': UPLOAD, 'video_title': '吳映潔 - 123木頭人.flac', 'channel': '吳映潔',
                      'duration': 196, **changes.get('source', {})}
    body['cover'] = base64.b64encode(JPEG).decode()
    return body


def test_uploaded_song_publishes_with_its_own_hosted_cover(client):
    response = client.post(BASE+'/workbench/publish', headers=ALICE, json=upload_payload(**{'song.title': '上传的歌'}))
    assert response.status_code == 201, response.text
    result = response.json()
    assert result['song_id'] == 'up-'+UPLOAD and result['created_song']
    song = next(item for item in client.get(BASE+'/catalog').json()['songs'] if item['id'] == result['song_id'])
    assert song['cover'] == f'/api/account/content/covers/up-{UPLOAD}.jpg'
    assert song['source']['platform'] == 'upload' and song['source']['source_url'] == ''
    cover = client.get(f'{BASE}/covers/up-{UPLOAD}.jpg')
    assert cover.status_code == 200 and cover.content == JPEG and cover.headers['content-type'] == 'image/jpeg'
    assert 'public' in cover.headers['cache-control']
    assert client.get(f'{BASE}/covers/missing.jpg').status_code == 404

    again = client.post(BASE+'/workbench/publish', headers=BOB, json=upload_payload(**{'song.title': '上传的歌'})).json()
    assert again['song_id'] == result['song_id'] and not again['created_song']


def test_uploaded_song_joins_the_existing_song_with_the_same_title_and_artist(client):
    youtube = client.post(BASE+'/workbench/publish', headers=ALICE, json=payload()).json()
    joined = client.post(BASE+'/workbench/publish', headers=BOB, json=upload_payload(**{'song.title': ' 123木頭人', 'song.artist': '吳映潔'}))
    assert joined.status_code == 201, joined.text
    assert joined.json()['song_id'] == youtube['song_id'] and not joined.json()['created_song']
    song = next(item for item in client.get(BASE+'/catalog').json()['songs'] if item['id'] == youtube['song_id'])
    assert song['cover'].startswith('https://i.ytimg.com/') and song['source']['platform'] == 'youtube'


def test_upload_sources_are_validated(client):
    bad = [upload_payload(), upload_payload(), upload_payload(), upload_payload(), upload_payload()]
    bad[0]['source']['video_id'] = VIDEO
    bad[1]['source']['thumbnail'] = 'https://evil.example/x.jpg'
    bad[2]['cover'] = 'bm90IGEganBlZw=='
    bad[3].pop('cover')
    bad[4]['cover'] = __import__('base64').b64encode(b'\xff\xd8\xff'+b'\0'*(401*1024)).decode()
    youtube_with_cover = payload()
    youtube_with_cover['cover'] = upload_payload()['cover']
    for body in bad+[youtube_with_cover]:
        response = client.post(BASE+'/workbench/publish', headers=ALICE, json=body)
        assert response.status_code == 422, response.text


def piano_payload(**changes):
    body = payload(**changes)
    note = {'step': 0, 'steps': 4, 'pitch': 72, 'hand': 'R', 'role': 'melody', 'velocity': 86, 'source': 'voice'}
    body['score'] = {'format': 'piano-score-v1', 'mode': 'solo', 'title': '不保存', 'key': 'C', 'level': 2, 'spelling': 'sharp',
                     'bpm': 128, 'step_seconds': 60/128/4, 't0': -0.8475, 'bars': 1, 'fifths': 0, 'chords': ['C', 'F'], 'beats': [0., .47, .94],
                     'pedals': [{'step': 0, 'steps': 8}],
                     'notes': [note, dict(note, pitch=36, hand='L', role='bass', source='harmony')]}
    body['models'] = {'transcription': 'muscriptor-large + transkun-2.0.1', 'arrangement': 'rules'}
    return body


def test_a_piano_score_publishes_as_a_piano_song(client):
    response = client.post(BASE+'/workbench/publish', headers=ALICE, json=piano_payload())
    assert response.status_code == 201, response.text
    result = response.json()
    catalog = client.get(BASE+'/catalog').json()
    song = next(item for item in catalog['songs'] if item['id'] == result['song_id'])
    assert song['instrument'] == '钢琴' and song['types'] == ['钢琴谱']
    version = next(item for item in catalog['versions'] if item['id'] == result['arrangement_id'])
    assert (version['instrument'], version['type'], version['sheet']) == ('钢琴', '钢琴谱', 'workbench-piano')
    for term in ('钢琴谱', '五线谱'):
        assert result['song_id'] in [i['id'] for i in client.get(BASE+'/songs', params={'q': term}).json()['items']], term
    stored = client.get(f"{BASE}/scores/{result['song_id']}/{result['arrangement_id']}").json()
    assert stored['format'] == 'piano-score-v1' and stored['body']['notes'] == piano_payload()['score']['notes']
    assert stored['body']['pedals'] and 'title' not in stored['body']


def test_a_piano_score_joins_the_song_of_a_guitar_tab(client):
    guitar = client.post(BASE+'/workbench/publish', headers=ALICE, json=payload()).json()
    for _ in range(2):
        piano = client.post(BASE+'/workbench/publish', headers=BOB, json=piano_payload()).json()
        assert piano['song_id'] == guitar['song_id'] and not piano['created_song']
    detail = client.get(BASE+'/songs/'+guitar['song_id']).json()
    assert detail['song']['instrument'] == '吉他' and detail['song']['types'] == ['吉他谱', '钢琴谱']
    assert sorted(v['sheet'] for v in detail['versions']) == ['workbench-piano', 'workbench-tab']
    for term in ('钢琴谱', '六线谱'):
        assert guitar['song_id'] in [i['id'] for i in client.get(BASE+'/songs', params={'q': term}).json()['items']], term


def test_a_piano_level_publishes_with_its_expression(client):
    body = piano_payload()
    expression = {'dynamics': [{'step': 0, 'mark': 'mp'}], 'hairpins': [{'step': 0, 'steps': 16, 'kind': 'crescendo'}],
                  'graces': [{'step': 0, 'hand': 'R', 'into': 72, 'pitches': [71], 'kind': 'grace'}], 'rolls': [{'step': 0, 'hand': 'L'}],
                  'fermatas': [{'step': 0, 'hand': 'R'}], 'stops': [{'step': 8, 'steps': 4}], 'texts': [{'step': 0, 'text': 'rit.'}],
                  'stretches': [{'step': 8, 'steps': 4, 'seconds': .3}]}
    body['score'].update(level_id='easy', expression=expression)
    result = client.post(BASE+'/workbench/publish', headers=ALICE, json=body).json()
    stored = client.get(f"{BASE}/scores/{result['song_id']}/{result['arrangement_id']}").json()['body']
    assert stored['level_id'] == 'easy' and stored['expression'] == expression
    for change in ({'level_id': 'expert'}, {'expression': {'texts': [{'step': 0, 'text': '<b>'}]}}, {'expression': {'other': []}}):
        body = piano_payload()
        body['score'].update(change)
        assert client.post(BASE+'/workbench/publish', headers=ALICE, json=body).status_code == 422, change


def test_invalid_piano_scores_are_refused(client):
    for change in ({'step_seconds': .2}, {'mode': 'duet'}, {'notes': []}, {'beats': [1., 1.]}, {'fifths': 9}, {'format': 'piano-score-v2'}):
        body = piano_payload()
        body['score'].update(change)
        assert client.post(BASE+'/workbench/publish', headers=ALICE, json=body).status_code == 422, change
    for change in ({'pitch': 20}, {'steps': 17}, {'hand': 'X'}, {'velocity': 0}, {'finger': 1}):
        body = piano_payload()
        body['score']['notes'][0].update(change)
        assert client.post(BASE+'/workbench/publish', headers=ALICE, json=body).status_code == 422, change
