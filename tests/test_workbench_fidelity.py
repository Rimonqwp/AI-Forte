"""Musical regressions for reducing a transcription to one fingerstyle guitar."""
import pytest

pytest.importorskip('guitarpro')
pytest.importorskip('mido')

from workbench import arrange  # noqa: E402


def grid():
    return arrange.Grid(80., 0., {'C': (0, 4, 7)}, 'C')


def note(g, step, pitch, length=1, instrument='acoustic_piano'):
    return {'start': g.time_of(step), 'end': g.time_of(step+length),
            'pitch': pitch, 'instrument': instrument}


def test_piano_intro_keeps_a_playable_octave_leap():
    """The F4-F5-F5 opening must not turn into three repeated F4s."""
    g = grid()
    pitches = [65, 77, 77, 72, 72, 74, 74, 72]
    notes = [note(g, i*2, pitch, 2) for i, pitch in enumerate(pitches)]
    melody, played, _ = arrange.build_melody(notes, g)
    assert [(m['step'], m['pitch']) for m in melody] == list(zip(range(0, 16, 2), pitches))
    assert not played


def test_fast_picked_run_keeps_every_sixteenth():
    """At 80 BPM a sixteenth lasts 0.1875 s, just below the old thinning threshold."""
    g = grid()
    pitches = [58, 60, 62, 63, 65, 67, 69, 70, 72, 70, 69, 67, 65, 63, 62, 60]
    notes = [note(g, step, pitch) for step, pitch in enumerate(pitches)]
    melody, played, _ = arrange.build_melody(notes, g)
    assert [(m['step'], m['pitch']) for m in melody] == list(enumerate(pitches))
    assert all(m['end'] == m['step']+1 for m in melody)
    assert not played


def test_piano_three_note_attacks_keep_the_sixteenth_melody():
    """Dense keyboard attacks must not be mistaken for repeated guitar strums."""
    g = grid()
    pitches = [72, 74, 76, 77, 79, 77, 76, 74, 72, 74, 76, 77, 79, 77, 76, 74]
    notes = [note(g, step, pitch-offset)
             for step, pitch in enumerate(pitches) for offset in (12, 7, 0)]
    melody, _, _ = arrange.build_melody(notes, g)
    assert [(m['step'], m['pitch'], m['end']) for m in melody] == [
        (step, pitch, step+1) for step, pitch in enumerate(pitches)]


@pytest.mark.parametrize('instrument', ['acoustic_piano', 'voice'])
def test_rests_between_short_notes_are_not_filled_by_melody_sustain(instrument):
    g = grid()
    notes = [note(g, step, 65, instrument=instrument) for step in range(0, 32, 4)]
    melody, _, _ = arrange.build_melody(notes, g)
    assert [(m['step'], m['end']) for m in melody] == [(step, step+1) for step in range(0, 32, 4)]


def test_piano_arpeggio_under_a_held_top_note_stays_in_the_inner_voice():
    g = grid()
    notes = [note(g, 0, 72, 8)]
    notes += [note(g, step, pitch, 2) for step, pitch in [(2, 60), (4, 64), (6, 67)]]
    notes += [note(g, step, 72, 2) for step in range(8, 24, 2)]
    melody, played, _ = arrange.build_melody(notes, g)
    assert [(m['step'], m['pitch'], m['end']) for m in melody if m['step'] < 8] == [(0, 72, 8)]
    assert [(p['step'], p['pitch'], p['end']) for p in played] == [(2, 60, 4), (4, 64, 6), (6, 67, 8)]


def test_out_of_range_instrumental_phrase_moves_together():
    """When transposition is necessary, keep the intervals within the phrase."""
    g = grid()
    pitches = [77, 89, 89, 84, 84, 86, 86, 84]
    notes = [note(g, i*2, pitch, 2) for i, pitch in enumerate(pitches)]
    melody, _, _ = arrange.build_melody(notes, g)
    assert [m['pitch'] for m in melody] == [pitch-12 for pitch in pitches]


def test_transposed_phrase_keeps_its_inner_voice_below_the_melody():
    g = grid()
    pitches = [77, 89, 89, 84, 84, 86, 86, 84]
    notes = [note(g, i*2, pitch-offset, 2)
             for i, pitch in enumerate(pitches) for offset in (5, 0)]
    melody, played, _ = arrange.build_melody(notes, g)
    assert [m['pitch'] for m in melody] == [pitch-12 for pitch in pitches]
    assert [(p['step'], p['pitch']) for p in played] == [
        (i*2, pitch-5-12) for i, pitch in enumerate(pitches)]
    assert all(inner['pitch'] < lead['pitch'] for lead, inner in zip(melody, played))


def test_original_bass_syncopation_and_non_chord_passing_note_survive():
    g = grid()
    melody = [{'step': 0, 'pitch': 72, 'end': 16, 'source': 'voice'}]
    bass = [note(g, step, pitch, length, 'electric_bass')
            for step, pitch, length in [(3, 40, 2), (7, 47, 1), (11, 48, 2)]]
    events = arrange.build_events(melody, [], ['C', 'C'], 0, bass, g)
    actual = sorted((step, e['pitch'] % 12, e['end']-step)
                    for step, group in events.items() for e in group if e['role'] == 'bass')
    assert actual == [(3, 4, 2), (7, 11, 1), (11, 0, 2)]


def test_unaccompanied_piano_pickup_gets_no_invented_bass_or_fill():
    g = grid()
    notes = [note(g, step, pitch, 2) for step, pitch in zip(range(8, 24, 2), [65, 77, 77, 72, 72, 74, 74, 72])]
    melody, played, _ = arrange.build_melody(notes, g)
    events = arrange.build_events(melody, played, ['C']*4, 0, notes, g)
    assert sorted((step, e['pitch'], e['role']) for step, group in events.items() for e in group) == [
        (step, pitch, 'melody') for step, pitch in zip(range(8, 24, 2), [65, 77, 77, 72, 72, 74, 74, 72])]


def test_optional_inner_note_does_not_cut_off_a_held_melody():
    g = grid()
    # D4 is cheapest on string 2. The later Eb4 fill also wants string 2; either omit
    # that fill or choose another legal D4 position, preserving the melody's half note.
    events = {0: [{'role': 'melody', 'pitch': 62, 'end': 8, 'source': 'voice'}],
              2: [{'role': 'fill', 'pitch': 63, 'end': 4}]}
    solved = arrange.solve(events, 0, g)
    assert solved is not None
    _, placed = solved
    arrange.resolve_sustain(placed, 0)
    melody = [e for e in placed if e['role'] == 'melody']
    assert len(melody) == 1 and melody[0]['steps'] == 8
    _, _, problems, _ = arrange.checked(placed, 0, 1, ['C', 'C'], g, 'Held melody')
    assert not problems


@pytest.mark.parametrize(('bass_fret', 'bass_steps', 'technique'), [
    (2, 10, 'hammer'), (0, 10, 'slide'), (2, 1, 'slide'),
])
def test_legato_preserves_the_release_of_a_ringing_bass(bass_fret, bass_steps, technique):
    g = grid()
    placed = [
        dict(step=0, steps=2, role='melody', string=2, fret=2, pitch=61),
        dict(step=1, steps=bass_steps, role='bass', string=5, fret=bass_fret, pitch=45+bass_fret),
        dict(step=2, steps=1, role='melody', string=2, fret=3, pitch=62),
    ]
    for e in placed:
        e.update(end=e['step']+e['steps'], tech=None, vibrato=False, source=None)
    arrange.add_legato(placed, set())
    assert placed[1]['steps'] == bass_steps
    assert placed[2]['tech'] == technique
    assert not arrange.checked(placed, 0, 1, ['C', 'C'], g, 'Ringing bass')[2]


def test_removing_ornaments_restores_sustain_but_preserves_source_rests_and_replucks():
    g = grid()
    placed = [
        dict(step=0, end=7, role='melody', string=1, fret=0, pitch=64),
        dict(step=0, end=12, role='bass', string=5, fret=0, pitch=45),
        dict(step=0, end=4, role='fill', string=3, fret=0, pitch=55),
        dict(step=4, end=6, role='ornament', string=1, fret=3, pitch=67),
        dict(step=6, end=8, role='ornament', string=5, fret=2, pitch=47),
        dict(step=8, end=10, role='bass', string=5, fret=0, pitch=45),
    ]
    for e in placed:
        e.update(tech=None, vibrato=False, source=None)
    arrange.resolve_sustain(placed, 0)
    state = dict(grid=g, capo=0, bars=1, chords=['C', 'C'], placed=placed,
                 candidates=arrange.embellishment_candidates(placed, g))
    kept = arrange.apply_selection(state, [0], 'With ornaments')['placed']
    assert [e['steps'] for e in kept[:3]] == [4, 6, 4]
    selected = arrange.apply_selection(state, [], 'Without ornaments')
    notes = [(e['role'], e['step'], e['steps']) for e in selected['data']['events']]
    assert notes == [('melody', 0, 7), ('bass', 0, 8), ('fill', 0, 4), ('bass', 8, 2)]
    assert not arrange.check(selected['data'], selected['text'])[0]


def test_quick_pinky_to_index_change_is_not_a_four_fret_hand_shift():
    g = grid()
    # Both notes can only fit string 1 at capo 0. Frets 15 and 11 can use pinky
    # and index in nearly the same hand position, even at a sixteenth-note pace.
    events = {0: [{'role': 'melody', 'pitch': 79, 'end': 1, 'source': 'acoustic_piano'}],
              1: [{'role': 'melody', 'pitch': 75, 'end': 2, 'source': 'acoustic_piano'}]}
    solved = arrange.solve(events, 0, g)
    assert solved is not None
    _, placed = solved
    assert [(e['step'], e['string'], e['fret']) for e in placed] == [(0, 1, 15), (1, 1, 11)]
    arrange.resolve_sustain(placed, 0)
    _, _, problems, _ = arrange.checked(placed, 0, 1, ['C', 'C'], g, 'Pinky to index')
    assert not problems
