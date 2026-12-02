"""What the recording says about the transcribed singing. No model is loaded.

Where a choir or a doubled voice joins in, the transcription returns the lead and its harmonies alike as "voice".
A lead singer is mixed louder and in the centre, so the harmonics of a note are summed over what the two
channels have in common. The same measure finds notes transcribed a semitone beside what is sung.
"""
import numpy as np

SIZE = 8192            # About 190 ms: semitones apart from 200 Hz up are distinct.
FRAMES = 5             # Spectra per note...
REACH = .4             # ...over at most this much of it; what follows is often another syllable's harmony.
HARMONICS = 10
FALL = .84             # Weight of each harmonic relative to the one below.
WIDTH = 2**(35/1200)-1  # A third of a semitone: singers bend.
CLEARER = 1.25         # How much stronger the next semitone must sound to be believed over the transcription.


def measure(audio_path, notes):
    """The notes again; sung ones get 'strength' (comparable between notes sung together) and 'heard', the pitch that sounds."""
    import soundfile as sf
    voice = [i for i, n in enumerate(notes) if n['instrument'] == 'voice']
    if not voice:
        return notes
    wave, rate = sf.read(audio_path, dtype='float32', always_2d=True)
    left, right = wave[:, 0], wave[:, -1]
    middle, side = np.pad((left+right)/2, SIZE//2), np.pad((left-right)/2, SIZE//2)
    window = np.hanning(SIZE).astype('float32')
    spectra = {}

    def spectrum(time):
        start = min(max(0, int(time*rate)), len(middle)-SIZE)
        if start not in spectra:
            centre, wide = (np.abs(np.fft.rfft(x[start:start+SIZE]*window)) for x in (middle, side))
            spectra[start] = np.sqrt(np.maximum(0, centre-wide))
        return spectra[start]

    def salience(bins, pitch):
        f0, total = 440*2**((pitch-69)/12), 0.
        for harmonic in range(1, HARMONICS+1):
            f = f0*harmonic
            low, high = int(f*(1-WIDTH)*SIZE/rate), int(f*(1+WIDTH)*SIZE/rate)+2
            if high > len(bins):
                break
            total += bins[low:high].max()*FALL**(harmonic-1)
        return total

    out = list(notes)
    for i in voice:
        n = notes[i]
        first, last = n['start']+.05, max(n['start']+.06, min(n['end'], n['start']+REACH)-.02)
        frames = [spectrum(t) for t in np.linspace(first, last, FRAMES)]
        own, below, above = (float(np.mean([salience(bins, n['pitch']+d) for bins in frames])) for d in (0, -1, 1))
        beside = -1 if below > above else 1
        out[i] = dict(n, strength=own, heard=n['pitch']+beside*(max(below, above) > CLEARER*own))
    return out
