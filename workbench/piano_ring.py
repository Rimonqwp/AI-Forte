"""How the recorded piano rings on after its keys are released. No model is loaded.

Transkun hears the sustain pedal unreliably where the piano is soft or processed: whole bars that ring through in the
recording come back without one, and a score that stops its notes there sounds torn. What the recording does after a
key is released tells: under the pedal the note goes on fading slowly, without it the damper ends it at once.
"""
import bisect

import numpy as np

WINDOW = .1             # Seconds compared, on each side of the release...
BEFORE, AFTER = .13, .12  # ...from this long before it and this long after it.
SIZE = 1 << 15
SILENT = -90.           # dB.
RINGING = -10.          # dB a note may fall over a release and still ring.
RELATED = (0, 7)        # A note struck at one of these intervals sounds in the same harmonics.
ENOUGH = 4              # Notes that can be measured before they say anything.


def measure(audio_path, notes):
    """The piano's notes again, with 'fall': how many dB each fades around its release, or None where that cannot be told."""
    import soundfile as sf
    wave, rate = sf.read(audio_path, dtype='float32', always_2d=True)
    wave = wave.mean(1)
    size = int(WINDOW*rate)
    window = np.hanning(size).astype('float32')

    def level(time, pitch):
        start = int(time*rate)
        if start < 0 or start+size > len(wave):
            return None
        bins = np.abs(np.fft.rfft(wave[start:start+size]*window, SIZE))
        f, power = 440*2**((pitch-69)/12), 0.
        for harmonic in (1, 2, 3):
            at = round(f*harmonic*SIZE/rate)
            if at+7 <= len(bins):
                power += float(bins[max(0, at-6):at+7].max())**2
        return 10*np.log10(power+1e-12)
    struck = sorted((n['start'], n['pitch']) for n in notes)
    times = [t for t, _ in struck]
    out = []
    for n in notes:
        end, fall = n['end'], None
        near = struck[bisect.bisect_right(times, end-.12):bisect.bisect_left(times, end+.35)]
        if end-n['start'] >= .15 and not any(abs(p-n['pitch']) % 12 in RELATED for _, p in near):
            before, after = level(end-BEFORE, n['pitch']), level(end+AFTER, n['pitch'])
            if before is not None and after is not None and before > SILENT:
                fall = float(after-before)
        out.append(dict(n, fall=fall))
    return out


def rings(notes):
    """Whether these notes ring on when released; None when too few of them could be measured."""
    falls = [n['fall'] for n in notes if n.get('fall') is not None]
    return None if len(falls) < ENOUGH else float(np.median(falls)) >= RINGING
