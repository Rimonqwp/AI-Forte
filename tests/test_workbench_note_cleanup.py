"""Audio evidence must be decisive before the optional piano cleanup changes notes."""
import copy

import numpy as np
import pytest

from workbench.note_cleanup import cleanup_piano


def note(pitch, start=.2, end=.9, instrument='acoustic_piano', **metadata):
    return dict(start=start, end=end, pitch=pitch, instrument=instrument, **metadata)


def features():
    times = np.arange(0., 1.21, .01)
    return {'times': times, 'salience': np.full((128, len(times)), .002),
            'onsets': np.zeros((128, len(times)))}


def sound(data, pitch, strength=1., onset=.2, end=.9, attack=.5):
    times = data['times']
    data['salience'][pitch, (times >= onset) & (times < end)] = strength
    data['onsets'][pitch, np.argmin(abs(times-onset))] = attack


@pytest.mark.parametrize('mode', ['empty', 'empty_flat', 'silent', 'too_few_frames'])
def test_missing_or_insufficient_evidence_keeps_all_notes_and_metadata(mode):
    notes = [note(48, tag={'origin': 'raw'}), note(60), note(72, instrument='voice')]
    original = copy.deepcopy(notes)
    data = features()
    if mode == 'empty':
        data = {'times': np.array([]), 'salience': np.zeros((128, 0)), 'onsets': np.zeros((128, 0))}
    elif mode == 'empty_flat':
        data = {'times': np.array([]), 'salience': np.array([]), 'onsets': np.array([])}
    elif mode == 'silent':
        data['salience'][:] = 0
    else:
        data = {key: value[..., :3] for key, value in data.items()}

    result, report = cleanup_piano(notes, data)

    assert result == original == notes
    assert report['changed_notes'] == 0 and not report['changes']
    result[0]['tag']['origin'] = 'edited copy'
    assert notes == original


def test_only_a_weak_harmonic_without_its_own_attack_is_removed():
    data = features()
    sound(data, 48)
    sound(data, 60, strength=.005, attack=0.)
    notes = [note(48, id='bass'), note(60, id='ghost'), note(60, instrument='voice', id='singer')]

    result, report = cleanup_piano(notes, data)

    assert [n['id'] for n in result] == ['bass', 'singer']
    assert report['changed_notes'] == report['removed_notes'] == 1
    change = report['changes'][0]
    assert change['index'] == 1 and change['before'] == notes[1] and change['after'] is None
    assert change['action'] == 'remove_harmonic' and change['reason']
    assert change['evidence']['harmonic_explanation_coverage'] >= .9


@pytest.mark.parametrize('strength, attack', [(.06, .03), (.005, .2)])
def test_a_quiet_octave_with_independent_pitch_or_attack_is_preserved(strength, attack):
    data = features()
    sound(data, 48)
    sound(data, 60, strength=strength, attack=attack)
    notes = [note(48), note(60)]

    result, report = cleanup_piano(notes, data)

    assert result == notes and report['changed_notes'] == 0


def test_harmonic_explanation_requires_the_transcribed_lower_note_to_cover_it():
    data = features()
    sound(data, 48)
    sound(data, 60, strength=.005, attack=0.)
    notes = [note(48, end=.45), note(60)]

    result, report = cleanup_piano(notes, data)

    assert result == notes and not report['changes']


def test_persistent_neighbouring_semitone_evidence_corrects_pitch_only():
    data = features()
    sound(data, 60, strength=.005, attack=0.)
    sound(data, 61, strength=.8, attack=.5)
    notes = [note(60, metadata={'source': 'raw'}), note(72, instrument='voice')]

    result, report = cleanup_piano(notes, data)

    assert result == [dict(notes[0], pitch=61), notes[1]]
    assert notes[0]['pitch'] == 60
    assert report['changed_notes'] == report['corrected_notes'] == 1
    assert report['changes'][0]['action'] == 'correct_semitone'
    assert report['changes'][0]['after'] == result[0]


def test_brief_neighbouring_note_cannot_replace_a_whole_sustained_note():
    data = features()
    sound(data, 60, strength=.005, attack=0.)
    sound(data, 61, strength=.8, attack=.5, end=.65)
    notes = [note(60)]

    result, report = cleanup_piano(notes, data)

    assert result == notes and report['changed_notes'] == 0
    assert report['uncertain']


def test_a_pitch_correction_cannot_create_overlapping_duplicate_notes():
    data = features()
    sound(data, 60, strength=.005, attack=0.)
    sound(data, 61, strength=.8, attack=.5)
    notes = [note(60), note(61, start=.5)]

    result, report = cleanup_piano(notes, data)

    assert result == notes and report['changed_notes'] == 0
    assert any(n['evidence'].get('would_overlap_existing_note') for n in report['uncertain'])


def test_overlapping_duplicate_entries_with_one_attack_keep_original_order():
    data = features()
    sound(data, 60)
    notes = [note(60, id='first'), note(72, instrument='voice', id='voice'),
             note(60, start=.22, end=.89, id='duplicate')]

    result, report = cleanup_piano(notes, data)

    assert [n['id'] for n in result] == ['first', 'voice']
    assert report['changes'][0]['action'] == 'remove_duplicate'


def test_two_distinct_piano_attacks_are_not_collapsed_as_duplicate():
    data = features()
    sound(data, 60)
    data['onsets'][60, np.argmin(abs(data['times']-.23))] = .5
    notes = [note(60), note(60, start=.23)]

    result, report = cleanup_piano(notes, data)

    assert result == notes and report['changed_notes'] == 0


def test_weak_note_without_a_harmonic_or_neighbour_explanation_is_kept():
    data = features()
    sound(data, 48)
    sound(data, 62, strength=.005, attack=0.)
    notes = [note(48), note(62)]

    result, report = cleanup_piano(notes, data)

    assert result == notes and not report['changes']


def test_notes_outside_the_audio_feature_span_are_not_changed():
    data = features()
    sound(data, 48)
    sound(data, 60, strength=.005, attack=0.)
    notes = [note(48, end=2.), note(60, end=2.)]

    result, report = cleanup_piano(notes, data)

    assert result == notes and not report['changes']
