"""Known-waveform tests for pitch-transition timing, separate from loudness peaks."""
import copy

import numpy as np
import pytest

from workbench.vocal_alignment import align_vocals, extract_features


def voice(pitch, start, end, **extra):
    return {'instrument': 'voice', 'pitch': pitch, 'start': start, 'end': end, **extra}


def sung(segments, rate=11025, seconds=2.5):
    wave = np.zeros(round(rate*seconds), dtype=np.float32)
    for pitch, start, end in segments:
        lo, hi = round(start*rate), round(end*rate)
        t = np.arange(hi-lo)/rate
        phase = 2*np.pi*440*2**((pitch-69)/12)*t
        wave[lo:hi] += .4*np.sin(phase)+.15*np.sin(2*phase)+.08*np.sin(3*phase)
    return wave


@pytest.mark.parametrize('stereo', [False, True])
def test_known_pitch_transitions_correct_early_chain_without_crossing(stereo):
    segments = [(60, .3, .8), (62, .8, 1.1), (60, 1.1, 1.4), (65, 1.4, 1.9)]
    wave = sung(segments)
    if stereo:
        wave = np.column_stack([wave, wave*.8])
    original = [voice(60, .3, .68, tag='keep'), voice(62, .68, .98),
                voice(60, .98, 1.28), voice(65, 1.28, 1.9)]
    snapshot = copy.deepcopy(original)
    corrected, report = align_vocals(original, extract_features(wave, 11025))
    assert original == snapshot and len(corrected) == len(original)
    assert report['changed_boundaries'] == 3
    assert [n['start'] for n in corrected] == pytest.approx([.3, .8, 1.1, 1.4], abs=.035)
    assert [n['pitch'] for n in corrected] == [60, 62, 60, 65]
    assert corrected[0]['tag'] == 'keep'
    assert corrected[-1]['end'] == 1.9
    assert all(a['end'] == b['start'] for a, b in zip(corrected, corrected[1:]))
    assert all(n['start'] < n['end'] for n in corrected)


def test_octave_relation_is_constant_across_phrase():
    actual = [(60, .3, .8), (64, .8, 1.25), (67, 1.25, 1.9)]
    original = [voice(72, .3, .68), voice(76, .68, 1.13), voice(79, 1.13, 1.9)]
    corrected, report = align_vocals(original, extract_features(sung(actual), 11025))
    assert [n['start'] for n in corrected] == pytest.approx([.3, .8, 1.25], abs=.035)
    assert all(c['octave'] == -12 for c in report['changes'])
    assert [n['pitch'] for n in corrected] == [72, 76, 79]


def test_true_short_aba_note_is_retained_and_aligned():
    actual = [(60, .3, .8), (62, .8, .90), (60, .90, 1.5)]
    original = [voice(60, .3, .7), voice(62, .7, .8), voice(60, .8, 1.5)]
    corrected, report = align_vocals(original, extract_features(sung(actual), 11025))
    assert len(corrected) == 3 and report['changed_boundaries'] == 2
    assert [n['start'] for n in corrected] == pytest.approx([.3, .8, .90], abs=.035)
    assert corrected[1]['end']-corrected[1]['start'] == pytest.approx(.10, abs=.04)


def test_repeated_pitch_rearticulation_and_nonvoice_notes_are_untouched():
    wave = sung([(60, .3, .75), (60, .85, 1.5)])
    original = [voice(60, .3, .7), {'instrument': 'acoustic_piano', 'pitch': 64, 'start': .6, 'end': 1.1},
                voice(60, .7, 1.5)]
    corrected, report = align_vocals(original, extract_features(wave, 11025))
    assert corrected == original and report['changed_notes'] == 0


def test_breath_or_unvoiced_consonant_is_not_a_pitch_boundary():
    original = [voice(60, .3, .8), voice(64, .8, 1.5)]
    wave = sung([(60, .3, .7), (64, .9, 1.5)])
    corrected, report = align_vocals(original, extract_features(wave, 11025))
    assert corrected == original and report['changed_notes'] == 0


def test_polyphonic_vocal_notes_are_not_forced_into_one_melody():
    original = [voice(60, .3, .7), voice(64, .3, .7), voice(62, .7, 1.5)]
    wave = sung([(60, .3, .8), (64, .3, .8), (62, .8, 1.5)])
    corrected, report = align_vocals(original, extract_features(wave, 11025))
    assert corrected == original and report['changed_notes'] == 0


def test_audio_with_competing_vocal_harmony_does_not_supply_a_clear_transition():
    original = [voice(60, .3, .65), voice(62, .65, 1.5)]
    wave = sung([(60, .3, .8), (67, .3, .8), (62, .8, 1.5), (69, .8, 1.5)])
    corrected, report = align_vocals(original, extract_features(wave, 11025))
    assert corrected == original and report['changed_notes'] == 0


def test_loudness_swell_does_not_move_a_boundary_when_pitch_has_not_changed():
    original = [voice(60, .3, .8), voice(64, .8, 1.5)]
    wave = sung([(60, .3, 1.5)])
    wave[round(.95*11025):] *= 2
    corrected, report = align_vocals(original, extract_features(wave, 11025))
    assert corrected == original and report['changed_notes'] == 0


def test_transition_outside_maximum_shift_is_not_followed():
    original = [voice(60, .3, .7), voice(64, .7, 1.8)]
    corrected, report = align_vocals(original, extract_features(sung([(60, .3, 1.05), (64, 1.05, 1.8)]), 11025))
    assert corrected == original and report['changed_notes'] == 0


@pytest.mark.parametrize('features', [None, {}, {'times': np.zeros(0), 'pitch': np.zeros(0), 'confidence': np.zeros(0)}])
def test_missing_features_preserve_notes(features):
    original = [voice(60, .3, .7), voice(64, .7, 1.5)]
    assert align_vocals(original, features)[0] == original


def test_silence_and_empty_audio_have_no_voicing():
    for wave in (np.zeros(0), np.zeros(11025)):
        features = extract_features(wave, 11025)
        assert not np.isfinite(features['pitch']).any()
        assert align_vocals([], features)[0] == []


def test_steady_harmonic_voice_has_correct_fundamental():
    features = extract_features(sung([(46, .2, 1.8)]), 11025)
    mask = (features['times'] > .3) & (features['times'] < 1.7)
    assert np.median(features['pitch'][mask]) == pytest.approx(46, abs=.1)
    assert np.median(features['confidence'][mask]) > .9


@pytest.mark.parametrize('model_start', [.35, .63])
def test_clear_silent_phrase_entry_can_move_without_changing_release(model_start):
    original = [voice(60, model_start, 1.4)]
    corrected, report = align_vocals(original, extract_features(sung([(60, .5, 1.4)]), 11025))
    assert corrected[0]['start'] == pytest.approx(.5, abs=.03)
    assert corrected[0]['end'] == 1.4
    assert report['changes'][0]['reason'] == 'silence_to_stable_f0'


def test_voiced_slide_into_first_pitch_is_not_replaced_by_stable_vowel():
    rate = 11025
    wave = np.zeros(2*rate)
    lo, hi = round(.5*rate), round(1.4*rate)
    t = np.arange(hi-lo)/rate
    pitch = 58.4+np.minimum(t/.2, 1)*1.6
    phase = 2*np.pi*np.cumsum(440*2**((pitch-69)/12))/rate
    wave[lo:hi] = .4*np.sin(phase)+.15*np.sin(2*phase)
    original = [voice(60, .5, 1.4)]
    corrected, report = align_vocals(original, extract_features(wave, rate))
    assert corrected == original and report['changed_notes'] == 0


def test_unpitched_phrase_consonant_before_vowel_is_preserved():
    rate = 11025
    wave = sung([(60, .65, 1.4)])
    rng = np.random.default_rng(137)
    lo, hi = round(.5*rate), round(.65*rate)
    wave[lo:hi] = rng.normal(0, .2, hi-lo)
    original = [voice(60, .5, 1.4)]
    corrected, report = align_vocals(original, extract_features(wave, rate))
    assert corrected == original and report['changed_notes'] == 0


def test_two_equally_plausible_monotonic_matches_preserve_original_boundary():
    wave = sung([(60, .3, .85), (64, .85, .95), (60, .95, 1.15), (64, 1.15, 1.8)])
    original = [voice(60, .3, 1.), voice(64, 1., 1.8)]
    corrected, report = align_vocals(original, extract_features(wave, 11025))
    assert corrected == original and report['changed_notes'] == 0
    assert any(c['reason'] == 'competing_monotonic_alignments' for c in report['uncertain'])


def test_tiny_unsubstantiated_model_aba_is_retained_not_smoothed_away():
    original = [voice(60, .3, .8), voice(62, .8, .82), voice(60, .82, 1.5)]
    corrected, report = align_vocals(original, extract_features(sung([(60, .3, 1.5)]), 11025))
    assert corrected == original and report['changed_notes'] == 0


@pytest.mark.parametrize('rate', [22050, 44100])
def test_resampling_preserves_known_transition_time(rate):
    wave = sung([(55, .3, .8), (57, .8, 1.5)], rate=rate)
    original = [voice(55, .3, .65), voice(57, .65, 1.5)]
    corrected, report = align_vocals(original, extract_features(wave, rate))
    assert corrected[1]['start'] == pytest.approx(.8, abs=.035)
    assert report['changed_boundaries'] == 1
