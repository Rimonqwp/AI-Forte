"""The tune measured from the separated lead voice."""
import numpy as np
import pytest

from tests.test_piano_arrange import band, transkun
from workbench import piano_arrange, piano_lead
from workbench.analysis import analyse

C_MAJOR = {0, 2, 4, 5, 7, 9, 11}


def sing(notes, seconds=None, dips=True):
    """A bowed-sounding mono wave of the notes: harmonics, and a short breath before each syllable."""
    rate = piano_lead.RATE
    wave = np.zeros(int((seconds or max(n['end'] for n in notes)+.5)*rate))
    for n in notes:
        t = np.arange(int((n['end']-n['start'])*rate))/rate
        f = 440*2**((n.get('sung', n['pitch'])-69)/12)
        tone = sum(np.sin(2*np.pi*f*k*t)/k for k in (1, 2, 3, 4))*.15
        if dips:
            tone *= np.minimum(1, np.minimum(t, t[-1]-t)/.03)
        first = int(n['start']*rate)
        wave[first:first+len(tone)] += tone
    return wave.astype('float32')


def voice(*notes):
    return [{'start': a, 'end': b, 'pitch': p, 'instrument': 'voice'} for a, b, p in notes]


def pitches(notes):
    return [n['pitch'] for n in notes]


def test_every_pitch_is_measured_within_a_tenth_of_a_semitone():
    notes = voice(*((.5*i+.1, .5*i+.55, p) for i, p in enumerate(range(45, 80))))
    pitch, doubt, level = piano_lead.pitch_track(sing(notes))
    for n in notes:
        a, b = piano_lead.frame(n['start']+.1), piano_lead.frame(n['end']-.1)
        assert np.abs(pitch[a:b]-n['pitch']).max() < .1 and doubt[a:b].max() < .1


def test_the_tune_follows_what_is_sung_not_the_transcribed_pitch_or_a_late_cut():
    truth = voice((.2, .7, 60), (.7, 1.2, 62), (1.2, 1.9, 64))
    heard = voice((.2, .8, 61), (.85, 1.2, 62), (1.2, 1.9, 64))  # A semitone beside, and cut late.
    found = piano_lead.lead_notes(sing(truth, dips=False), heard, C_MAJOR)
    assert pitches(found) == [60, 62, 64]
    for n, t in zip(found, truth):
        assert abs(n['start']-t['start']) < .06 and n['instrument'] == 'voice'


def test_syllables_on_one_pitch_need_an_onset_and_a_dip():
    twice = voice((.2, .7, 60), (.7, 1.3, 60))
    assert len(piano_lead.lead_notes(sing(twice), twice)) == 2
    held = sing(voice((.2, 1.3, 60)))
    assert len(piano_lead.lead_notes(held, twice)) == 1
    assert len(piano_lead.lead_notes(sing(twice, dips=False), voice((.2, 1.3, 60)))) == 1


def test_a_syllable_sung_from_the_tone_below_is_one_note():
    # A tone below for a quarter of a second, then the pitch the transcription heard from the start.
    wave = sing(voice((.2, .7, 64), (.7, .95, 59), (.95, 1.5, 61), (1.5, 2.1, 59)), dips=False)
    heard = voice((.2, .7, 64), (.7, 1.5, 61), (1.5, 2.1, 59))
    found = piano_lead.lead_notes(wave, heard)
    assert pitches(found) == [64, 61, 59]
    assert abs(found[1]['start']-.7) < .06


def test_two_pitches_on_one_syllable_stay_when_the_transcription_heard_both():
    wave = sing(voice((.2, .7, 64), (.7, .95, 59), (.95, 1.5, 61)), dips=False)
    assert pitches(piano_lead.lead_notes(wave, voice((.2, .7, 64), (.7, .95, 59), (.95, 1.5, 61)))) == [64, 59, 61]


def test_singing_the_separated_lead_missed_is_taken_from_the_transcription():
    sung = voice(*((.2+.5*i, .65+.5*i, 60+i % 3) for i in range(8)))
    missed = [dict(n, start=n['start']+4, end=n['end']+4) for n in sung]
    harmony = [dict(n, pitch=n['pitch']+4, strength=1.) for n in missed]
    heard = sung+[dict(n, strength=2.) for n in missed]+harmony
    found = piano_lead.lead_notes(sing(sung, seconds=9), heard)
    assert len(found) == 16 and pitches(found)[8:] == [n['pitch'] for n in missed]
    # An octave off, the first of them return to the octave of the singing right before.
    octave = sung+[dict(n, pitch=n['pitch']+12) for n in missed]
    assert pitches(piano_lead.lead_notes(sing(sung, seconds=9), octave))[8] == missed[0]['pitch']


def test_chords_the_transcription_made_up_are_not_sung():
    sung = voice(*((.2+.5*i, .65+.5*i, 60+i % 3) for i in range(8)))
    made_up = voice(*((6.+.3*i, 6.3+.3*i, p) for i in range(6) for p in (52, 56, 59, 64, 68)))
    assert len(piano_lead.lead_notes(sing(sung, seconds=9), sung+made_up)) == 8


def song(count=10):
    """Phrases of four syllables on one pitch, two of which the transcription heard as one."""
    sung, heard, lines = [], [], []
    for i in range(count):
        at, pitch = 1+3*i+.37*(i*i % 5), 60+i % 4
        sung += voice(*((at+.35*k, at+.35*k+.33, pitch) for k in range(4)))
        heard += voice((at, at+.33, pitch), (at+.35, at+.68, pitch), (at+.7, at+1.38, pitch))
        lines.append((at, 4))
    return sung, heard, lines


@pytest.mark.parametrize('shift', [0., -2.5, 4.])
def test_the_lyrics_say_how_many_syllables_a_line_has(shift):
    sung, heard, lines = song()
    wave = sing(sung, seconds=sung[-1]['end']+1)
    plain = piano_lead.lead_notes(wave, heard)
    guided = piano_lead.lead_notes(wave, heard, lines=[(t+shift, n) for t, n in lines])
    assert len(plain) < len(guided) == len(sung)


def test_lyrics_of_another_song_change_nothing():
    sung, heard, _ = song()
    wave = sing(sung, seconds=sung[-1]['end']+1)
    other = [(2.1*i+.3*(i % 3), 11) for i in range(14)]
    assert piano_lead.lead_notes(wave, heard, lines=other) == piano_lead.lead_notes(wave, heard)


def test_a_slide_and_a_passing_black_key_are_not_notes():
    wave = sing(voice((.2, .8, 60), (.8, .86, 61), (.86, 1.5, 62)), dips=False)
    assert pitches(piano_lead.lead_notes(wave, voice((.2, .86, 60), (.86, 1.5, 62)), C_MAJOR)) == [60, 62]


def test_a_black_key_that_is_sung_stays():
    truth = voice((.2, .8, 60), (.8, 1.5, 61), (1.5, 2.1, 62))
    assert pitches(piano_lead.lead_notes(sing(truth), truth, C_MAJOR)) == [60, 61, 62]


def test_an_octave_is_believed_only_if_the_transcription_heard_it_there():
    line = [60, 72, 60]
    for agreed, expected in ((72, [60, 72, 60]), (60, [60, 60, 60])):
        notes = voice(*((i*.5, i*.5+.5, p) for i, p in enumerate(line)))
        assert pitches(piano_lead.settle_octaves(notes, voice((0, .5, 60), (.5, 1, agreed), (1, 1.5, 60)))) == expected


@pytest.mark.parametrize('wave', [np.zeros(16000*4, dtype='float32'), np.zeros(10, dtype='float32')])
def test_a_lead_without_the_singer_is_not_used(wave):
    assert piano_lead.lead_notes(wave, voice((.2, 3., 60))) == []
    assert piano_lead.lead_notes(sing(voice((.2, 1., 60))), []) == []


def test_the_score_takes_its_tune_from_the_lead():
    notes = band()
    sung = sorted((n for n in notes if n['instrument'] == 'voice'), key=lambda n: n['start'])
    lead = [dict(n, pitch=n['pitch']+2) for n in sung]
    plain, _ = piano_arrange.make('solo', notes, transkun(notes), analyse(notes), 't')
    led, report = piano_arrange.make('solo', notes, transkun(notes), analyse(notes), 't', lead)
    def tune(score):
        return [n['pitch'] % 12 for n in score['notes'] if n['source'] == 'voice']
    assert tune(led) == [(p+2) % 12 for p in tune(plain)] and report['problems'] == []
    originals = [piano_arrange.make('original', notes, transkun(notes), analyse(notes), 't', l)[0] for l in ((), lead)]
    assert originals[0] == originals[1]
