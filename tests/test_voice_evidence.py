import numpy as np
import pytest

from workbench.voice_evidence import review_mix_notes


def note(key, start=0., end=.2, instrument='voice'):
    return {'pitch': key, 'start': start, 'end': end, 'instrument': instrument, 'velocity': 80}


def check(lead, native, backing, pitch, confidence):
    report = {}
    checked = review_mix_notes([*native, *backing], [*lead, *backing], np.asarray(pitch), np.asarray(confidence),
                               report=report)
    assert [n for n in checked if n['instrument'] != 'voice'] == backing
    return [n for n in checked if n['instrument'] == 'voice'], report


def test_weak_mix_tracking_sustained_bass_uses_only_native_vocal_pitch():
    lead = [note(46)]
    raw = [note(62), note(62, .02, .18)]
    bass = note(46, 0., .25, 'electric_bass')
    updated, audit = check(lead, raw, [bass], [46.25]*20, [.24]*20)
    assert updated == [note(62)]
    assert lead == [note(46)] and bass['pitch'] == 46
    assert audit['backing_conflicts'] == [{'start': 0., 'end': .2, 'from': 46, 'to': 62}]
    assert audit['confirmed_pitches'] == 0


@pytest.mark.parametrize('native, backing, strength', [
    ([note(62)], [note(46, instrument='electric_bass')], .8),
    ([note(62), note(66)], [note(46, instrument='piano')], .22),
    ([note(62), note(46, 0., .02)], [note(46, instrument='piano')], .22),
    ([note(62, 0., .1)], [note(46, instrument='piano')], .22),
    ([note(62)], [note(46, end=.05, instrument='piano')], .22),
    ([note(62)], [note(46, instrument='drums')], .22),
    ([note(62)], [], .22),
    ([], [note(46, instrument='piano')], .22),
])
def test_ambiguous_confident_or_unattributed_contour_keeps_its_pitch(native, backing, strength):
    updated, audit = check([note(46)], native, backing, [46.25]*20, [strength]*20)
    assert updated == [note(46)]
    assert audit['backing_conflicts'] == []


def test_half_cell_support_is_enough_only_for_a_note_held_across_its_onset():
    lead = [note(46, .2, .4)]
    bass = [note(46, .2, .4, 'electric_bass')]
    for voice, expected in [([note(62, 0., .30)], 62),
                            ([note(62, .1, .30)], 46),
                            ([note(62, 0., .2), note(62, .25, .35)], 46)]:
        result, _ = check(lead, voice, bass, [46.25]*40, [.24]*40)
        assert result == [note(expected, .2, .4)]


def test_only_simultaneous_native_and_acoustic_absolute_pitch_confirm_register():
    lead = [note(77), note(77, .2, .4), note(77, .4, .6), note(77, .6, .8)]
    native = [note(77), note(65, .2, .4), note(77, .4, .48), note(77, .6, .8)]
    contour = np.full(80, 77.13)
    strength = np.full(80, .81)
    strength[40:48] = .18
    strength[60::2] = .18
    result, audit = check(lead, native, [], contour, strength)
    assert result == [dict(lead[0], pitch_confirmed=True), *lead[1:]]
    assert audit['confirmed_pitches'] == 1
