from workbench import lyrics


def test_align_lrc_to_tab_snaps_phrase_boundaries_and_maps_syllables_to_steps():
    # 120 BPM -> step = 0.125s, 1 bar = 2.0s.
    # Bar 2 (steps 16..31, 2.0..4.0s) has 4 vocal melody notes ("有 些 落 後").
    tab = {
        'bpm': 120.0,
        't0': 0.0,
        'bars': 4,
        'events': [
            {'step': 16, 'steps': 3, 'string': 3, 'fret': 0, 'pitch': 58, 'role': 'melody', 'source': 'voice'},
            {'step': 20, 'steps': 3, 'string': 4, 'fret': 4, 'pitch': 57, 'role': 'melody', 'source': 'voice'},
            {'step': 23, 'steps': 2, 'string': 4, 'fret': 2, 'pitch': 55, 'role': 'melody', 'source': 'voice'},
            {'step': 26, 'steps': 4, 'string': 4, 'fret': 4, 'pitch': 57, 'role': 'melody', 'source': 'voice'},
        ],
    }
    lrc = '[00:02.02] 有些落後\n[00:04.00] \n'
    aligned = lyrics.align_lrc_to_tab(lrc, tab)
    assert aligned == [
        {'step': 16, 'text': '有'},
        {'step': 20, 'text': '些'},
        {'step': 23, 'text': '落'},
        {'step': 26, 'text': '後'},
    ]


def test_extract_and_align_plain_lyrics_from_description():
    desc = (
        '🔔訂閱頻道\n'
        '▎Lyrics\n'
        '【123木頭人】\n'
        '作詞：徐潔兒\n'
        '作曲：徐潔兒\n\n'
        '猜不透\n'
        '有些落後\n'
        '▎Music Credit\n'
        '製作人：某人\n'
    )
    plain = lyrics.extract_plain_lyrics(desc)
    assert plain == ['猜不透', '有些落後']
    tab = {
        'bpm': 120.0,
        't0': 0.0,
        'bars': 4,
        'events': [
            {'step': 0, 'steps': 2, 'string': 2, 'fret': 0, 'pitch': 62, 'role': 'melody', 'source': 'voice'},
            {'step': 2, 'steps': 2, 'string': 3, 'fret': 2, 'pitch': 60, 'role': 'melody', 'source': 'voice'},
            {'step': 4, 'steps': 3, 'string': 2, 'fret': 0, 'pitch': 62, 'role': 'melody', 'source': 'voice'},
            # Breath gap (steps 7..15 silent = 1.125s)
            {'step': 16, 'steps': 3, 'string': 3, 'fret': 0, 'pitch': 58, 'role': 'melody', 'source': 'voice'},
            {'step': 20, 'steps': 3, 'string': 4, 'fret': 4, 'pitch': 57, 'role': 'melody', 'source': 'voice'},
            {'step': 23, 'steps': 2, 'string': 4, 'fret': 2, 'pitch': 55, 'role': 'melody', 'source': 'voice'},
            {'step': 26, 'steps': 4, 'string': 4, 'fret': 4, 'pitch': 57, 'role': 'melody', 'source': 'voice'},
        ],
    }
    aligned = lyrics.lyrics_for_tab(tab, {'title': '測試歌', 'description': desc}, allow_network=False)
    assert [it['text'] for it in aligned] == ['猜', '不', '透', '有', '些', '落', '後']
    assert [it['step'] for it in aligned] == [0, 2, 4, 16, 20, 23, 26]


def test_align_lrc_keeps_lines_at_their_time_when_voice_is_missing_or_fast():
    # 120 BPM -> step = 0.125s. The tab plays piano for line 1 (no sung notes), then two long sung notes
    # carry the fast six-syllable line 2.
    tab = {
        'bpm': 120.0,
        't0': 0.0,
        'bars': 4,
        'events': [
            {'step': 4, 'steps': 4, 'string': 2, 'fret': 1, 'pitch': 60, 'role': 'melody', 'source': 'piano'},
            {'step': 8, 'steps': 4, 'string': 2, 'fret': 3, 'pitch': 62, 'role': 'melody', 'source': 'piano'},
        ] + [
            {'step': s, 'steps': 8, 'string': 3, 'fret': 2, 'pitch': 57 + k, 'role': 'melody', 'source': 'voice'}
            for k, s in enumerate((32, 40) + tuple(range(48, 64, 2)))
        ],
    }
    lrc = '[00:00.50] 想你沒法\n[00:04.00] 大好きですよ\n[00:06.00] 一二三四\n[00:07.20] \n'
    aligned = lyrics.align_lrc_to_tab(lrc, tab)
    first = [it['step'] for it in aligned[:4]]
    assert [it['text'] for it in aligned[:4]] == ['想', '你', '沒', '法']
    assert first[0] == 4 and first[-1] < 32  # stays on its own time, not pushed onto line 2's notes
    fast = aligned[4:10]
    assert [it['text'] for it in fast] == list('大好きですよ')  # one syllable per step, nothing glued
    assert fast[0]['step'] == 32 and fast[-1]['step'] < 48
    assert [it['step'] for it in aligned[10:]] == [48, 50, 52, 54]


def test_align_lrc_detects_an_mv_intro_longer_than_the_fine_search():
    # 120 BPM -> step = 0.125s. Twelve sung phrases of four notes at irregular spacing start at 4.0 s in
    # the recording, while the LRC was timed to an audio cut without the 3.5 s intro.
    events, lrc = [], []
    starts = [4.0]
    for gap in (4.25, 3.0, 5.5, 3.5, 4.75, 3.25, 6.0, 4.0, 3.75, 5.25, 4.5):
        starts.append(starts[-1] + gap)
    for k, start in enumerate(starts):
        step = round(start / 0.125)
        events += [{'step': step + 2 * i, 'steps': 2, 'string': 2, 'fret': i, 'pitch': 60 + i,
                    'role': 'melody', 'source': 'voice'} for i in range(4)]
        t = start - 3.5
        lrc.append(f'[00:{int(t):02d}.{int(t * 100) % 100:02d}] 一二三四')
    tab = {'bpm': 120.0, 't0': 0.0, 'bars': 32, 'events': events}
    aligned = lyrics.align_lrc_to_tab('\n'.join(lrc) + '\n[00:55.00] \n', tab)
    assert len(aligned) == 48
    assert [it['step'] for it in aligned[:4]] == [32, 34, 36, 38]
    assert aligned[4]['step'] == round(8.25 / 0.125)
    assert aligned[-4]['step'] == round(starts[-1] / 0.125)


DESCRIPTION_WITH_BLURB = (
    '❖歌詞在下面❖\n\n阿拉斯加海灣 - 藍心羽\n\n作詞 : 菲道爾/李康寧\n作曲 : 菲道爾\n\n'
    '上天啊\n難道你看不出我很愛她\n怎麼明明相愛的兩個人\n你要拆散他們啊\n上天啊\n你千萬不要偷偷告訴她\n\n'
    '------------------------------------------------\n'
    '🎶本頻道不定期分享視頻混剪，歡迎大家關註！\n🎶如果您喜歡頻道中的視頻，請幫助傳播。謝謝！\n'
    '🎶Like, Comment, Share & Subscribe\n🎶喜歡的請分享及訂閱本頻道'
)


def test_description_lyrics_above_a_divider_win_over_the_channel_blurb():
    assert lyrics.extract_plain_lyrics(DESCRIPTION_WITH_BLURB) == [
        '上天啊', '難道你看不出我很愛她', '怎麼明明相愛的兩個人', '你要拆散他們啊', '上天啊', '你千萬不要偷偷告訴她']


def test_lrc_search_finds_the_other_script_and_the_cut_matching_the_video(tmp_path, monkeypatch):
    lrc = '\n'.join(f'[00:{20 + 8 * i:02d}.00] {line}' for i, line in enumerate(
        ['上天啊 難道你看不出我很愛他', '怎麼明明相愛的兩個人 你要拆散他們啊', '上天啊 你千萬不要偷偷告訴他', '在無數夜深人靜的夜晚']))
    item = lambda i, title, artist, duration: {'id': i, 'trackName': title, 'artistName': artist, 'duration': duration,
                                               'syncedLyrics': lrc.replace('20.00', f'{i:02d}.00')}
    results = {
        '阿拉斯加海灣 藍心羽': [],  # the uploader's Traditional spelling finds nothing
        '阿拉斯加海灣': [item(1, '阿拉斯加海灣 (劇集插曲)', '谷婭溦', 246.0), item(2, '阿拉斯加海湾', '蓝心羽', 237.0)],
        '阿拉斯加海湾 蓝心羽': [item(3, '阿拉斯加海湾', '蓝心羽', 250.0), item(4, '阿拉斯加海湾 伴奏', '蓝心羽', 250.0)],
    }
    asked = []

    class Reply:
        ok = True

        def __init__(self, body):
            self.body = body

        def json(self):
            return self.body

    def search(url, params, timeout):
        asked.append(params['q'])
        return Reply(results.get(params['q'], []))

    monkeypatch.setattr(lyrics.requests, 'get', search)
    video = {'video_id': 'F1q7LBNqgMA', 'title': '阿拉斯加海灣 - 藍心羽【動態歌詞】', 'channel': 'Dreamer Music', 'duration': 250,
             'suggestion': {'title': '阿拉斯加海灣', 'artist': '藍心羽'}, 'description': DESCRIPTION_WITH_BLURB}
    found = lyrics.fetch_synced_lrc(video, cache_dir=tmp_path)
    assert asked[:3] == ['阿拉斯加海灣 藍心羽', '阿拉斯加海灣', '阿拉斯加海湾 蓝心羽']
    assert found.startswith('[00:03.00]')  # the 250 s cut, not the 237 s one, another singer's or the karaoke track
    assert (tmp_path/'F1q7LBNqgMA-v3.json').is_file()


def test_traditional_description_accepts_a_simplified_lrc_of_the_same_song():
    plain = ['上天啊', '難道你看不出我很愛她', '怎麼明明相愛的兩個人', '你要拆散他們啊', '在無數夜深人靜的夜晚']
    same = '[00:21.00] 上天啊 难道你看不出我很爱他\n[00:29.00] 怎么明明相爱的两个人 你要拆散他们啊\n[00:37.00] 在无数夜深人静的夜晚\n'
    other = '[00:21.00] 故事的小黄花\n[00:29.00] 从出生那年就飘着\n[00:37.00] 童年的荡秋千\n[00:41.00] 随记忆一直晃到现在\n'
    assert lyrics._title_matches('阿拉斯加海湾(深情版)', '阿拉斯加海灣') and not lyrics._title_matches('晴天', '阿拉斯加海灣')
    assert lyrics._lyrics_overlap_ok(same, plain) and not lyrics._lyrics_overlap_ok(other, plain)
