import numpy as np
import pytest

from test_piano_beats import arranged, note, song
from workbench import piano_arrange as pa, piano_levels, piano_ring

RATE = 22050


def recording(path, notes, damped):
    """Struck strings that fade slowly, or stop within a few hundredths of a second when the key is released."""
    sf = pytest.importorskip('soundfile')
    wave = np.zeros(int((max(n['end'] for n in notes)+3)*RATE))
    for n in notes:
        t = np.arange(int(2.5*RATE))/RATE
        tone = sum(np.sin(2*np.pi*440*2**((n['pitch']-69)/12)*k*t)/k for k in (1, 2, 3))*np.exp(-t/1.2)
        if damped:
            tone *= np.where(t < n['end']-n['start'], 1., np.exp(-(t-(n['end']-n['start']))/.03))
        at = int(n['start']*RATE)
        wave[at:at+len(tone)] += .1*tone
    sf.write(path, wave, RATE)
    return path


NOTES = [note(i*.6, .4, 60+p) for i, p in enumerate((0, 4, 9, 2, 5, 11, 1, 6))]


@pytest.mark.parametrize('damped', (True, False))
def test_the_recording_tells_whether_released_notes_ring_on(tmp_path, damped):
    measured = piano_ring.measure(recording(tmp_path/'a.wav', NOTES, damped), NOTES)
    assert [{k: v for k, v in n.items() if k != 'fall'} for n in measured] == NOTES
    assert piano_ring.rings(measured) is not damped


def test_too_few_or_unclear_notes_say_nothing(tmp_path):
    again = [note(i*.4, .39, 60) for i in range(8)]  # Every release is hidden by the next attack of the same key.
    assert piano_ring.rings(piano_ring.measure(recording(tmp_path/'a.wav', again, True), again)) is None
    assert piano_ring.rings([dict(n, fall=-30.) for n in NOTES[:3]]) is None
    assert piano_ring.rings(NOTES) is None


def grid():
    return pa.arrange.Grid(120., 0., {}, '', tuple(np.arange(0, 20, .5)))


def test_a_passage_that_rings_is_pedalled_by_its_harmony():
    notes = [dict(note(i*.5, .3, 60), fall=-4.) for i in range(16)]
    chords = ['C', 'C', 'C', 'G', 'C', 'C', 'F', 'F']
    spans = pa.kept_pedals([{'step': 4, 'steps': 6}], {0, 1, 3}, notes, chords, grid())
    assert spans == [{'step': 0, 'steps': 16}, {'step': 16, 'steps': 8}, {'step': 24, 'steps': 8}, {'step': 48, 'steps': 16}]
    dry = [dict(n, fall=-30.) for n in notes]
    assert pa.kept_pedals([{'step': 4, 'steps': 6}], {0, 1}, dry, chords, grid()) == [{'step': 4, 'steps': 6}]


def test_pedal_that_was_heard_well_is_kept_across_bar_lines():
    notes = [dict(note(i*.5, .3, 60), fall=-4.) for i in range(16)]
    spans = pa.kept_pedals([{'step': 2, 'steps': 28}], {0, 1}, notes, ['C']*4, grid())
    assert spans == [{'step': 2, 'steps': 28}]
    assert pa.outside([{'step': 2, 'steps': 60}], {1}) == [{'step': 2, 'steps': 14}, {'step': 32, 'steps': 30}]


def test_a_rolled_chord_is_one_chord_and_a_run_stays_a_run():
    g = grid()
    roll = [note(.8+i*.07, 1.5, p) for i, p in enumerate((60, 63, 65, 69))]
    assert {e['step'] for e in pa.together(roll, g)} == {8}
    assert [e['steps'] for e in pa.together(roll, g)] == [g.to_step(n['end'])-8 for n in roll]
    run = [note(.8+i*.125, .12, p) for i, p in enumerate((60, 63, 65, 69))]
    assert [e['step'] for e in pa.together(run, g)] == [6, 7, 8, 9]
    short = [note(.8+i*.07, .1, p) for i, p in enumerate((60, 63, 65, 69))]
    assert len({e['step'] for e in pa.together(short, g)}) > 1
    uneven = [note(.92, .5, 48), note(.95, .5, 72)]  # On either side of the middle of a sixteenth.
    assert {e['step'] for e in pa.together(uneven, g)} == {8}


def test_a_soft_introduction_is_as_loud_as_the_song():
    notes, beats = song()
    score, _ = arranged(notes, beats)
    tune = [n['velocity'] for n in score['notes'] if n['step'] < 64 and n['pitch'] >= 72]
    assert 65 <= np.median(tune) <= 86
    soft = [n['velocity'] for n in score['notes'] if n['step'] < 64 and n['pitch'] < 60]
    assert max(soft) < min(tune)  # Still under it.


def test_no_stop_or_hold_is_added_to_a_passage_kept_as_played(monkeypatch):
    notes, beats = song()
    # A gap in the pianist's tune, which is where a stop would be put.
    notes = [n for n in notes if not (beats[6] <= n['start'] < beats[8] and n['pitch'] >= 72)]
    score, _ = arranged(notes, beats)
    kept = piano_levels.recorded_bars(score)
    assert 1 in kept
    def timing():
        return [c['step']//16 for c in piano_levels.candidates(score) if c['kind'] in ('stop', 'fermata', 'ritardando') and c['weight'] < 100]
    assert not kept & set(timing())
    monkeypatch.setattr(piano_levels, 'recorded_bars', lambda score: set())
    assert kept & set(timing())
    held = dict(score, mode='original', pedals=[{'step': 0, 'steps': score['bars']*16}])
    assert not any(c['kind'] == 'stop' for c in piano_levels.candidates(held))
