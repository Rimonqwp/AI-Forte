"""A local major/minor change requires a bass root and a sustained accompaniment third."""
import pytest

pytest.importorskip('guitarpro')
pytest.importorskip('mido')

from workbench import arrange


def note(pitch, instrument='piano', start=0., end=1.):
    return dict(start=start, end=end, instrument=instrument, pitch=pitch)


def harmony():
    return arrange.Grid(120., 0., {'D': (2, 6, 9), 'F#m': (6, 9, 1), 'G': (7, 11, 2)}, 'D')


@pytest.mark.parametrize('bass,fifth,third,expected', [(43, 62, 70, 'Gm'), (42, 61, 70, 'F#')])
def test_sustained_backing_third_changes_quality_only_in_its_own_half_bar(bass, fifth, third, expected):
    grid = harmony()
    original = grid.chords
    notes = [note(bass, 'electric_bass'), note(fifth), note(third, 'electric_guitar', end=.7)]
    chord, following = arrange.estimate_chords(notes, 1, grid)
    assert chord == expected
    assert grid.chords[chord] == (bass % 12, third % 12, fifth % 12)
    assert following == ('G' if expected == 'Gm' else 'F#m')
    assert list(original) == ['D', 'F#m', 'G']
    # Another passage on the same grid cannot select a previously borrowed chord without evidence.
    assert arrange.estimate_chords([note(bass, 'electric_bass'), note(fifth)], 1, grid) == [following] * 2
    assert grid.chords == original


@pytest.mark.parametrize('other_notes', [
    [note(70, 'voice')],                                        # Sung chromatic note.
    [note(70, name, end=.16) for name in ('piano', 'strings', 'guitar', 'brass')],  # One doubled stab.
    [note(70), note(71, 'guitar', start=.25, end=.65)],          # Both thirds are present.
])
def test_passing_doubled_or_conflicting_thirds_do_not_change_the_chord(other_notes):
    notes = [note(43, 'electric_bass'), note(67), note(62), *other_notes]
    assert arrange.estimate_chords(notes, 1, harmony()) == ['G', 'G']


def test_an_upper_triad_without_a_bass_root_does_not_change_quality():
    notes = [note(67), note(70), note(74)]
    assert arrange.estimate_chords(notes, 1, harmony()) == ['G', 'G']


def test_a_short_opening_root_over_a_different_sustained_bass_does_not_override_quality():
    notes = [note(43, 'electric_bass', end=.15), note(40, 'electric_bass', start=.15),
             note(67), note(79), note(62), note(70)]
    assert arrange.estimate_chords(notes, 1, harmony()) == ['G', 'G']
