"""Vocal pass for the transcription.

On songs whose accompaniment shares the singer's range, MuScriptor often labels the singing as piano, flute
or guitar (in 《你，好不好？》 only 34 of 2,615 notes came out as voice, and the arrangement lost its tune). So
after the normal pass over the mix, the vocals are separated with Demucs (htdemucs) and transcribed again
with the same model restricted to the voice. Unrestricted, the model drifted to calling the last chorus
"guitar" even on the separated vocals, so the restriction matters. Those sung notes replace the mix pass's
voice notes, and mix notes that repeat a sung note (same pitch, onset within MATCH seconds) are dropped as
mislabelled singing; everything else in the mix pass is kept.
"""
import importlib.util
from collections import Counter, defaultdict

MATCH = .08


def available():
    return importlib.util.find_spec('demucs') is not None


def separate(audio, device):
    """(vocals waveform as a CPU tensor [channels, samples], sample rate)."""
    from demucs.api import Separator
    separator = Separator('htdemucs', device=str(device))
    _, stems = separator.separate_audio_file(audio)
    return stems['vocals'].cpu(), separator.samplerate


def duplicates(mix, sung):
    """Indexes of mix notes to drop: its voice notes, and pitched notes that repeat a sung note."""
    onsets = defaultdict(list)
    for n in sung:
        onsets[n['pitch']].append(n['start'])
    return {i for i, n in enumerate(mix) if n['instrument'] == 'voice'
            or (n['instrument'] != 'drums' and any(abs(s-n['start']) <= MATCH for s in onsets.get(n['pitch'], ())))}


def summary(mix, sung, dropped):
    return {'sung_notes': len(sung), 'mix_voice_notes': sum(n['instrument'] == 'voice' for n in mix),
            'relabelled': dict(Counter(mix[i]['instrument'] for i in dropped if mix[i]['instrument'] != 'voice').most_common())}
