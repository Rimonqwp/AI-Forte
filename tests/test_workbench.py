"""Workbench pipeline pieces that run without the model, the network or the relay."""
import json

import pytest

pytest.importorskip('guitarpro')
pytest.importorskip('mido')

from workbench import arrange, embellish, jobs, media, song_titles  # noqa: E402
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


@pytest.mark.parametrize(('tracks', 'title'), [
    ([('至少還有你', '林憶蓮')], '至少還有你'),
    ([('至少還有你 (Live)', '林憶蓮'), ('至少還有你', '周柏豪')], "至少還有你 At Least I've Got You"),
    ([('至少還有你', '林憶蓮'), ("至少還有你 At Least I've Got You", '林憶蓮')], "至少還有你 At Least I've Got You"),
])
def test_video_song_title_checks_the_exact_track_and_artist(monkeypatch, tracks, title):
    def search(url, *, params, timeout):
        assert url == 'https://itunes.apple.com/search'
        assert params['term'] == '至少還有你 林憶蓮' and params['entity'] == 'song'
        result = song_titles.requests.Response()
        result.status_code = 200
        result._content = json.dumps({'results': [
            {'kind': 'song', 'trackName': track, 'artistName': artist} for track, artist in tracks
        ]}).encode()
        return result

    song_titles._store_tracks.cache_clear()
    monkeypatch.setattr(song_titles.requests, 'get', search)
    try:
        assert song_titles.confirm_title("至少還有你 At Least I've Got You", '林憶蓮 Sandy Lam') == title
    finally:
        song_titles._store_tracks.cache_clear()


def test_video_title_lookup_falls_back_on_service_error(monkeypatch):
    def unavailable(*args, **kwargs):
        raise song_titles.requests.Timeout()

    monkeypatch.setattr(song_titles.requests, 'get', unavailable)
    title = "至少還有你 At Least I've Got You"
    assert song_titles.confirm_title(title, '林憶蓮') == title


@pytest.mark.parametrize(('track', 'title'), [(None, '至少還有你'), ('正確的歌名 Love', '正確的歌名 Love')])
def test_video_info_keeps_the_source_title_and_prefers_a_structured_track(monkeypatch, track, title):
    video_title = "林憶蓮 Sandy Lam - 至少還有你 At Least I've Got You (官方完整版MV)"
    info = {'title': video_title, 'channel': 'Timeless Music', 'duration': 279, 'track': track}

    class Youtube:
        def __init__(self, options):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *error):
            pass

        def extract_info(self, url, download=False):
            return info

    def confirm(guess, artist):
        assert track is None
        assert guess == "至少還有你 At Least I've Got You"
        assert artist == '林憶蓮 Sandy Lam'
        return '至少還有你'

    monkeypatch.setattr(media.yt_dlp, 'YoutubeDL', Youtube)
    monkeypatch.setattr(media, 'cover_url', lambda _: '')
    monkeypatch.setattr(song_titles, 'confirm_title', confirm)
    result = media.fetch_info('https://www.youtube.com/watch?v=pQlAWZLOpgo')
    assert result['title'] == video_title
    assert result['suggestion']['title'] == title


def relay_state():
    notes = song()
    # Give the relay genuine phrase-ending techniques to select. A dense quarter-note melody
    # may legitimately have no embellishments once its original bass and rests are respected.
    voice = [n for n in notes if n['instrument'] == 'voice']
    for i, n in enumerate(voice):
        if i % 4 == 2:
            n['end'] += BEAT
        elif i % 4 == 3:
            notes.remove(n)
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
        assert client.post('/api/workbench/jobs', json={'url': info['url'], 'instrument': 'violin'}).status_code == 422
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


def ballad(bars=16, pause_after=None, pause=.4, voice_lag=0., harmony=False):
    """B-flat major piano ballad at 80 BPM: left-hand root on each beat, eighth arpeggio, sung eighths.

    The F major piano part dwells on F but never plays E; a pause can be held after a bar, the
    voice can lag the piano, and a backing voice can sing a third above the lead.
    """
    beat = 60/80
    roots = [46, 45, 43, 39]  # Bb  A (F/A)  G  Eb
    arpeggios = [[53, 58, 62, 65], [53, 57, 60, 65], [55, 58, 62, 65], [55, 58, 63, 65]]
    # (sixteenth in the bar, pitch): eighths with a dotted figure, as sung lines have.
    tune = [(0, 62), (2, 63), (4, 65), (7, 63), (8, 62), (10, 60), (12, 58), (14, 60)]
    notes = []
    t = .5
    for bar in range(bars):
        chord = bar % 4
        for b in range(4):
            notes.append({'start': t+b*beat, 'end': t+(b+1)*beat, 'pitch': roots[chord], 'instrument': 'acoustic_piano'})
        for i in range(8):
            start = t+i*beat/2
            notes.append({'start': start, 'end': start+beat/2, 'pitch': arpeggios[chord][i % 4]+12, 'instrument': 'acoustic_piano'})
        for (at, pitch), (after, _) in zip(tune, tune[1:]+[(16, 0)]):
            sung = t+at*beat/4+voice_lag
            notes.append({'start': sung, 'end': sung+(after-at)*beat/4*.9, 'pitch': pitch, 'instrument': 'voice'})
            if harmony and at % 4 == 0:
                notes.append({'start': sung, 'end': sung+(after-at)*beat/4*.9, 'pitch': pitch+4, 'instrument': 'voice'})
        t += 4*beat+(pause if bar == pause_after else 0)
    return notes


def test_key_counts_notes_outside_the_scale():
    """《你，好不好？》 read as F major because its piano dwells on F; there is no E, so it is B-flat."""
    result = analyse(ballad())
    assert result['key']['name'] in ('Bb', 'Gm')
    assert {'Cm', 'Eb'} <= set(result['chords']) and 'C' not in result['chords'] and 'Am' not in result['chords']


def test_beats_follow_a_held_pause():
    """A pause before the last section once put every later note a sixteenth off the beat."""
    notes = ballad(bars=16, pause_after=7, pause=.3)
    a = analyse(notes)
    g = arrange.Grid(a['bpm'], a['t0'], {k: tuple(v) for k, v in a['chords'].items()}, a['tonic_chord'], tuple(a['beats']))
    roots = [n for n in notes if n['instrument'] == 'acoustic_piano' and n['pitch'] < 50]
    assert all(abs(g.position(n['start'])-round(g.position(n['start']))) < .15 for n in roots)
    assert all(g.to_step(n['start']) % 4 == 0 for n in roots)
    state = arrange.arrange_rules(notes, a, 'test', log=lambda _: None)
    assert not state['problems'] and len(state['data']['beats']) == state['bars']*4+1


def test_late_singing_stays_on_the_eighths_and_the_lead_is_kept():
    """A voice 0.55 of a sixteenth behind the piano, with a backing third above on every beat."""
    # The grid comes from the same song sung on time: this checks the melody, not the tempo search
    # (a voice lagging by the same amount for a whole song would look like a finer grid).
    a = analyse(ballad())
    notes = ballad(voice_lag=.55*60/80/4, harmony=True)
    state = arrange.arrange_rules(notes, a, 'test', log=lambda _: None)
    sung = [e for e in state['placed'] if e['role'] == 'melody' and e['source'] == 'voice']
    assert sung and sorted({e['step'] % 16 for e in sung}) == [0, 2, 4, 7, 8, 10, 12, 14]
    assert {e['pitch'] for e in sung} <= {58, 60, 62, 63, 65}  # the lead, never the third above


def half_time_song(bars=12, sung_late=0.):
    """《晴天》 in outline: G major at 68 BPM, tracked at first as 136 because nothing plays between the eighths of 136.

    Two bars of a picked guitar figure open the song; then the band comes in under a low voice (D3-D4)
    that sings eighths and then sixteenths, each onset late by sung_late sixteenths.
    """
    step, t0 = 60/68/4, .84
    riffs = [(52, 55, 62, 55, 48, 50, 52, 62), (55, 43, 50, 62, 55, 43, 55, 62)]  # Em-C and G, one note per sixteenth
    tune = [(2, 62), (4, 62), (6, 55), (8, 55), (9, 55), (10, 57), (11, 59), (12, 57), (13, 55), (14, 50)]
    notes = []
    for bar in range(bars):
        start = t0+bar*16*step
        if bar < 2:
            for half in (0, 8):
                for i, pitch in enumerate(riffs[bar % 2]):
                    notes.append({'start': start+(half+i)*step, 'end': start+(half+i+1)*step, 'pitch': pitch, 'instrument': 'acoustic_guitar'})
            continue
        for beat in range(4):
            at = start+beat*4*step
            notes.append({'start': at, 'end': at+.05, 'pitch': 38 if beat % 2 else 36, 'instrument': 'drums'})
            for eighth in (0, 2):
                for pitch in ((40, 47, 52, 55, 59, 64) if bar % 2 == 0 else (43, 47, 50, 55, 59, 67)):
                    notes.append({'start': at+eighth*step, 'end': at+(eighth+2)*step, 'pitch': pitch, 'instrument': 'acoustic_guitar'})
        for half, root in ((0, 28 if bar % 2 == 0 else 31), (8, 36 if bar % 2 == 0 else 31)):
            notes.append({'start': start+half*step, 'end': start+(half+7)*step, 'pitch': root, 'instrument': 'electric_bass'})
        for (at, pitch), (after, _) in zip(tune, tune[1:]+[(16, 0)]):
            sung = start+(at+sung_late)*step
            notes.append({'start': sung, 'end': sung+(after-at)*step*.9, 'pitch': pitch, 'instrument': 'voice'})
    return notes


def test_a_half_time_beat_is_counted_at_the_slower_tempo():
    """《晴天》 read as 136 BPM: twice as many bars, and sung notes rounded onto sixteenths nobody plays."""
    result = analyse(half_time_song())
    assert abs(result['bpm']-68) < .3
    bar = 4*60/result['bpm']
    assert abs((result['t0']-.84+bar/2) % bar-bar/2) < .03
    assert abs(analyse(song())['bpm']-BPM) < .3  # A backbeat on 2 and 4 is left at its tempo.


def test_a_picked_intro_is_kept_as_played_and_a_low_voice_moves_above_the_bass():
    notes = half_time_song()
    state = arrange.arrange_rules(notes, analyse(notes), 'test', log=lambda _: None)
    assert not state['problems'] and state['melody_info']['register_phrases']
    intro = sorted((e for e in state['placed'] if e['step'] < 32), key=lambda e: e['step'])
    assert [e['pitch'] for e in intro] == [n['pitch'] for n in notes[:32]]
    assert all(not e['tech'] and not e['vibrato'] and e['role'] != 'ornament' for e in intro)
    sung = [e['pitch'] for e in state['placed'] if e['source'] == 'voice']
    assert sung == [n['pitch']+12 for n in notes if n['instrument'] == 'voice']


def test_sung_sixteenths_half_a_step_off_the_grid_keep_every_note():
    """Rounded one by one, onsets half a sixteenth off went 152, 154, 154: one note lost, the rhythm bent."""
    on_time = half_time_song()
    a = analyse(on_time)
    notes = half_time_song(sung_late=-.5)
    state = arrange.arrange_rules(notes, a, 'test', log=lambda _: None)
    sung = [e for e in state['placed'] if e['source'] == 'voice']
    assert len(sung) == sum(n['instrument'] == 'voice' for n in notes)
    assert sorted({e['step'] % 16 for e in sung}) == [2, 4, 6, 8, 9, 10, 11, 12, 13, 14]


def test_lyric_video_titles():
    raw = '勇敢爱【歌词】- Mi2【不知不觉我爱上了他，想方法去表达，勇气你在哪】'
    guess = media.suggest_song({'title': raw, 'channel': 'JLIM23 Music Channel'})
    assert (guess['title'], guess['artist']) == ('勇敢爱', 'Mi2')
    guess = media.suggest_song({'title': '周杰伦 Jay Chou【晴天 Sunny Day】Official MV', 'channel': 'x'})
    assert (guess['title'], guess['artist']) == ('晴天 Sunny Day', '周杰伦 Jay Chou')
    guess = media.suggest_song({
        'title': '趙雷 我記得 『我記得我們曾是戀人，後來戰爭爆發，直到收不到你的信。』♪【動態歌詞/PinyinLyrics】#youtube #赵雷 #动态歌词lyrics #单曲',
        'channel': 'Dr.J Music Make',
    })
    assert (guess['title'], guess['artist']) == ('我記得', '趙雷')
    guess = media.suggest_song({'title': '梁靜茹 情歌 歌詞', 'channel': '某音樂上傳頻道'})
    assert (guess['title'], guess['artist']) == ('情歌', '梁靜茹')
    guess = media.suggest_song({'title': '梁靜茹 Fish Leong 情歌 歌詞版', 'channel': '某音樂上傳頻道'})
    assert (guess['title'], guess['artist']) == ('情歌', '梁靜茹 Fish Leong')
    guess = media.suggest_song({'title': '梁靜茹 - 情歌「一整個宇宙 換一顆紅豆」【動態歌詞】', 'channel': 'Dr.J Music Make'})
    assert (guess['title'], guess['artist']) == ('情歌', '梁靜茹')
    guess = media.suggest_song({'title': '晴天 - 周杰伦', 'channel': '某上傳者'})
    assert (guess['title'], guess['artist']) == ('晴天', '周杰伦')
    guess = media.suggest_song({'title': '阿拉斯加海灣 - 藍心羽【動態歌詞】', 'channel': 'Dreamer Music'})
    assert (guess['title'], guess['artist']) == ('阿拉斯加海灣', '藍心羽')
    # Never fall back to a generic YouTube uploader channel when no singer is present.
    guess = media.suggest_song({'title': '《情歌》【動態歌詞】', 'channel': 'Dr.J Music Make'})
    assert (guess['title'], guess['artist']) == ('情歌', '')
    guess = media.suggest_song({'title': '《情歌》', 'channel': '梁靜茹 - Topic'})
    assert (guess['title'], guess['artist']) == ('情歌', '梁靜茹')


ALASKA = '藍心羽 - 阿拉斯加海灣【原唱：菲道爾】【動態歌詞】「上天啊 難道你看不出我很愛她...」♪'


@pytest.mark.parametrize(('video', 'title', 'artist', 'original'), [
    # A cover: the singer heard, and who sang it first.
    ({'title': ALASKA, 'description': '作詞：菲道爾/李康寧\n作曲：菲道爾'}, '阿拉斯加海灣', '藍心羽', '菲道爾'),
    ({'title': '阿拉斯加海灣 - 藍心羽（原唱 菲道爾）'}, '阿拉斯加海灣', '藍心羽', '菲道爾'),
    ({'title': '晴天（原唱：周杰倫）- 小夏'}, '晴天', '小夏', '周杰倫'),
    ({'title': '小夏《晴天》原唱：周杰倫 Jay Chou Official MV'}, '晴天', '小夏', '周杰倫 Jay Chou'),
    ({'title': '單依純 - 永不失聯的愛 | 原唱：周興哲 | 純享版'}, '永不失聯的愛', '單依純', '周興哲'),
    ({'title': '周深 - 大魚 (cover 雙笙)'}, '大魚', '周深', '雙笙'),
    ({'title': '周杰倫 - 晴天 (Cover by 小夏)'}, '晴天', '小夏', '周杰倫'),
    ({'title': '梁靜茹 - 情歌', 'description': '演唱：梁靜茹\n原唱：某歌手'}, '情歌', '梁靜茹', '某歌手'),
    ({'title': '《晴天》【翻唱：小夏】', 'description': '原唱：周杰倫'}, '晴天', '小夏', '周杰倫'),
    ({'title': 'x', 'track': '大魚', 'artist': '周深', 'description': '原唱：雙笙'}, '大魚', '周深', '雙笙'),
    # The original recording: nothing to add, and the other way of writing the name is the same person.
    ({'title': '周杰伦 - 晴天【原唱：周杰倫】'}, '晴天', '周杰伦', None),
    ({'title': '林憶蓮 Sandy Lam - 至少還有你', 'description': '原唱：林憶蓮'}, '至少還有你', '林憶蓮 Sandy Lam', None),
    ({'title': '阿拉斯加海灣【原唱：菲道爾】【動態歌詞】'}, '阿拉斯加海灣', '菲道爾', None),
    ({'title': '《阿拉斯加海灣》原唱：菲道爾 完整版'}, '阿拉斯加海灣', '菲道爾', None),
    # Nobody is named as the first singer, so nobody is put down as one.
    ({'title': '小夏 - 晴天（翻唱版）'}, '晴天', '小夏', None),
    ({'title': '晴天（cover by 小夏）'}, '晴天', '小夏', None),
    ({'title': '《晴天》【翻唱 小夏】'}, '晴天', '小夏', None),
    ({'title': '嘉宾 - 张远「我放下所有回忆 来成全你的爱情」【动态歌词/Moonlight Tunes】'}, '嘉宾', '张远', None),
])
def test_a_cover_names_its_singer_and_the_original_singer(video, title, artist, original):
    guess = media.suggest_song({'channel': 'Angelic Music World', **video})
    assert (guess['title'], guess['artist'], guess.get('original_artist')) == (title, artist, original)


def test_an_uploaded_cover_names_both_singers():
    assert media.suggest_from_file('藍心羽 - 阿拉斯加海灣(原唱：菲道爾).mp3', {}) == {
        'title': '阿拉斯加海灣', 'artist': '藍心羽', 'original_artist': '菲道爾'}


def test_a_job_from_before_names_the_singer_of_the_cover(tmp_path):
    store = jobs.Store(tmp_path)
    saved = {'title': '阿拉斯加海灣', 'artist': '菲道爾', 'composer': '菲道爾'}
    store.save({'id': 'old', 'created_at': 1, 'video': {'title': ALASKA, 'suggestion': saved}})
    store.save({'id': 'plain', 'created_at': 2, 'video': {'title': '晴天 - 周杰伦', 'suggestion': {'title': '晴天', 'artist': '周杰伦'}}})
    wanted = {**saved, 'artist': '藍心羽', 'original_artist': '菲道爾'}
    assert store.get('old')['video']['suggestion'] == wanted
    assert [job['video']['suggestion']['artist'] for job in store.list()] == ['周杰伦', '藍心羽']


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
    assert main.relay_keys() == {
        'claude-opus-5-5': None,
        'gemini-4-argon': 'gemini-secret',
        'gemini-4-carbon': 'gemini-secret',
        'gemini-4-hydrogen': 'gemini-secret',
    }
    monkeypatch.setenv('WORKBENCH_RELAY_KEY', 'shared-secret')
    assert main.relay_keys() == {
        'claude-opus-5-5': 'shared-secret',
        'gemini-4-argon': 'gemini-secret',
        'gemini-4-carbon': 'gemini-secret',
        'gemini-4-hydrogen': 'gemini-secret',
    }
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
        assert flags == {
            'claude-opus-5-5': (False, 'WORKBENCH_OPUS_KEY'),
            'gemini-4-argon': (True, 'WORKBENCH_GEMINI_KEY'),
            'gemini-4-carbon': (True, 'WORKBENCH_GEMINI_KEY'),
            'gemini-4-hydrogen': (True, 'WORKBENCH_GEMINI_KEY'),
            'rules': (False, None),
        }
        assert 'secret' not in body.text
        env.write_text('# saved while the workbench runs\nWORKBENCH_OPUS_KEY="opus-from-file"\n', encoding='utf-8')
        assert client.get('/api/workbench/health').json()['arrangers'][0]['key']  # No restart needed.
        assert main.app.state.runner.relay_keys()['claude-opus-5-5'] == 'opus-from-file'
