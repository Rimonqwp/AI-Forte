"""The tune and the chords as SheetSage2-Refined heard them."""
import numpy as np
import pytest

from tests.test_piano_arrange import band, made, transkun
from tests.test_piano_lead import sing, song, voice
from workbench import piano_arrange, piano_chords, piano_export, piano_tune
from workbench.analysis import analyse

C_MAJOR = {0, 2, 4, 5, 7, 9, 11}


def hear(notes, seconds=None, played=(), weak=()):
    """What the model would say of these notes; weak: the ones whose start it is unsure of."""
    count = int((seconds or max(n['end'] for n in (*notes, *played))+.5)*piano_tune.RATE)
    pitch, on, vocal = np.full((count, piano_tune.KEYS+1), 1e-4), np.full(count, .01), np.full(count, .9)
    pitch[:, 0] = .95
    for n in (*notes, *played):
        a, b = round(n['start']*piano_tune.RATE), round(n['end']*piano_tune.RATE)
        pitch[a:b, 0] = .03
        pitch[a:b, n['pitch']-piano_tune.LOWEST+1] = .95
        on[a] = .12 if n in weak else .9
        if n in played:
            vocal[a:b] = .05
    return {'pitch': pitch/pitch.sum(axis=1, keepdims=True), 'on': on, 'vocal': vocal, 'offset': np.full(count, -.5)}


def same(found, notes):
    return [(n['pitch'], round(n['start'], 2)) for n in found] == [(n['pitch'], round(n['start'], 2)) for n in notes]


TUNE = voice((.4, .8, 60), (.8, 1.2, 60), (1.2, 1.6, 64), (2., 2.8, 67))


def test_the_tune_is_the_likeliest_line_with_repeated_notes():
    assert same(piano_tune.sung(hear(TUNE), TUNE), TUNE)


def test_what_instruments_play_is_told_from_what_is_sung():
    played = [dict(n, instrument='melody') for n in voice((4., 4.4, 72), (4.4, 5.2, 74))]
    heard = hear(TUNE, played=played)
    assert same(piano_tune.sung(heard, TUNE), TUNE)
    assert same(piano_tune.played(heard, TUNE), played)
    assert len(piano_tune.played(heard, [])) == 6  # Where nobody sings, instruments have all of it.


def test_a_verse_heard_an_octave_off_is_put_where_it_is_sung():
    off = [dict(n, pitch=n['pitch']+12) for n in TUNE]
    assert same(piano_tune.sung(hear(off), TUNE, sing(TUNE)), TUNE)
    assert same(piano_tune.sung(hear(off), TUNE), TUNE)  # From the transcription alone.
    leap = voice((.4, .8, 52), (.8, 1.2, 64), (1.2, 1.6, 64))  # A leap that is sung stays.
    assert same(piano_tune.sung(hear(leap), leap, sing(leap)), leap)


def test_lyrics_bring_back_syllables_the_model_was_unsure_of():
    notes, heard, lines = song()
    unsure = hear(notes, weak=[n for i, n in enumerate(notes) if i % 4 == 2])
    plain, counted = (piano_tune.sung(unsure, heard, sing(notes), C_MAJOR, given) for given in ((), lines))
    assert len(plain) < len(notes) and [n['pitch'] for n in counted] == [n['pitch'] for n in notes]


def test_a_model_that_missed_the_singer_is_not_believed():
    elsewhere = voice((10., 10.4, 60))
    assert piano_tune.sung(hear(elsewhere), TUNE) == []
    assert piano_tune.sung(hear(TUNE), []) == []


def test_what_the_model_heard_is_read_from_its_file(tmp_path):
    heard = hear(TUNE)
    np.savez_compressed(tmp_path/'tune.npz', **{k: v.astype('float16') for k, v in heard.items()})
    assert same(piano_tune.sung(piano_tune.read(tmp_path/'tune.npz'), TUNE), TUNE)
    np.savez_compressed(tmp_path/'tune.npz', **dict(heard, on=heard['on'][:-1]))
    with pytest.raises(ValueError):
        piano_tune.read(tmp_path/'tune.npz')


@pytest.mark.parametrize('label, expected', [
    ('A:maj', (9, '', (9, 1, 4), 9)), ('D:min/5', (2, 'm', (2, 5, 9), 9)), ('C#:min7', (1, 'm7', (1, 4, 8, 11), 1)),
    ('D:maj7(9)', (2, 'maj7', (2, 6, 9, 1), 2)), ('E:sus4(b7)', (4, '7sus4', (4, 9, 11, 2), 4)), ('C#:7/b7', (1, '7', (1, 5, 8, 11), 11)),
    ('Bb', (10, '', (10, 2, 5), 10)), ('G:maj(*5,b5)', (7, 'b5', (7, 11, 1), 7)), ('N', None), ('X:odd', None), ('A:unknown', None)])
def test_chord_labels_are_read(label, expected):
    assert piano_chords.parse(label) == expected


def score(**kwargs):
    notes = band()
    return piano_arrange.make('solo', notes, transkun(notes), analyse(notes), '测试曲', **kwargs)[0]


def test_borrowed_chords_and_their_bass_reach_the_score():
    plain = score()
    half = plain['step_seconds']*8
    found = score(harmony=[[0., 'C:maj'], [plain['t0']+half*4, 'F:min/b3'], [plain['t0']+half*6, 'N']])
    assert set(found['chords'][:4]) == {'C'} and set(found['chords'][4:6]) == {'Fm/G#'}
    assert found['chords'][-1] == plain['chords'][-1]  # No chord heard: as before.
    xml = piano_export.harmony('Fm/G#')
    assert '<kind>minor</kind>' in xml and '<bass-step>G</bass-step><bass-alter>1</bass-alter>' in xml
    assert '<kind>major-seventh</kind>' in piano_export.harmony('Bbmaj7')


def test_a_stray_note_neither_key_nor_chord_explains_is_left_out():
    notes = band()
    piano = transkun(notes)
    stray = {'start': 4., 'end': 4.4, 'pitch': 61, 'instrument': 'piano', 'velocity': 70}
    piano['stem']['notes'] = [*piano['stem']['notes'], stray]
    def stays(harmony):
        score = piano_arrange.make('original', notes, piano, analyse(notes), '', harmony=harmony)[0]
        return any(n['pitch'] == 61 for n in score['notes'])
    assert stays(()) and not stays([[0., 'C:maj']])
    assert stays([[0., 'C:maj'], [3.9, 'A:maj']])  # Part of the chord heard there.


def test_an_interlude_takes_the_tune_the_model_heard():
    notes = [n for n in band() if not (n['instrument'] in ('voice', 'piano') and 8 <= n['start'] < 12)]
    tune = [{'start': 8+i*.5, 'end': 8.4+i*.5, 'pitch': 76+i % 3, 'instrument': 'melody'} for i in range(8)]
    made_score = piano_arrange.make('solo', notes, transkun(notes), analyse(notes), '', tune=tune)[0]
    assert sum(n['source'] == 'melody' and n['role'] == 'melody' for n in made_score['notes']) == 8
    assert made('solo')[1]['problems'] == []
