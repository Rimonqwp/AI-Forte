import copy
from collections import Counter, defaultdict
from itertools import groupby

import pytest

pytest.importorskip('guitarpro')
pytest.importorskip('mido')
from cloud.harmony import TUNING, parse_chord
from workbench import jobs, singalong


def score():
    # A pickup, a short instrumental answer after the first line, and an outro.
    events = []
    for step, length, source in [(2, 3, 'acoustic_piano'), (8, 5, 'acoustic_guitar'), (10, 4, 'voice'),
                                 (18, 8, 'voice'), (31, 5, 'acoustic_piano'), (42, 6, 'voice'),
                                 (52, 4, 'acoustic_guitar')]:
        events.append(dict(step=step, steps=length, role='melody', source=source, pitch=69, string=1, fret=3))
    return dict(events=events, capo=2, bpm=120, t0=-.25, step_seconds=.125, bars=4, chords=['Dm'] * 8,
                beats=[-.25, .25, .75, 1.35, 1.95, 2.55, 3.15, 3.75, 4.35, 5., 5.6, 6.2, 6.8, 7.4, 8., 8.6, 9.2])


def recording(tab):
    def time(step):
        beat, part = divmod(step, 4)
        return tab['beats'][beat] + part / 4 * (tab['beats'][beat+1] - tab['beats'][beat])

    def note(a, b, pitch, instrument):
        return dict(start=time(a), end=time(b), pitch=pitch, instrument=instrument)

    notes = [note(2, 3, 77, 'voice'), note(10, 14, 77, 'voice'), note(18, 26, 77, 'voice'),
             note(42, 48, 77, 'voice')]
    # Clear D major, despite the sung F natural and a stale D minor label. Then a rest and G.
    for start, end, pitches in [(8, 16, (50, 54, 57)), (16, 22, (50, 54, 57)), (40, 48, (43, 47, 50))]:
        for pitch in pitches:
            notes.append(note(start, end, pitch, 'acoustic_piano'))
        notes.append(note(start, end, pitches[0] - 12, 'electric_bass'))
    notes += [note(14, 16, 69, 'acoustic_guitar'), note(14, 16, 36, 'drums')]
    return notes


@pytest.mark.parametrize('style', ['auto', 'strum', 'arpeggio'])
def test_mid_bar_entrance_instrumental_answer_and_capo(style):
    tab = score()
    original = copy.deepcopy(tab)
    version = singalong.make_tab(tab, recording(tab), style)
    assert tab == original
    assert [(s['step'], s['kind']) for s in version['sections']] == [
        (0, 'intro'), (10, 'vocal'), (26, 'interlude'), (42, 'vocal'), (48, 'outro')]
    lead = [e for e in version['events'] if e['role'] == 'melody']
    assert lead == [original['events'][0], dict(original['events'][1], steps=2),
                    original['events'][4], original['events'][6]]
    assert version['chords'][1:3] == ['D', 'D'] and version['shape_chords'][1:3] == ['C', 'C']
    assert version['chords'][5] == 'G' and version['shape_chords'][5] == 'F'
    assert not {1, 2, 5}.intersection(version['estimated_halves'])
    accompaniment = [e for e in version['events'] if e['source'] == 'accompaniment']
    assert accompaniment and all(e['steps'] > 0 for e in accompaniment)
    for e in accompaniment:
        assert e['pitch'] == TUNING[6-e['string']] + tab['capo'] + e['fret']
        assert e['pitch'] % 12 in parse_chord(version['chords'][e['step']//8])['tones']
        assert (10 <= e['step'] < e['step']+e['steps'] <= 22 or 42 <= e['step'] < e['step']+e['steps'] <= 48)
    for _, group in groupby(sorted(accompaniment, key=lambda e: (e['string'], e['step'])), key=lambda e: e['string']):
        notes = list(group)
        assert all(a['step'] + a['steps'] <= b['step'] for a, b in zip(notes, notes[1:]))
    if style == 'strum':
        stroke = sorted((e for e in accompaniment if e['step'] == 12), key=lambda e: e['strum_order'])
        strings = [e['string'] for e in stroke]
        assert len(strings) == 3 and all(e['strum'] == 'down' for e in stroke)
        assert strings == sorted(strings, reverse=True)
        assert not any(e['step'] == 14 for e in accompaniment)
    else:
        assert all('strum' not in e for e in accompaniment)
        assert len({e['step'] for e in accompaniment}) == len(accompaniment)
        assert len({e['string'] for e in accompaniment if 10 <= e['step'] < 22}) >= 3


def test_no_voice_and_legacy_tab_without_stems():
    tab = score()
    instrumental = [n for n in recording(tab) if n['instrument'] != 'voice']
    version = singalong.make_tab(tab, instrumental, 'strum')
    assert version['events'] == tab['events'] and version['sections'] == []
    assert version['accompaniment_notice']
    legacy = singalong.make_tab(tab, None, 'strum')
    assert legacy['sections'][1] == {'step': 10, 'kind': 'vocal', 'texture': 'brush'}
    assert legacy['chords'] == tab['chords'] and 1 in legacy['estimated_halves']
    assert any(e.get('strum') for e in legacy['events'])
    for event in tab['events']:
        event.pop('source')
    assert singalong.make_tab(tab, None, 'strum')['events'] == tab['events']


def test_breaths_bleed_and_instrumental_fills():
    assert singalong.sung_phrases([(1, 2), (9, 14), (21, 28), (37, 38)], set()) == [(9, 28)]
    assert singalong.sung_phrases([(10, 14), (17, 22)], {15}) == [(10, 14), (17, 22)]
    assert singalong.sung_phrases([(1, 2)] * 5, set()) == []


def test_ballad_form_requires_a_sustained_lift_and_allows_a_quiet_return():
    band = [False] * 4 + [True] * 12
    form = [{'bars': [1, 4], 'note': '副歌首段，只有钢琴'}, {'bars': [5, 6], 'note': '主歌'},
            {'bars': [7, 8], 'note': '预副歌准备进入副歌'}, {'bars': [9, 12], 'note': '副歌再起'},
            {'bars': [13, 14], 'note': '转调高潮'}, {'bars': [15, 16], 'note': '尾奏收束'}]
    hints = singalong.section_hints(16, form)
    assert singalong.bar_textures('auto', band, hints, 0) == (
        ['picked'] * 8 + ['brush'] * 4 + ['lift'] * 2 + ['picked'] * 2)
    # Without section notes a busy opening or just one drum fill cannot manufacture a chorus.
    assert set(singalong.bar_textures('auto', [True]*16, [None]*16, 0)) == {'picked'}
    assert set(singalong.bar_textures('auto', [False]*8+[True]+[False]*7, [None]*16, 0)) == {'picked'}
    assert singalong.bar_textures('auto', band, [None]*16, 0) == ['picked']*4 + ['brush']*12


def test_dense_band_onsets_cannot_turn_into_a_wall_of_sweeps():
    _, shape = singalong.chord_shape('G', 0)
    every_step = set(range(64))
    for texture, expected in [('picked', []), ('brush', [2, 2, 2, 2]), ('lift', [2, 2, 2, 3])]:
        # Even gaps and chord changes that split a bar into many spans cannot restart the brush pattern.
        events = [e for start in range(0, 64, 2) for e in singalong.play_chord(
            start, start+2, shape, texture, 0, 0, every_step)]
        strokes = [e for e in events if e.get('strum_order') == 0]
        assert [len(list(g)) for _, g in groupby(strokes, key=lambda e: e['step']//16)] == expected
        assert max((len(list(g)) for _, g in groupby(events, key=lambda e: e['step'])), default=0) <= 4
        if texture == 'lift':
            up = sorted((e for e in events if e.get('strum') == 'up'), key=lambda e: e['strum_order'])
            assert len(up) == 3 and all(e['step'] == 62 for e in up)
            assert up[0]['string'] < up[-1]['string'] and up[0]['gain'] < strokes[0]['gain']


@pytest.mark.parametrize('transpose', [0, 2, 6])
def test_harmonic_rhythm_and_descending_bass_are_transposable(transpose):
    # A quiet C–Am–F–G verse, then C–G/B–Am–Gsus4–F. The loud upper notes by
    # themselves suggest different chords. A short low pickup is not a bass change.
    halves = [
        ({0: 8, 4: 8, 7: 8}, {0: 8}), ({7: 8}, {9: .03}),
        ({9: 8, 0: 4, 4: 4}, {9: 8}), ({7: 5, 0: 2}, {}),
        ({5: 8, 4: 8, 9: 8}, {5: 8}), ({5: 8, 9: 4, 0: 4}, {5: 8}),
        ({7: 8, 0: 4}, {7: 8}), ({7: 8, 11: 6, 2: 6}, {7: 8}),
        ({0: 8, 4: 8, 7: 8}, {0: 8}), ({11: 12, 4: 7, 7: 7, 2: 3}, {11: 8}),
        ({9: 8, 0: 8, 4: 8}, {9: 8}), ({7: 14, 0: 10, 4: 5}, {7: 8}),
        ({5: 8, 9: 8, 0: 8}, {5: 8}), ({5: 8, 9: 8, 0: 8}, {5: 8}),
        ({0: 8}, {}), ({0: 4}, {}),
    ]
    chroma, bass = defaultdict(Counter), defaultdict(Counter)
    for h, (pitches, lows) in enumerate(halves):
        for table, values in ((chroma, pitches), (bass, lows)):
            table[h] = Counter({(pc + transpose) % 12: weight for pc, weight in values.items()})
    labels, estimated = singalong.chord_chart(chroma, bass, [''] * len(halves))
    expected = ['C', 'C', 'Am', 'Am', 'F', 'F', 'G', 'G', 'C', 'G/B', 'Am', 'Gsus4', 'F', 'F']
    assert labels[-2:] == ['', '']
    for label, target in zip(labels, expected):
        actual, reference = parse_chord(label), parse_chord(target)
        assert actual['quality'] == reference['quality']
        assert actual['root'] == (reference['root'] + transpose) % 12
        assert actual['bass'] == (reference['bass'] + transpose) % 12
        _, shape = singalong.chord_shape(label, 4)
        assert shape[0][2] % 12 == actual['bass']
        assert {pitch % 12 for _, _, pitch in shape} == actual['tones']
    assert 0 not in estimated


def test_slow_picking_rings_in_time_and_leaves_room_at_the_end_of_each_bar():
    _, shape = singalong.chord_shape('F#', 4)
    events = singalong.play_chord(0, 32, shape, 'picked', 0, 0, set(range(32)), 68)
    by_step = {e['step']: e for e in events}
    assert sorted(by_step) == [0, 2, 4, 8, 10, 12, 16, 18, 20, 22, 26, 28]
    assert all('strum' not in e for e in events)
    assert by_step[0]['steps'] == 16 and by_step[0]['gain'] > by_step[2]['gain']
    assert by_step[2]['string'] > by_step[4]['string'] > by_step[8]['string']
    assert by_step[8]['string'] < by_step[10]['string'] < by_step[12]['string']


def test_transcribed_one_beat_chords_are_played_and_keep_the_brush_limit():
    tab = dict(capo=0, bpm=60, t0=0, step_seconds=.25, bars=2, chords=['C']*4, events=[])
    notes = [dict(instrument='voice', pitch=72, start=0, end=8)]
    for beat, label in enumerate(['F']*4 + ['C', 'G/B', 'Am', 'G']):
        chord = parse_chord(label)
        notes.extend(dict(instrument='acoustic_piano', pitch=60+pc, start=beat, end=beat+1)
                     for pc in chord['tones'])
        notes.append(dict(instrument='electric_bass', pitch=36+chord['bass'], start=beat, end=beat+1))
    picked = singalong.make_tab(tab, notes, 'auto')
    assert picked['chords'] == ['F', 'F', 'C', 'Am']
    assert picked['beat_chords'] == [dict(step=20, chord='G/B', shape='G/B'), dict(step=28, chord='G', shape='G')]
    for beat, label in enumerate(['C', 'G/B', 'Am', 'G'], start=4):
        played = [e for e in picked['events'] if beat*4 <= e['step'] < beat*4 + 4]
        chord = parse_chord(label)
        assert [e['step'] for e in played] == [beat*4, beat*4+2]
        assert played[0]['pitch'] % 12 == chord['bass']
        assert played[1]['pitch'] % 12 in chord['tones'] - {chord['bass']}
        assert all(e['step']+e['steps'] <= beat*4+4 for e in played)
    brushed = singalong.make_tab(tab, notes, 'strum')
    assert [e['step'] for e in brushed['events'] if e.get('strum_order') == 0] == [4, 12, 20, 28]


def test_saved_job_endpoint_uses_corrected_notes_and_serves_both_styles(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from workbench import main
    store = jobs.Store(tmp_path)
    monkeypatch.setattr(jobs, 'Store', lambda: store)
    tab = score()
    job_id = 'oldsong'
    folder = store.folder(job_id)
    store.save({'id': job_id, 'state': 'done', 'created_at': 0})
    jobs.write_json(folder/'arrangement/final/tab.json', tab)
    jobs.write_json(folder/'transcription/notes.json', {'notes': []})
    jobs.write_json(folder/'transcription/timed_notes.json', {'notes': recording(tab)})
    url = f'/api/workbench/jobs/{job_id}/accompaniment'
    with TestClient(main.app) as client:
        assert client.get(url).json()['sections'][1]['texture'] == 'picked'
        for style in ('auto', 'strum', 'arpeggio'):
            response = client.get(url, params={'style': style})
            assert response.status_code == 200
            assert response.json()['sections'][1]['step'] == 10
        assert client.get(url, params={'style': 'unknown'}).status_code == 422
        store.update(job_id, lambda j: j.update(state='running'))
        assert client.get(url).status_code == 409
        assert client.get('/api/workbench/jobs/missing/accompaniment').status_code == 404
    assert jobs.read_json(folder/'arrangement/final/tab.json') == tab
