"""Two-hand piano scores: which notes get into them, whether hands can play them, and that the files say the same."""
import collections
import json
import xml.etree.ElementTree as ET

import mido
import pytest

from workbench import piano_arrange as pa
from workbench import piano_export
from workbench.analysis import analyse

CHORDS = [(48, (60, 64, 67)), (45, (57, 60, 64)), (41, (57, 60, 65)), (43, (59, 62, 67))]


def note(start, length, pitch, instrument='piano', velocity=70):
    return {'start': start, 'end': start+length, 'pitch': pitch, 'instrument': instrument, 'velocity': velocity}


def band(bars=16, beat=.5):
    """A sung tune over a bass and block chords at 120 BPM."""
    notes = []
    for bar in range(bars):
        at = bar*4*beat
        low, chord = CHORDS[bar % 4]
        for i in range(4):
            notes.append(note(at+i*beat, beat*.9, 72+(0, 2, 4, 7)[(i+bar) % 4], 'voice'))
            notes.append(note(at+i*beat, beat*.9, low-12, 'electric_bass'))
            notes.append(note(at+i*beat, .1, 36, 'drums'))
        for i in (0, 2):
            notes.extend(note(at+i*beat, beat*1.9, p) for p in (low, *chord))
    return notes


def transkun(notes):
    pedals = [{'start': 0., 'end': 1.9}]
    return {'stem': {'notes': [n for n in notes if n['instrument'] == 'piano'], 'pedals': pedals},
            'mix': {'notes': [dict(n, instrument='piano') for n in notes if n['instrument'] != 'drums'], 'pedals': pedals}}


def made(mode, notes=None):
    notes = notes or band()
    analysis = analyse(notes)
    return pa.make(mode, notes, transkun(notes), analysis, '测试曲')


@pytest.mark.parametrize('mode', pa.MODES)
def test_scores_are_plain_json_when_the_beats_come_from_the_recording(mode):
    np = pytest.importorskip('numpy')
    notes = band()
    analysis = analyse(notes)
    analysis['beats'] = list(np.arange(len(analysis['beats']))*60/analysis['bpm']+analysis['t0'])
    analysis.update(bpm=np.float64(analysis['bpm']), step_seconds=np.float64(60/analysis['bpm']/4))
    score, report = pa.make(mode, notes, transkun(notes), analysis, '')
    json.dumps([score, report])


def by_hand(score, hand):
    return [n for n in score['notes'] if n['hand'] == hand]


@pytest.mark.parametrize('mode', pa.MODES)
def test_both_kinds_are_playable_and_complete(mode):
    score, report = made(mode)
    assert score['format'] == 'piano-score-v1' and report['problems'] == []
    assert len(score['chords']) == score['bars']*2
    assert by_hand(score, 'L') and by_hand(score, 'R')
    for n in score['notes']:
        assert set(n) == set(pa.NOTE_FIELDS) and n['steps'] >= 1 and 1 <= n['velocity'] <= 127
        assert 0 <= n['step'] and n['step']+n['steps'] <= score['bars']*16


def test_the_solo_arrangement_carries_the_sung_tune_in_the_right_hand():
    score, _ = made('solo')
    tune = [n for n in score['notes'] if n['role'] == 'melody' and n['source'] == 'voice']
    assert len(tune) >= 60 and all(n['hand'] == 'R' for n in tune)
    assert [n['pitch'] % 12 for n in tune[:4]] == [0, 2, 4, 7]
    assert any(n['role'] == 'bass' and n['source'] == 'electric_bass' for n in by_hand(score, 'L'))


def test_the_original_score_keeps_only_the_piano():
    score, report = made('original')
    assert {n['pitch'] for n in score['notes']} <= {p for low, chord in CHORDS for p in (low, *chord)}
    assert report['source']['source'] == 'stem'
    assert score['pedals'] and score['pedals'][0]['step'] == 0


def test_singing_that_leaks_into_the_piano_stem_is_left_out():
    notes = band()
    piano = transkun(notes)
    leaked = [dict(n, instrument='piano', velocity=60) for n in notes if n['instrument'] == 'voice']
    piano['stem'] = dict(piano['stem'], notes=piano['stem']['notes']+leaked)
    kept, _, report = pa.piano_notes(notes, piano)
    assert report['removed'] >= .9*len(leaked)
    assert all(n['pitch'] < 72 for n in kept)


def test_a_solo_piano_recording_uses_the_mix():
    notes = [n for n in band() if n['instrument'] == 'piano']
    assert pa.piano_notes(notes, transkun(notes))[2]['source'] == 'mix'


def test_a_song_without_a_piano_says_so_but_still_makes_a_solo():
    notes = [dict(n, instrument='acoustic_guitar') if n['instrument'] == 'piano' else n for n in band()]
    piano = {'stem': {'notes': [], 'pedals': []}, 'mix': {'notes': [], 'pedals': []}}
    analysis = analyse(notes)
    with pytest.raises(pa.PianoError, match='没有足够的钢琴'):
        pa.make('original', notes, piano, analysis, '')
    score, report = pa.make('solo', notes, piano, analysis, '')
    assert report['problems'] == [] and by_hand(score, 'L')


def test_hands_split_a_wide_texture_without_overstretching():
    notes = []
    for i in range(32):
        notes.extend({'step': i*2, 'steps': 2, 'pitch': p, 'velocity': 60} for p in (36, 43, 48, 67, 72, 76))
    for n in pa.split_hands(notes):
        assert n['hand'] == ('L' if n['pitch'] < 60 else 'R')


def test_the_check_catches_what_a_hand_cannot_do():
    def score(*notes):
        return {'bpm': 120, 't0': 0., 'bars': 1, 'notes': [dict(zip(('step', 'steps', 'pitch', 'hand'), n)) for n in notes]}
    kinds = lambda *notes: {p[0] for p in pa.check(score(*notes))}
    assert kinds((0, 4, 60, 'R'), (0, 4, 64, 'R')) == set()
    assert 'span' in kinds((0, 4, 60, 'R'), (0, 4, 76, 'R'))
    assert 'span' in kinds((0, 8, 60, 'R'), (4, 4, 80, 'R'))  # Still held when the next one is struck.
    assert 'fingers' in kinds(*((0, 4, p, 'R') for p in range(60, 66)))
    assert 'overlap' in kinds((0, 8, 60, 'R'), (4, 4, 60, 'L'))
    assert 'jump' in kinds((0, 1, 40, 'L'), (1, 1, 70, 'L'))


def test_notation_fills_every_bar_and_keeps_ties_together():
    score, _ = made('solo')
    for hand in 'RL':
        bars = pa.measures(score, hand)
        assert len(bars) == score['bars']
        for bar in bars:
            at = 0
            for start, length, _, _ in bar:
                assert start == at
                at += length
            assert at == 16
        struck = collections.Counter()
        tied = False
        for bar in bars:
            for start, length, pitches, onward in bar:
                if pitches and not tied:
                    struck[len(pitches)] += 1
                tied = onward
        assert sum(struck.values()) == len({n['step'] for n in by_hand(score, hand)})


@pytest.mark.parametrize('count,pitch,expected', [(0, 61, ('C', 1, 4)), (-3, 63, ('E', -1, 4)), (4, 68, ('G', 1, 4)),
                                                  (-5, 59, ('B', 0, 3)), (6, 65, ('E', 1, 4)), (-6, 59, ('C', -1, 4))])
def test_pitches_are_spelled_by_the_key(count, pitch, expected):
    assert pa.speller(count)(pitch) == expected


@pytest.mark.parametrize('count', range(-6, 7))
def test_spelling_always_returns_the_same_key(count):
    for pitch in range(21, 109):
        letter, alter, octave = pa.speller(count)(pitch)
        assert 12*(octave+1)+pa.NATURAL['CDEFGAB'.index(letter)]+alter == pitch


@pytest.mark.parametrize('mode', pa.MODES)
def test_the_musicxml_has_full_bars_and_the_scores_notes(mode, tmp_path):
    score, _ = made(mode)
    piano_export.export(tmp_path, score, '作曲 & 人')
    root = ET.fromstring((tmp_path/'piano.musicxml').read_text(encoding='utf-8'))
    assert root.findtext('.//creator') == '作曲 & 人'
    bars = root.findall('.//measure')
    assert len(bars) == score['bars']
    attacks = {'1': set(), '2': set()}
    for number, bar in enumerate(bars):
        lengths, at = collections.Counter(), 0
        for item in bar:
            if item.tag == 'backup':
                at -= int(item.findtext('duration'))
            if item.tag != 'note':
                continue
            staff, length = item.findtext('staff'), int(item.findtext('duration'))
            start = at-length if item.find('chord') is not None else at
            if item.find('chord') is None:
                lengths[staff] += length
                at += length
            pitch = item.find('pitch')
            if pitch is not None and not any(t.get('type') == 'stop' for t in item.findall('tie')):
                midi = 12*(int(pitch.findtext('octave'))+1)+pa.NATURAL['CDEFGAB'.index(pitch.findtext('step'))]+int(pitch.findtext('alter') or 0)
                attacks[staff].add((number*16+start, midi))
        assert lengths == {'1': 16, '2': 16}
    for staff, hand in (('1', 'R'), ('2', 'L')):
        assert attacks[staff] == {(n['step'], n['pitch']) for n in by_hand(score, hand)}
    names = [c for i, c in enumerate(score['chords']) if not i or c != score['chords'][i-1]]
    assert len(root.findall('.//harmony')) == len(names)


@pytest.mark.parametrize('mode', pa.MODES)
def test_the_midi_files_hold_exactly_the_scores_notes(mode, tmp_path):
    score, _ = made(mode)
    piano_export.export(tmp_path, score)
    def read(name):
        found = []
        for track in mido.MidiFile(tmp_path/name).tracks:
            at, down = 0, {}
            for message in track:
                at += message.time
                if message.type == 'note_on' and message.velocity:
                    assert message.note not in down
                    down[message.note] = at
                elif message.type == 'note_off':
                    start = down.pop(message.note)
                    found.append((start//120, (at-start)//120, message.note))
            assert not down
        return sorted(found)
    expected = lambda hands: sorted((n['step'], n['steps'], n['pitch']) for n in score['notes'] if n['hand'] in hands)
    assert read('piano.mid') == expected('RL')
    assert read('right.mid') == expected('R')
    assert read('left.mid') == expected('L')
