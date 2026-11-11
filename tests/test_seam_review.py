"""A model seam is a review trigger, never sufficient evidence to delete music."""
import copy

import numpy as np
import pytest

from workbench.seam_review import boundary_candidates, review_seams


def note(pitch, start=4.97, end=5.01, instrument='voice', **metadata):
    return dict(start=start, end=end, pitch=pitch, instrument=instrument, **metadata)


def features():
    times = np.arange(400, 601)/100
    data = {'times': times, 'salience': np.zeros((128, len(times))),
            'onsets': np.zeros((128, len(times)))}
    sound(data, 60, start=4.55, end=5.45)
    return data


def sound(data, pitch, strength=1., start=4.97, end=5.01, attack=0.):
    mask = (data['times'] >= start) & (data['times'] <= end)
    data['salience'][pitch, mask] = strength
    data['onsets'][pitch, np.argmin(abs(data['times']-start))] = attack


def alternate_probes(instrument='voice', pitch=60, stem=None):
    stem = stem or ('vocals' if instrument == 'voice' else 'accompaniment')
    return {(stem, 5.): [
        [note(pitch, 4.56, 5.41, instrument)],
        [note(pitch, 4.59, 5.40, instrument)],
    ]}


def test_only_brief_pitched_notes_near_a_real_five_second_seam_are_candidates():
    notes = [note(62), note(64, 4.98, 5.06, 'acoustic_piano'),
             note(67, 9.98, 10.02), note(62, 5.25, 5.29),
             note(62, 4.95, 5.14), note(36, 4.99, 5.00, 'drums'),
             note(60, 0., .04)]

    candidates = boundary_candidates(notes)

    assert [(c['index'], c['boundary']) for c in candidates] == [(0, 5.), (1, 5.), (2, 10.)]


def test_two_retranscriptions_and_absent_audio_remove_a_40ms_jump_without_filling_the_breath():
    notes = [note(60, 4.58, 4.97, id='before', source={'pass': 'raw'}),
             note(62, id='seam_glitch'), note(60, 5.01, 5.39, id='after')]
    original = copy.deepcopy(notes)

    result, report = review_seams(notes, alternate_probes(), {'vocals': features()})

    assert result == [original[0], original[2]]
    assert result[0]['end'] == 4.97 and result[1]['start'] == 5.01
    assert notes == original
    assert report['changed_notes'] == report['removed_notes'] == 1
    assert report['changes'][0]['index'] == 1
    assert report['changes'][0]['before'] == original[1]
    assert report['changes'][0]['after'] is None


@pytest.mark.parametrize('supporting_probe', [0, 1])
def test_either_retranscription_supporting_the_short_pitch_vetoes_deletion(supporting_probe):
    notes = [note(62)]
    probes = alternate_probes()
    probes[('vocals', 5.)][supporting_probe].append(note(62, 4.96, 5.02))

    result, report = review_seams(notes, probes, {'vocals': features()})

    assert result == notes and report['changed_notes'] == 0


def test_a_probe_supporting_the_pitch_with_small_timing_jitter_still_vetoes_deletion():
    notes = [note(62)]
    probes = alternate_probes()
    probes[('vocals', 5.)][1].append(note(62, 5.025, 5.20))

    result, report = review_seams(notes, probes, {'vocals': features()})

    assert result == notes and report['changed_notes'] == 0


def test_the_same_pitch_in_another_instrument_is_not_a_vocal_confirmation():
    notes = [note(62)]
    probes = alternate_probes()
    for probe in probes[('vocals', 5.)]:
        probe.append(note(62, 4.9, 5.2, 'acoustic_piano'))

    result, report = review_seams(notes, probes, {'vocals': features()})

    assert result == [] and report['removed_notes'] == 1


@pytest.mark.parametrize('mode', ['no_key', 'one_probe', 'one_empty', 'both_empty', 'other_stem'])
def test_missing_or_empty_probe_results_are_not_evidence_against_a_note(mode):
    notes = [note(62)]
    pair = alternate_probes()[('vocals', 5.)]
    probes = {
        'no_key': {},
        'one_probe': {('vocals', 5.): pair[:1]},
        'one_empty': {('vocals', 5.): [pair[0], []]},
        'both_empty': {('vocals', 5.): [[], []]},
        'other_stem': {('accompaniment', 5.): pair},
    }[mode]

    result, report = review_seams(notes, probes, {'vocals': features()})

    assert result == notes and report['changed_notes'] == 0


@pytest.mark.parametrize('mode', ['other_instrument', 'distant_notes', 'half_coverage'])
def test_probe_alternatives_must_cover_this_time_in_the_same_instrument(mode):
    notes = [note(62)]
    if mode == 'other_instrument':
        alternative = note(60, 4.5, 5.5, 'acoustic_piano')
    elif mode == 'distant_notes':
        alternative = note(60, 5.3, 5.7)
    else:
        alternative = note(60, 4.5, 4.99)
    probes = {('vocals', 5.): [[alternative], [copy.deepcopy(alternative)]]}

    result, report = review_seams(notes, probes, {'vocals': features()})

    assert result == notes and report['changed_notes'] == 0


@pytest.mark.parametrize('strength, attack', [(1., 0.), (.001, .8)])
def test_short_ornament_with_its_own_pitch_or_attack_survives_model_disagreement(strength, attack):
    notes = [note(60, 4.58, 4.97), note(62), note(60, 5.01, 5.39)]
    data = features()
    sound(data, 62, strength=strength, attack=attack)

    result, report = review_seams(notes, alternate_probes(), {'vocals': data})

    assert result == notes and report['changed_notes'] == 0


@pytest.mark.parametrize('mode', ['missing_stem', 'empty', 'silent', 'outside_audio'])
def test_missing_silent_or_uncovered_audio_never_certifies_a_wrong_pitch(mode):
    notes = [note(62)]
    data = features()
    if mode == 'empty':
        data = {'times': np.array([]), 'salience': np.zeros((128, 0)),
                'onsets': np.zeros((128, 0))}
    elif mode == 'silent':
        data['salience'][:] = 0.
    elif mode == 'outside_audio':
        data['times'] = data['times']+10.
    evidence = {} if mode == 'missing_stem' else {'vocals': data}

    result, report = review_seams(notes, alternate_probes(), evidence)

    assert result == notes and report['changed_notes'] == 0


@pytest.mark.parametrize('supported_stem, expected_instrument', [
    ('vocals', 'voice'), ('accompaniment', 'acoustic_piano'),
])
def test_vocals_and_accompaniment_at_the_same_seam_use_their_own_audio(supported_stem, expected_instrument):
    notes = [note(62, instrument='voice'), note(62, instrument='acoustic_piano')]
    evidence = {'vocals': features(), 'accompaniment': features()}
    sound(evidence[supported_stem], 62)
    probes = {**alternate_probes(), **alternate_probes('acoustic_piano')}

    result, report = review_seams(notes, probes, evidence)

    assert result == [n for n in notes if n['instrument'] == expected_instrument]
    assert report['removed_notes'] == 1


def test_a_brief_supported_chord_is_preserved_as_a_group():
    notes = [note(pitch, 4.98, 5.01, 'acoustic_piano') for pitch in [60, 64, 67]]
    data = features()
    sound(data, 60, start=4.98, end=5.01, attack=.8)

    result, report = review_seams(notes, alternate_probes('acoustic_piano'), {'accompaniment': data})

    assert result == notes and report['changed_notes'] == 0


def test_same_pitch_short_fragment_followed_by_a_long_note_is_not_deleted_or_merged():
    notes = [note(62, 4.98, 5.01, 'acoustic_piano', id='fragment'),
             note(62, 5.01, 5.39, 'acoustic_piano', id='continuation')]
    data = features()
    sound(data, 62, start=4.95, end=5.4)

    result, report = review_seams(notes, alternate_probes('acoustic_piano', pitch=62),
                                  {'accompaniment': data})

    assert result == notes and report['changed_notes'] == 0
    assert report['uncertain']


@pytest.mark.parametrize('short_first', [True, False])
def test_an_uncertain_same_pitch_release_or_attack_fragment_is_kept_intact(short_first):
    if short_first:
        notes = [note(62, 4.98, 5.01, 'acoustic_piano'), note(62, 5.01, 5.39, 'acoustic_piano')]
    else:
        notes = [note(62, 4.58, 4.98, 'acoustic_piano'), note(62, 4.98, 5.01, 'acoustic_piano')]

    result, report = review_seams(notes, alternate_probes('acoustic_piano'),
                                  {'accompaniment': features()})

    assert result == notes and report['changed_notes'] == 0


def test_real_f_g_f_phrase_cannot_be_smoothed_as_a_short_seam_glitch():
    notes = [note(65, 4.55, 4.91), note(67, 4.91, 5.09), note(65, 5.09, 5.45)]

    result, report = review_seams(notes, alternate_probes(pitch=65), {'vocals': features()})

    assert result == notes and report['changed_notes'] == 0


def test_nonseam_short_notes_and_ten_millisecond_drums_are_preserved():
    notes = [note(62, 5.3, 5.34), note(36, 4.99, 5., 'drums')]
    probes = {**alternate_probes(), **alternate_probes('drums')}

    result, report = review_seams(notes, probes, {'vocals': features(), 'accompaniment': features()})

    assert result == notes and report['changed_notes'] == 0


@pytest.mark.parametrize('pitch', [34, 98])
def test_zero_rows_outside_the_measured_pitch_range_do_not_prove_absence(pitch):
    notes = [note(pitch, instrument='electric_bass')]

    result, report = review_seams(notes, alternate_probes('electric_bass'), {'accompaniment': features()})

    assert result == notes and report['changed_notes'] == 0


def test_removing_a_seam_glitch_keeps_unrelated_polyphonic_notes_in_their_input_order():
    notes = [note(48, 4.4, 5.4, 'acoustic_piano', id='bass'),
             note(60, 4.58, 4.97, id='before'),
             note(67, 4.7, 5.2, 'clean_electric_guitar', id='guitar'),
             note(62, id='glitch'), note(60, 5.01, 5.39, id='after')]
    original = copy.deepcopy(notes)

    result, report = review_seams(notes, alternate_probes(), {'vocals': features()})

    assert result == [n for n in original if n['id'] != 'glitch']
    assert notes == original and report['removed_notes'] == 1
