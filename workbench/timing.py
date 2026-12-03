"""Local, audio-supported onset refinement. Never replace the untouched model transcription.

The MIDI writer preserves seconds. This stage addresses uncertain model attacks instead: it
uses separated vocals for the singer and accompaniment for instrumental notes, and only moves
an attack when the same pitch has a clear rise in the nearby audio. No metronome snapping.
"""
import collections
import hashlib
import math
from pathlib import Path

import mido
import numpy as np

VERSION = 2


def audio_features(wave, rate):
    wave = np.asarray(wave, dtype=np.float32)
    if rate <= 0 or wave.ndim not in (1, 2) or not np.isfinite(wave).all():
        raise ValueError('Audio must be finite mono/stereo samples with a positive sample rate.')
    if wave.ndim == 2:
        wave = wave.mean(axis=1)
    if not len(wave):
        return {'times': np.zeros(0), 'salience': np.zeros((128, 0)), 'onsets': np.zeros((128, 0))}
    factor = max(1, round(rate/11025))
    if factor > 1:
        # A short low-pass before decimation avoids folding cymbals into the melody range.
        x = np.arange(-32, 33)
        kernel = np.sinc(x/factor)*np.hanning(len(x))
        wave = np.convolve(np.pad(wave, (32, 32)), kernel/kernel.sum(), mode='valid')[::factor]
        rate /= factor
    hop = max(1, round(rate*.01))
    count = len(wave)//hop+1
    times = np.arange(count)*hop/rate
    salience = np.zeros((128, count), dtype=np.float32)
    attacks = np.zeros_like(salience)
    for size, output in ((4096, salience), (2048, attacks)):
        padded = np.pad(wave, (size//2, size//2+hop))
        frames = np.lib.stride_tricks.sliding_window_view(padded, size)[::hop][:count]
        frequencies = np.fft.rfftfreq(size, 1/rate)
        weights = np.zeros((128, len(frequencies)), dtype=np.float32)
        for pitch in range(36, 97):
            fundamental = 440*2**((pitch-69)/12)
            for harmonic in range(1, 5):
                frequency = fundamental*harmonic
                if frequency >= rate/2-20:
                    continue
                centre = int(np.argmin(abs(frequencies-frequency)))
                left = int(np.argmin(abs(frequencies-frequency*2**(-.65/12))))
                right = int(np.argmin(abs(frequencies-frequency*2**(.65/12))))
                weights[pitch, centre] += 1/harmonic
                if left != centre and right != centre:
                    weights[pitch, left] -= .5/harmonic
                    weights[pitch, right] -= .5/harmonic
        window = np.hanning(size)
        for begin in range(0, count, 512):
            spectrum = np.abs(np.fft.rfft(frames[begin:begin+512]*window, axis=1)).astype(np.float32)/size
            output[:, begin:begin+len(spectrum)] = np.maximum(0, weights@spectrum.T)
    attacks = np.maximum(0, np.diff(attacks, axis=1, prepend=attacks[:, :1]))
    return {'times': times, 'salience': salience, 'onsets': attacks}


def load_features(path):
    with np.load(path) as data:
        return {k: data[k] for k in ('times', 'salience', 'onsets')}


def feature_folder(audio, cache_root):
    digest = hashlib.sha256()
    with Path(audio).open('rb') as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return Path(cache_root)/f'{digest.hexdigest()[:24]}-v{VERSION}'


def prepare_features(audio, cache_root):
    """Cache separated audio evidence and short-window vocal F0 by audio content."""
    from filelock import FileLock

    folder = feature_folder(audio, cache_root)
    folder.mkdir(parents=True, exist_ok=True)
    paths = {name: folder/f'{name}.npz' for name in ('vocals', 'accompaniment', 'vocals_f0')}
    vocal_audio = folder/'vocals.wav'
    # Both models can reach the same audio evidence at once, including after a restart.
    with FileLock(folder/'prepare.lock'):
        if not vocal_audio.is_file() or not all(path.exists() for path in paths.values()):
            _write_features(audio, paths, vocal_audio)
    result = {name: load_features(paths[name]) for name in ('vocals', 'accompaniment')}
    with np.load(paths['vocals_f0']) as data:
        result['vocals_f0'] = {k: data[k] for k in data.files}
    return result


def _write_features(audio, paths, vocal_audio):
    from .vocal_alignment import extract_features
    import torch
    import soundfile as sf
    from demucs.api import Separator
    device = 'mps' if torch.backends.mps.is_available() else 'cuda' if torch.cuda.is_available() else 'cpu'
    separator = Separator('htdemucs', device=device, shifts=0)
    _, stems = separator.separate_audio_file(str(audio))
    waves = {'vocals': stems['vocals'], 'accompaniment': sum(w for name, w in stems.items() if name != 'vocals')}
    for name in paths:
        wave = waves['vocals' if name == 'vocals_f0' else name].cpu().numpy().T
        features = (extract_features if name == 'vocals_f0' else audio_features)(wave, separator.samplerate)
        partial = paths[name].with_suffix('.part')
        with partial.open('wb') as handle:
            np.savez_compressed(handle, **features)
        partial.replace(paths[name])
    partial = vocal_audio.with_suffix('.part.wav')
    sf.write(str(partial), waves['vocals'].cpu().numpy().T, separator.samplerate, subtype='FLOAT')
    partial.replace(vocal_audio)


def attack_proposal(note, features, max_shift=.18):
    """A clear same-pitch attack near this note, or None when the evidence is ambiguous."""
    pitch = note['pitch']
    times, salience, onsets = (features[k] for k in ('times', 'salience', 'onsets'))
    if not 36 <= pitch <= 96 or len(times) < 5:
        return None
    start, end = note['start'], note['end']
    radius = min(max_shift, max(.04, (end-start)*.6))
    row, attack = salience[pitch], onsets[pitch]
    nearby = (times >= start-.5) & (times <= end+.3)
    if not nearby.any():
        return None
    strength = float(np.max(row[nearby]))
    if strength <= 1e-6:
        return None
    # No movement on noise or a flat sustained tone; require a conspicuous local attack.
    floor = max(float(np.percentile(attack[nearby], 75))*3, float(np.max(attack[nearby]))*.22, 1e-7)
    peaks = np.flatnonzero((attack[1:-1] >= attack[:-2]) & (attack[1:-1] > attack[2:]))+1
    peaks = peaks[(abs(times[peaks]-start) <= radius) & (attack[peaks] >= floor)]
    proposals = []
    for index in peaks:
        at = float(times[index])
        before = row[(times >= at-.07) & (times < at-.02)]
        after = row[(times >= at+.02) & (times <= min(end+radius, at+.09))]
        if not len(before) or not len(after):
            continue
        low, high = float(np.median(before)), float(np.median(after))
        if high < strength*.18 or high < low*2:
            continue
        score = float(attack[index])*np.exp(-.5*((at-start)/max(.04, radius*.7))**2)
        proposals.append((score, at, float(attack[index]), high/max(low, 1e-8)))
    if not proposals:
        return None
    proposals.sort(reverse=True)
    best = proposals[0]
    if len(proposals) > 1 and proposals[1][0] > best[0]*.85 and abs(proposals[1][1]-best[1]) > .04:
        return None
    # A vowel's later loudness peak is not a new attack. If this pitch is already audible
    # at the model onset, do not delay it substantially just to reach the louder portion.
    if best[1]-start > .05 and np.interp(start, times, row) >= strength*.08:
        return None
    return {'time': best[1], 'strength': best[2], 'rise': best[3]}


def refine_onsets(notes, features):
    result = [dict(n) for n in notes]
    groups = collections.defaultdict(list)
    for i, n in enumerate(notes):
        if n['instrument'] != 'drums':
            groups[(n['instrument'], round(n['start'], 3))].append(i)
    changes = []
    for (instrument, _), indexes in groups.items():
        evidence = features.get('vocals' if instrument == 'voice' else 'accompaniment')
        if evidence is None:
            continue
        proposals = [(i, attack_proposal(notes[i], evidence)) for i in indexes]
        supported = [(i, p) for i, p in proposals if p is not None]
        if len(supported) < math.ceil(len(indexes)*.6):
            continue
        offsets = [p['time']-notes[i]['start'] for i, p in supported]
        shift = float(np.median(offsets))
        if abs(shift) < .015 or any(abs(value-shift) > .025 for value in offsets):
            continue
        # Keep a chord together and don't reorder adjacent attacks or create a negative pickup.
        start = notes[indexes[0]]['start']
        neighbors = [n['start'] for n in notes if n['instrument'] == instrument and n['start'] != start]
        before = max((t for t in neighbors if t < start), default=-1)
        after = min((t for t in neighbors if t > start), default=float('inf'))
        # Midpoints also prevent two independently moved neighbouring groups from crossing.
        if not max(0, (before+start)/2+.006) <= start+shift < (start+after)/2-.006:
            continue
        # A connected repetition can have a peak belonging to the previous syllable/note.
        # Without a separate release detector, leave this ambiguous articulation untouched.
        if any(any(n['instrument'] == instrument and n['pitch'] == notes[i]['pitch']
                   and n['start'] < start and n['end'] >= start-.04 for n in notes) for i in indexes):
            continue
        for i in indexes:
            result[i]['start'] = round(notes[i]['start']+shift, 6)
            result[i]['end'] = round(notes[i]['end']+shift, 6)
            changes.append({'index': i, 'pitch': notes[i]['pitch'], 'instrument': instrument,
                            'before': notes[i]['start'], 'after': result[i]['start'], 'shift': round(shift, 6)})
    releases = []
    by_pitch = collections.defaultdict(list)
    for i, n in enumerate(notes):
        by_pitch[(n['instrument'], n['pitch'])].append(i)
    for indexes in by_pitch.values():
        indexes.sort(key=lambda i: notes[i]['start'])
        for i, j in zip(indexes, indexes[1:]):
            if notes[i]['end'] <= notes[j]['start']+1e-6 and result[i]['end'] > result[j]['start']+1e-6:
                releases.append({'index': i, 'before': result[i]['end'], 'after': result[j]['start']})
                result[i]['end'] = result[j]['start']
    return result, {'version': VERSION, 'method': 'separated-audio-pitch-attacks',
                    'changed_notes': len({c['index'] for c in changes+releases}), 'changed_onsets': len(changes),
                    'changes': changes, 'release_adjustments': releases}


def write_transcription_midi(path, notes, template, *, add_voice=False):
    """Keep all instrument programs from the original MIDI, and write corrected seconds directly."""
    original = mido.MidiFile(str(template))
    midi = mido.MidiFile(type=1, ticks_per_beat=480)
    midi.tracks.append(mido.MidiTrack([mido.MetaMessage('set_tempo', tempo=500000)]))
    grouped = collections.defaultdict(list)
    for n in notes:
        grouped[n['instrument']].append(n)
    if add_voice and 'voice' in grouped and not any(track.name.lower() == 'voice' for track in original.tracks):
        # A mix can contain no voice track at all; the separated vocal still needs
        # its own program. A second MIDI port avoids changing an occupied channel.
        used = {m.channel for track in original.tracks for m in track if hasattr(m, 'channel')}
        channel = next((c for c in range(16) if c != 9 and c not in used), None)
        voice = original.add_track('voice')
        if channel is None:
            voice.append(mido.MetaMessage('midi_port', port=1))
            channel = 0
        voice.append(mido.Message('program_change', channel=channel, program=52))
    for old in original.tracks:
        instrument = old.name.lower().replace(' ', '_')
        if instrument not in grouped:
            continue
        track = mido.MidiTrack([mido.MetaMessage('track_name', name=old.name)])
        setup = [m.copy(time=0) for m in old if m.type in ('program_change', 'control_change', 'midi_port')]
        track.extend(setup)
        channel = next((m.channel for m in old if m.type == 'note_on'),
                       next((m.channel for m in old if m.type == 'program_change'), 0))
        velocity = next((m.velocity for m in old if m.type == 'note_on' and m.velocity), 80)
        points = []
        for n in grouped.pop(instrument):
            a, b = round(n['start']*960), round(n['end']*960)
            points.append((max(0, a), 1, mido.Message('note_on', channel=channel, note=n['pitch'], velocity=n.get('velocity', velocity))))
            points.append((max(a+1, b), 0, mido.Message('note_off', channel=channel, note=n['pitch'], velocity=0)))
        previous = 0
        for tick, _, message in sorted(points, key=lambda p: (p[0], p[1])):
            track.append(message.copy(time=tick-previous)); previous = tick
        midi.tracks.append(track)
    if grouped:
        raise ValueError('校时 MIDI 缺少原始乐器映射：'+', '.join(grouped))
    midi.save(str(path))
