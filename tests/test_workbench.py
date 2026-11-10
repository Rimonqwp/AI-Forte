"""Workbench pipeline pieces that run without the model, the network or the relay."""
import pytest

pytest.importorskip('guitarpro')
pytest.importorskip('mido')

from workbench import arrange, embellish, media  # noqa: E402
from workbench.analysis import analyse  # noqa: E402
from workbench.playability import check  # noqa: E402

BPM, T0 = 100., .3
BEAT = 60/BPM
CHORDS = [(43, [67, 71, 74, 71]), (48, [72, 71, 69, 67]), (50, [69, 66, 69, 74]), (43, [71, 67, 69, 67])]


def song(bars=12):
    """G major, 100 BPM, first downbeat at 0.3 s: voice on every beat, bass on 1 and 3, a simple beat."""
    notes = []
    for bar in range(bars):
        root, melody = CHORDS[bar % 4]
        start = T0+bar*4*BEAT
        for beat, pitch in enumerate(melody):
            t = start+beat*BEAT
            notes.append({'start': t, 'end': t+BEAT*.9, 'pitch': pitch, 'instrument': 'voice'})
            notes.append({'start': t, 'end': t+.1, 'pitch': 36 if beat in (0, 2) and beat == 0 else 38 if beat in (1, 3) else 36, 'instrument': 'drums'})
            notes.append({'start': t+BEAT/2, 'end': t+BEAT/2+.05, 'pitch': 42, 'instrument': 'drums'})
        for beat in (0, 2):
            t = start+beat*BEAT
            notes.append({'start': t, 'end': t+BEAT*1.9, 'pitch': root, 'instrument': 'electric_bass'})
        notes.append({'start': start, 'end': start+4*BEAT, 'pitch': root+19, 'instrument': 'acoustic_piano'})
    return notes


def test_tempo_downbeat_and_key_are_estimated_from_notes():
    result = analyse(song())
    assert abs(result['bpm']-BPM) < .3
    bar = 4*60/result['bpm']
    assert abs((result['t0']-T0+bar/2) % bar-bar/2) < .03
    assert result['key']['name'] == 'G' and list(result['chords']) == ['G', 'Am', 'Bm', 'C', 'D', 'Em']


def test_rule_arrangement_is_playable_with_and_without_embellishments():
    notes = song()
    a = analyse(notes)
    state = arrange.arrange_rules(notes, a, 'test', log=lambda _: None)
    assert not state['problems'] and state['placed']
    assert {e['role'] for e in state['placed']} >= {'melody', 'bass'}
    melody = sorted(e['pitch'] for e in state['placed'] if e['role'] == 'melody')
    assert melody == sorted(n['pitch'] for n in notes if n['instrument'] == 'voice')
    state['candidates'] = arrange.embellishment_candidates(state['placed'], state['grid'])
    plain = arrange.apply_selection(state, [], 'test', log=lambda _: None)
    problems, _ = check(plain['data'], plain['text'])
    assert not problems
    assert all(e['role'] != 'ornament' and not e['tech'] and not e['vibrato'] for e in plain['data']['events'])


def test_export_writes_every_file(tmp_path):
    notes = song(4)
    state = arrange.arrange_rules(notes, analyse(song()), '测试歌曲 - fingerstyle', log=lambda _: None)
    arrange.export(tmp_path, state['placed'], state['data'], state['text'], state['capo'], state['bars'], state['chords'], state['grid'], '测试歌曲 - fingerstyle')
    for name in ('fingerstyle.gp5', 'fingerstyle.mid', 'melody.mid', 'accompaniment.mid', 'fingerstyle_tab.txt'):
        assert (tmp_path/name).stat().st_size > 0


@pytest.mark.parametrize('url, expected', [
    ('https://www.youtube.com/watch?v=160VInRK-Gs&pp=ygUb', '160VInRK-Gs'),
    ('https://youtu.be/160VInRK-Gs?si=x', '160VInRK-Gs'),
    ('https://m.youtube.com/shorts/160VInRK-Gs', '160VInRK-Gs'),
    ('https://music.youtube.com/watch?v=160VInRK-Gs', '160VInRK-Gs'),
    ('https://www.youtube.com/playlist?list=PL123', None),
    ('https://evil.example/watch?v=160VInRK-Gs', None),
    ('https://user:pw@www.youtube.com/watch?v=160VInRK-Gs', None),
    ('javascript:alert(1)', None),
])
def test_only_single_youtube_videos_are_accepted(url, expected):
    assert media.video_id(url) == expected


def test_song_suggestion_and_credits_come_from_the_uploader():
    info = {'title': '吳映潔 GEmma Wu【123木頭人 One Two Three Freeze】Official Lyric Video', 'channel': '福茂唱片',
            'description': '詞：小明\n曲：小華\n編曲：阿強'}
    assert media.suggest_song(info) == {'title': '123木頭人 One Two Three Freeze', 'artist': '吳映潔 GEmma Wu',
                                        'lyricist': '小明', 'composer': '小華'}
    assert media.credits_from('词曲：同一个人') == {'lyricist': '同一个人', 'composer': '同一个人'}
    assert media.suggest_song({'title': 'Artist Name - Song (Official Music Video)', 'channel': 'X'})['title'] == 'Song'


def relay_state():
    notes = song()
    a = analyse(notes)
    state = arrange.arrange_rules(notes, a, 'test', log=lambda _: None)
    state['candidates'] = arrange.embellishment_candidates(state['placed'], state['grid'])
    return a, state


class Reply:
    def __init__(self, status, body, text=''):
        self.status_code, self.body, self.text = status, body, text
        self.ok = status < 400

    def json(self):
        return self.body


def answer(content):
    return {'choices': [{'message': {'content': content}}], 'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}}


def test_relay_selection_sends_only_note_data(monkeypatch):
    a, state = relay_state()
    count = len(state['candidates'])
    assert count >= 2
    sent = {}

    def post(url, headers, json, **_):
        sent.update(url=url, headers=headers, body=json)
        keep = list(range(count))[::2]
        return Reply(200, answer('```json\n{"keep":%s,"sections":[{"bars":[1,4],"note":"主歌克制"}],"summary":"副歌更丰富"}\n```' % keep))
    monkeypatch.setattr(embellish.requests, 'post', post)
    result = embellish.request_selection('secret-key', '测试', a, state)
    assert sent['url'] == embellish.ENDPOINT and sent['body']['model'] == 'claude-opus-5-5'
    assert sent['headers']['Authorization'] == 'Bearer secret-key'
    payload = sent['body']['messages'][1]['content']
    assert 'secret-key' not in payload and 'youtube' not in payload.lower()
    assert result['keep'] == list(range(count))[::2] and result['sections'][0]['bars'] == [1, 4]
    assert result['usage']['total_tokens'] == 15


@pytest.mark.parametrize('reply, message', [
    (Reply(401, {}), '拒绝了密钥'),
    (Reply(429, {}), '额度不足'),
    (Reply(503, {}, '{"error":{"code":"model_not_found"}}'), '没有开通'),
    (Reply(200, answer('不是 JSON')), '格式无效'),
    (Reply(200, answer('{"keep":[999],"summary":"x"}')), '格式无效'),
    (Reply(200, answer('{"keep":[0,0],"summary":"x"}')), '格式无效'),
    (Reply(200, answer('{"keep":[],"summary":"全部删掉"}')), '几乎删掉'),
])
def test_relay_failures_fall_back_with_a_reason(monkeypatch, reply, message):
    a, state = relay_state()
    monkeypatch.setattr(embellish.requests, 'post', lambda *args, **kwargs: reply)
    with pytest.raises(embellish.EmbellishError, match=message):
        embellish.request_selection('k', '测试', a, state)


def test_api_validates_links_and_options(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from workbench import jobs, main

    monkeypatch.setattr(jobs, 'RUNTIME', tmp_path)
    from workbench import remote
    monkeypatch.setattr(remote, 'config', lambda target='gpu': None)
    remote.forget()
    monkeypatch.setattr(jobs.Store.__init__, '__defaults__', (tmp_path,))
    submitted = []
    monkeypatch.setattr(jobs.Runner, 'submit', lambda self, job_id, key=None: submitted.append((job_id, key)))
    info = {'video_id': '160VInRK-Gs', 'url': 'https://www.youtube.com/watch?v=160VInRK-Gs', 'title': 't', 'channel': 'c',
            'duration': 196, 'thumbnail': 'https://i.ytimg.com/vi/160VInRK-Gs/hqdefault.jpg', 'allowed': True, 'reason': '',
            'suggestion': {'title': 't', 'artist': 'a'}, 'description': 'd'}
    monkeypatch.setattr(media, 'fetch_info', lambda url: info if media.video_id(url) else (_ for _ in ()).throw(media.MediaError('请输入有效的 YouTube 单个视频链接。')))
    with TestClient(main.app) as client:
        assert client.get('/api/workbench/video', params={'url': 'https://evil.example/x'}).status_code == 400
        assert client.post('/api/workbench/jobs', json={'url': info['url'], 'instrument': 'piano'}).status_code == 422
        assert client.post('/api/workbench/jobs', json={'url': info['url'], 'arranger': 'gpt'}).status_code == 422
        assert client.post('/api/workbench/jobs', json={'url': info['url'], 'device': 'tpu'}).status_code == 422
        offline = client.post('/api/workbench/jobs', json={'url': info['url'], 'device': 'gpu'})
        assert offline.status_code == 422 and 'RTX 4060 Ti' in offline.json()['detail']
        created = client.post('/api/workbench/jobs', json={'url': info['url'], 'relay_key': 'only-in-memory'})
        assert created.status_code == 201
        job_id = created.json()['id']
        assert submitted == [(job_id, 'only-in-memory')]
        assert 'only-in-memory' not in (tmp_path/job_id/'job.json').read_text(encoding='utf-8')
        assert client.get(f'/api/workbench/jobs/{job_id}/result').status_code == 409
        assert client.get(f'/api/workbench/jobs/{job_id}/files/../../etc').status_code == 404
        assert client.get('/api/workbench/jobs/missing').status_code == 404


def test_syncopated_kicks_do_not_fool_the_tempo():
    """80 BPM with sixteenth hi-hats and kicks every three sixteenths once read as 106.65 BPM."""
    beat, t0 = 60/80, .2
    notes = []
    for bar in range(24):
        start = t0+bar*4*beat
        for i in range(16):
            notes.append({'start': start+i*beat/4, 'end': start+i*beat/4+.05, 'pitch': 42, 'instrument': 'drums'})
        for i in (0, 3, 6, 10):
            notes.append({'start': start+i*beat/4, 'end': start+i*beat/4+.1, 'pitch': 36, 'instrument': 'drums'})
        for i in (4, 12):
            notes.append({'start': start+i*beat/4, 'end': start+i*beat/4+.1, 'pitch': 38, 'instrument': 'drums'})
        for i, pitch in enumerate((61, 63, 65, 66, 68, 66, 65, 63)):
            notes.append({'start': start+i*beat/2, 'end': start+(i+1)*beat/2, 'pitch': pitch, 'instrument': 'voice'})
        notes.append({'start': start, 'end': start+2*beat, 'pitch': 37, 'instrument': 'electric_bass'})
    result = analyse(notes)
    assert abs(result['bpm']-80) < .2
    bar = 4*60/result['bpm']
    assert abs((result['t0']-t0+bar/2) % bar-bar/2) < .03


def test_stray_low_voice_notes_are_moved_up_and_every_group_is_pluckable():
    notes = song()
    for n in notes:
        if n['instrument'] == 'voice' and 3 < n['start'] < 4:
            n['pitch'] -= 24  # A two-octave transcription error.
    state = arrange.arrange_rules(notes, analyse(notes), 'test', log=lambda _: None)
    assert state['melody_info']['octave_fixes'] >= 1 and not state['problems']
    assert min(e['pitch'] for e in state['placed'] if e['role'] == 'melody') >= 60


def test_lyric_video_titles():
    raw = '勇敢爱【歌词】- Mi2【不知不觉我爱上了他，想方法去表达，勇气你在哪】'
    guess = media.suggest_song({'title': raw, 'channel': 'JLIM23 Music Channel'})
    assert (guess['title'], guess['artist']) == ('勇敢爱', 'Mi2')
    guess = media.suggest_song({'title': '周杰伦 Jay Chou【晴天 Sunny Day】Official MV', 'channel': 'x'})
    assert (guess['title'], guess['artist']) == ('晴天 Sunny Day', '周杰伦 Jay Chou')


def test_each_model_uses_its_own_relay_address(monkeypatch):
    a, state = relay_state()
    sent = []
    keep = list(range(len(state['candidates'])))
    monkeypatch.setattr(embellish.requests, 'post', lambda url, headers, json, **_: sent.append((url, json['model'])) or Reply(200, answer('{"keep":%s,"summary":"ok"}' % keep)))
    embellish.request_selection('k', '测试', a, state, 'gemini-4-argon')
    embellish.request_selection('k', '测试', a, state)
    assert sent == [(embellish.MODELS['gemini-4-argon']['endpoint'], 'gemini-4-argon'), (embellish.MODELS['claude-opus-5-5']['endpoint'], 'claude-opus-5-5')]
    assert sent[0][0] == 'https://cn.happyapi.org/v1/chat/completions'


def test_each_model_reads_its_own_relay_key_from_env(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from workbench import jobs, main, remote

    for name in ('WORKBENCH_OPUS_KEY', 'WORKBENCH_GEMINI_KEY', 'WORKBENCH_RELAY_KEY', 'HAPPYAPI_KEY'):
        monkeypatch.delenv(name, raising=False)
    env = tmp_path/'.env'
    monkeypatch.setattr(main, 'ENV', env)
    monkeypatch.setenv('WORKBENCH_GEMINI_KEY', 'gemini-secret')
    assert main.relay_keys() == {'claude-opus-5-5': None, 'gemini-4-argon': 'gemini-secret'}
    monkeypatch.setenv('WORKBENCH_RELAY_KEY', 'shared-secret')
    assert main.relay_keys() == {'claude-opus-5-5': 'shared-secret', 'gemini-4-argon': 'gemini-secret'}
    monkeypatch.setenv('WORKBENCH_OPUS_KEY', 'opus-secret')
    assert main.relay_keys()['claude-opus-5-5'] == 'opus-secret'

    monkeypatch.delenv('WORKBENCH_OPUS_KEY')
    monkeypatch.delenv('WORKBENCH_RELAY_KEY')
    monkeypatch.setattr(main, 'load_env', lambda: None)
    monkeypatch.setattr(jobs, 'RUNTIME', tmp_path)
    monkeypatch.setattr(jobs.Store.__init__, '__defaults__', (tmp_path,))
    monkeypatch.setattr(remote, 'config', lambda target='gpu': None)
    remote.forget()
    with TestClient(main.app) as client:
        body = client.get('/api/workbench/health')
        flags = {a['id']: (a['key'], a['key_env']) for a in body.json()['arrangers']}
        assert flags == {'claude-opus-5-5': (False, 'WORKBENCH_OPUS_KEY'), 'gemini-4-argon': (True, 'WORKBENCH_GEMINI_KEY'), 'rules': (False, None)}
        assert 'secret' not in body.text
        env.write_text('# saved while the workbench runs\nWORKBENCH_OPUS_KEY="opus-from-file"\n', encoding='utf-8')
        assert client.get('/api/workbench/health').json()['arrangers'][0]['key']  # No restart needed.
        assert main.app.state.runner.relay_keys()['claude-opus-5-5'] == 'opus-from-file'
