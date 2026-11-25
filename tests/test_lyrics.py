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
