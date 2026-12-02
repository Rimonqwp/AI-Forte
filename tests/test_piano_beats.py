import numpy as np
import pytest

from workbench import piano_arrange as pa, piano_beats, piano_levels
from workbench.analysis import analyse

STEADY = .5
FREE = [.62, .6, .58, .57, .6, .63, .59, .58, .6, .61, .57, .6, .58, .62, .6, .6]  # Four bars played freely.


def note(start, length, pitch, instrument='piano', velocity=70):
    return {'start': round(start, 4), 'end': round(start+length, 4), 'pitch': pitch, 'instrument': instrument, 'velocity': velocity}


def song(bars=24):
    """Four bars of free solo piano, then a singer over a steady band. (notes, the beats as they are played)"""
    beats = [1.]
    for length in FREE:
        beats.append(beats[-1]+length)
    while len(beats) <= (4+bars)*4:
        beats.append(beats[-1]+STEADY)
    notes = []
    for bar in range(4):
        for i in range(4):
            at, length = beats[bar*4+i], beats[bar*4+i+1]-beats[bar*4+i]
            notes.append(note(at, length, (72, 76, 79, 74)[(i+bar) % 4], velocity=45))
            # Few notes in some of the bars, and softly.
            if bar % 2:
                notes.append(note(at, length, (36, 43, 48, 43)[i], velocity=25))
                notes.append(note(at+length/2, length/2, 52, velocity=25))
    for bar in range(4, 4+bars):
        low = (36, 41, 43, 45)[bar % 4]
        for i in range(4):
            at = beats[bar*4+i]
            notes += [note(at, .45, 72+(0, 2, 4, 7)[(i+bar) % 4], 'voice'), note(at, .45, low-12, 'electric_bass'), note(at, .1, 36, 'drums')]
        for i in (0, 2):
            notes += [note(beats[bar*4+i], .9, p) for p in (low, low+16, low+19)]
    return notes, beats


def heard(beats):
    return {'model': 'SheetSage2-Refined', 'beats': beats, 'downbeats': beats[::4]}


def grid(beats, front=0.):
    """The steady grid as the tracker runs it back through the introduction."""
    at = [beats[16]+n*STEADY for n in range(-20, len(beats)-16+4)]
    return {'bpm': 120., 't0': at[0], 'beats': at}


def test_a_free_introduction_gets_the_beats_it_is_played_on():
    notes, beats = song()
    changes = piano_beats.follow(grid(beats), heard(beats), notes)
    assert np.abs(np.array(changes['beats'][:len(beats)])-beats).max() < .002
    assert changes['t0'] == pytest.approx(1.) and not changes['beat_model']['bar_moved']
    assert [round(t) for t in changes['beat_model']['passages'][0]] == [1, round(beats[16])]


def test_a_model_that_counts_in_halves_means_the_same_beats():
    notes, beats = song()
    halves = {'beats': beats[::2], 'downbeats': beats[::8]}
    changes = piano_beats.follow(grid(beats), halves, notes)
    assert np.abs(np.array(changes['beats'][:len(beats)])-beats).max() < .03


def test_the_score_begins_with_the_bar_before_an_upbeat():
    notes, beats = song()
    changes = piano_beats.follow(grid(beats), heard(beats), [note(.4, .3, 67)]+notes)
    assert changes['beats'][4] == pytest.approx(1.) and changes['t0'] <= .4


def test_a_steady_song_keeps_its_grid_and_its_small_deviations():
    notes, beats = song()
    steady = [t for t in beats[16:]]
    analysis = {'bpm': 120., 't0': steady[0], 'beats': steady}
    wobbly = [t+(.04 if n % 7 == 3 else 0) for n, t in enumerate(steady)]
    assert piano_beats.follow(analysis, heard(wobbly), [n for n in notes if n['start'] >= steady[0]]) == {}


def test_beats_that_do_not_belong_to_the_song_change_nothing():
    notes, beats = song()
    other = list(np.arange(1., 60., .37))
    assert piano_beats.follow(grid(beats), heard(other), notes) == {}
    assert piano_beats.follow(grid(beats), {'beats': [], 'downbeats': []}, notes) == {}
    assert piano_beats.follow(grid(beats), heard([float('nan')]*40), notes) == {}
    # A passage the model counts at another speed is left to the grid.
    doubled = sorted(beats+[(a+b)/2 for a, b in zip(beats[40:48], beats[41:49])])
    changes = piano_beats.follow({'bpm': 120., 't0': beats[16], 'beats': beats[16:]}, {'beats': [t for t in doubled if t >= beats[16]], 'downbeats': beats[16::4]},
                                 [n for n in notes if n['start'] >= beats[16]])
    assert changes == {}


def test_an_extra_bar_line_inside_the_song_moves_nothing_unless_the_bars_agree():
    notes, beats = song()
    steady = beats[16:]
    # The model misses one beat of a bar: its count no longer fits the bars on both sides.
    missing = steady[:40]+steady[41:]
    found = {'beats': missing, 'downbeats': steady[::4]}
    assert piano_beats.follow({'bpm': 120., 't0': steady[0], 'beats': steady}, found, [n for n in notes if n['start'] >= steady[0]]) == {}


def test_the_bar_line_follows_a_model_that_is_nearly_sure():
    notes, beats = song()
    off = {'bpm': 120., 't0': beats[18], 'beats': beats[18:]}
    changes = piano_beats.follow(off, {'beats': beats[16:], 'downbeats': beats[16::4]}, [n for n in notes if n['start'] >= beats[18]])
    assert changes['beat_model']['bar_moved'] and changes['t0'] == pytest.approx(beats[16])


def arranged(notes, beats):
    analysis = analyse(notes)
    analysis.update(piano_beats.follow(dict(analysis, **grid(beats)), heard(beats), notes))
    keys = [n for n in notes if n['instrument'] == 'piano']
    piano = {name: {'notes': keys, 'pedals': []} for name in ('stem', 'mix')}
    mus = [n for n in notes if n['instrument'] != 'piano' or n['velocity'] > 30]  # It misses the softest notes.
    return pa.make('solo', mus, piano, analysis, '测试曲')


def test_a_piano_introduction_is_kept_as_played_in_every_bar():
    notes, beats = song()
    score, report = arranged(notes, beats)
    intro = sorted((n['step'], n['pitch']) for n in score['notes'] if n['step'] < 64)
    played = sorted((round(np.interp(n['start'], beats, np.arange(len(beats))*4)), n['pitch']) for n in notes if n['start'] < beats[16]-.01)
    assert intro == played
    assert not any(n['role'] in ('bass', 'inner') for n in score['notes'] if n['step'] < 64)
    assert any(n['role'] == 'bass' for n in score['notes'] if n['step'] >= 64)
    assert report['problems'] == []


def test_no_left_hand_is_made_up_where_the_pianist_has_none():
    notes, beats = song()
    score, _ = arranged([n for n in notes if n['start'] >= beats[16]-.01 or n['pitch'] >= 72], beats)
    assert {0, 1, 2, 3} <= piano_levels.recorded_bars(score) and 5 not in piano_levels.recorded_bars(score)
    assert not any(n['hand'] == 'L' and n['step'] < 64 for n in score['notes'])


def test_a_bar_with_a_band_is_not_the_pianos_alone():
    recorded = [{'step': 16*bar+i, 'source': 'piano'} for bar in range(6) for i in range(0, 16, 4)]
    band = [{'step': 16*3+i, 'source': 'electric_guitar'} for i in range(8)]
    assert pa.piano_alone(recorded, recorded+band, range(6)) == {0, 1, 2, 4, 5}
    assert pa.piano_alone(recorded, recorded, [0, 1, 4]) == {0, 1, 4}
    assert pa.piano_alone(recorded[:2], recorded[:2], range(6)) == set()  # A stray note is no introduction.


def test_the_piano_goes_on_under_the_upbeat_of_the_singer():
    notes, beats = song()
    upbeat = note(beats[15], beats[16]-beats[15], 84, 'voice')
    score, _ = arranged(notes+[upbeat], beats)
    last = [n for n in score['notes'] if 48 <= n['step'] < 64]
    assert any(n['pitch'] == 84 and n['step'] == 60 for n in last)
    assert {n['pitch'] for n in last if n['hand'] == 'L'} >= {36, 43}
    assert not any(n['role'] in ('bass', 'inner') for n in last)
