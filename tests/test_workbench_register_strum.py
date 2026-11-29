"""Register and brush-stroke regressions for a melody-led fingerstyle arrangement."""
import copy

import pytest

gp = pytest.importorskip('guitarpro')
mido = pytest.importorskip('mido')

from workbench import arrange  # noqa: E402


def melody_phrase(pitches, start=0, source='voice'):
    return [{'step': start+i*2, 'end': start+i*2+2, 'pitch': pitch, 'source': source}
            for i, pitch in enumerate(pitches)]


def test_low_vocal_phrase_moves_up_as_a_whole_without_changing_rhythm():
    melody = melody_phrase([46, 48, 50, 53, 58, 57], start=12)
    before = copy.deepcopy(melody)
    changes = arrange.arrange_voice_register(melody)

    assert [n['pitch'] for n in melody] == [n['pitch']+12 for n in before]
    assert [(n['step'], n['end']) for n in melody] == [(n['step'], n['end']) for n in before]
    assert [n['pitch'] % 12 for n in melody] == [n['pitch'] % 12 for n in before]
    assert [b['pitch']-a['pitch'] for a, b in zip(melody, melody[1:])] == [
        b['pitch']-a['pitch'] for a, b in zip(before, before[1:])]
    assert changes == [{'start_step': 12, 'end_step': 24, 'semitones': 12}]


def test_low_verse_does_not_raise_an_already_high_chorus_or_piano_intro():
    intro = melody_phrase([65, 77, 77, 72], source='acoustic_piano')
    verse = melody_phrase([46, 48, 50, 53, 58, 57], start=16)
    chorus = melody_phrase([67, 72, 74, 77, 79], start=40)
    melody = intro+verse+chorus
    original_intro, original_chorus = copy.deepcopy(intro), copy.deepcopy(chorus)

    arrange.arrange_voice_register(melody)

    assert intro == original_intro
    assert chorus == original_chorus
    assert [n['pitch'] for n in verse] == [58, 60, 62, 65, 70, 69]


def test_playable_phrase_with_a_low_pickup_keeps_its_register():
    melody = melody_phrase([49, 54, 55, 57, 61, 66, 69])
    original = copy.deepcopy(melody)
    assert arrange.arrange_voice_register(melody) == []
    assert melody == original


def test_octave_repair_keeps_the_start_and_end_of_a_new_vocal_register():
    pitches = [55, 57, 57, 55, 54, 55, 57, 56, 69, 67, 66, 67, 69, 55, 54, 52]
    melody = melody_phrase(pitches)
    assert arrange.fix_octaves(melody) == 0
    assert [n['pitch'] for n in melody] == pitches


@pytest.mark.parametrize('confirmed, expected', [(True, 74), (False, 62)])
def test_isolated_octave_jump_uses_independent_pitch_confirmation(confirmed, expected):
    pitches = [60, 62, 60, 62, 74, 62, 60, 62, 60]
    grid = arrange.Grid(120, 0, {}, '')
    notes = [dict(start=i*.25, end=(i+1)*.25, instrument='voice', pitch=p) for i, p in enumerate(pitches)]
    if confirmed:
        notes[4]['pitch_confirmed'] = True
    melody, _, info = arrange.build_melody(notes, grid)
    assert [m['pitch'] for m in melody] == pitches[:4] + [expected] + pitches[5:]
    assert info['octave_fixes'] == int(not confirmed)


def test_wide_piano_phrase_keeps_every_attack_within_a_playable_octave():
    pitches = [85, 62, 98, 97, 101, 100]
    passage = {i: {p: {'instrument': 'piano'}} for i, p in enumerate(pitches)}
    offsets = arrange.passage_octaves(passage)
    placed = [p+offsets[i] for i, p in enumerate(pitches)]
    assert placed == [61, 50, 74, 73, 77, 76]
    assert all(arrange.placements(p, 2, 'melody') for p in placed)


def stroke_group(strings=(1, 2, 3, 4), step=0):
    """An E-C-G-E chord, with the melody held longer than its inner voices."""
    frets = {1: 0, 2: 1, 3: 0, 4: 2, 5: 3, 6: 0}
    notes = []
    for string in strings:
        role = 'melody' if string == min(strings) else 'bass' if string == max(strings) else 'fill'
        length = 8 if role == 'melody' else 4 if role == 'bass' else 2
        notes.append({'step': step, 'end': step+length, 'steps': length,
                      'pitch': arrange.OPEN[string]+frets[string], 'string': string, 'fret': frets[string],
                      'role': role, 'source': 'voice' if role == 'melody' else 'acoustic_piano',
                      'tech': None, 'vibrato': False, 'strum_candidate': role == 'fill'})
    return notes


@pytest.mark.parametrize('strings', [(1, 2, 3), (1, 2, 3, 4)])
def test_strum_marks_only_the_attack_group_in_low_to_high_string_order(strings):
    notes = stroke_group(strings)
    before = copy.deepcopy(notes)

    arrange.mark_strums(notes)

    low_to_high = sorted(notes, key=lambda n: -n['string'])
    assert [n['strum'] for n in low_to_high] == ['down']*len(strings)
    assert [n['strum_order'] for n in low_to_high] == list(range(len(strings)))
    assert all(n['strum_steps'] == pytest.approx(.12) for n in notes)
    assert [(n['step'], n['pitch'], n['steps']) for n in notes] == [
        (n['step'], n['pitch'], n['steps']) for n in before]


@pytest.mark.parametrize('strings', [(1, 2), (1, 2, 3, 4, 5), (1, 3, 4), (1, 2, 4), (1, 2, 2)])
def test_sweep_requires_three_or_four_distinct_contiguous_strings(strings):
    notes = stroke_group(strings)
    # Stale marks must disappear if an edit or playability repair breaks the sweep.
    for n in notes:
        n.update(strum='down', strum_order=0, strum_steps=.12)

    arrange.mark_strums(notes)

    assert all(not {'strum', 'strum_order', 'strum_steps'} & n.keys() for n in notes)


@pytest.mark.parametrize('technique', ['hammer', 'pull', 'slide', 'harmonic'])
def test_strum_does_not_repluck_legato_or_harmonic_notes(technique):
    notes = stroke_group()
    notes[0]['tech'] = technique

    arrange.mark_strums(notes)

    assert all('strum' not in n for n in notes)


def test_plain_piano_attack_is_not_turned_into_a_strum():
    notes = stroke_group()
    for n in notes:
        n['strum_candidate'] = False
        n['source'] = 'acoustic_piano'

    arrange.mark_strums(notes)

    assert all('strum' not in n for n in notes)


def midi_attacks(path):
    tick = 0
    found = []
    for message in mido.merge_tracks(mido.MidiFile(path).tracks):
        tick += message.time
        if message.type == 'note_on' and message.velocity:
            found.append((message.channel+1, message.note, tick))
    return found


def test_midi_strum_rolls_across_strings_and_stems_remain_aligned(tmp_path):
    g = arrange.Grid(80., 0., {'C': (0, 4, 7)}, 'C')
    notes = stroke_group()
    arrange.mark_strums(notes)
    plain = stroke_group(step=8)
    notes += plain
    complete = tmp_path/'strummed.mid'
    melody = tmp_path/'melody.mid'
    accompaniment = tmp_path/'accompaniment.mid'

    arrange.write_midi(complete, notes, g)
    arrange.write_midi(melody, notes, g, roles={'melody'})
    arrange.write_midi(accompaniment, notes, g, roles={'bass', 'fill'})

    attacks = midi_attacks(complete)
    rolled = [a for a in attacks if a[2] < 120]
    assert [string for string, _, _ in rolled] == [4, 3, 2, 1]
    assert [tick for _, _, tick in rolled] == pytest.approx([0, 14.4, 28.8, 43.2], abs=1)
    assert {tick for _, _, tick in attacks if tick >= 120} == {8*120}
    assert sorted(midi_attacks(melody)+midi_attacks(accompaniment)) == sorted(attacks)


def test_gp5_strum_keeps_melody_and_chord_in_one_voice_with_independent_sustain(tmp_path):
    g = arrange.Grid(80., 0., {'C': (0, 4, 7)}, 'C')
    notes = stroke_group()
    arrange.mark_strums(notes)
    path = tmp_path/'strummed.gp5'

    arrange.write_gp5(path, notes, 0, 1, 'Strum with held melody', g)

    song = gp.parse(str(path))
    measure = song.tracks[0].measures[0]
    first = measure.voices[0].beats[0]
    assert first.effect.stroke.direction == gp.BeatStrokeDirection.down
    assert {n.string for n in first.notes if n.type == gp.NoteType.normal} == {1, 2, 3, 4}
    assert all(n.type != gp.NoteType.normal for beat in measure.voices[1].beats for n in beat.notes)
    assert all(beat.effect.stroke.direction == gp.BeatStrokeDirection.none
               for beat in measure.voices[0].beats[1:])
    duration_by_string = {}
    attacks = []
    for voice in measure.voices:
        for beat in voice.beats:
            for note in beat.notes:
                duration_by_string[note.string] = duration_by_string.get(note.string, 0)+beat.duration.time
                if note.type == gp.NoteType.normal:
                    attacks.append((note.string, note.value))
    assert sorted(attacks) == sorted((n['string'], n['fret']) for n in notes)
    assert duration_by_string == {n['string']: n['steps']*(gp.Duration.quarterTime//4) for n in notes}
