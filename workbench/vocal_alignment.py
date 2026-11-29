"""Conservative vocal boundary alignment against a short-window fundamental contour.

Only connected, monophonic changes of pitch or clear silence-to-voicing entries can
move. Repeated notes, breath/consonant attacks, rests, polyphony and unsupported
pitches keep their timing. Vowel swells alone are never treated as new notes.
"""
import copy

import numpy as np

VERSION = 1


def extract_features(wave, rate, *, window_seconds=.06, hop_seconds=.01,
                     fmin=75., fmax=1100.):
    """Return frame-centred F0/voicing features from mono or samples-by-channels audio.

    Uses the cumulative normalized difference of a finite-window autocorrelation.
    Work is batched so a whole song needs only small FFT buffers; no model is loaded.
    ``pitch`` is continuous MIDI pitch, NaN on frames without convincing periodicity.
    """
    wave = np.asarray(wave, dtype=np.float32)
    if (wave.ndim not in (1, 2) or not np.isfinite(wave).all() or rate <= 0
            or not 0 < fmin < fmax < rate/2 or window_seconds <= 0 or hop_seconds <= 0):
        raise ValueError('Expected finite mono/stereo audio and valid F0/frame limits.')
    if wave.ndim == 2:
        if wave.shape[1] == 0:
            raise ValueError('Audio must contain at least one channel.')
        wave = wave.mean(axis=1)
    empty = {key: np.zeros(0, dtype=np.float32)
             for key in ('times', 'pitch', 'f0_hz', 'confidence', 'rms', 'ambiguity')}
    empty['voiced'] = np.zeros(0, dtype=bool)
    if not len(wave):
        return empty
    # Low-pass before decimation; the centered FIR does not change the time origin.
    factor = max(1, int(rate // 11025))
    if factor > 1:
        x = np.arange(-32, 33)
        kernel = np.sinc(x/factor)*np.hanning(len(x))
        wave = np.convolve(np.pad(wave, (32, 32)), kernel/kernel.sum(), mode='valid')[::factor]
        rate /= factor
    size = max(8, round(rate*window_seconds))
    hop = max(1, round(rate*hop_seconds))
    low, high = max(2, int(rate/fmax)), min(size//2, int(np.ceil(rate/fmin)))
    if high <= low+2:
        raise ValueError('The analysis window is too short for the requested F0 range.')
    count = (len(wave)-1)//hop+1
    times = np.arange(count)*hop/rate
    padded = np.pad(wave, (size//2, size//2+hop))
    frames = np.lib.stride_tricks.sliding_window_view(padded, size)[::hop][:count]
    pitches = np.full(count, np.nan, dtype=np.float32)
    confidence = np.zeros(count, dtype=np.float32)
    rms = np.zeros(count, dtype=np.float32)
    ambiguity = np.ones(count, dtype=np.float32)
    fft_size = 1 << (2*size-1).bit_length()
    lags = np.arange(1, high+2)
    for begin in range(0, count, 256):
        block = np.array(frames[begin:begin+256], dtype=np.float64)
        block -= block.mean(axis=1, keepdims=True)
        rms[begin:begin+len(block)] = np.sqrt(np.mean(block*block, axis=1))
        fft = np.fft.rfft(block, n=fft_size, axis=1)
        ac = np.fft.irfft(fft*fft.conj(), n=fft_size, axis=1).real
        energy = np.pad(np.cumsum(block*block, axis=1), ((0, 0), (1, 0)))
        difference = np.maximum(0, energy[:, size-lags] + energy[:, -1, None]
                                - energy[:, lags] - 2*ac[:, lags])
        cmnd = difference*lags/np.maximum(np.cumsum(difference, axis=1), 1e-15)
        for row in range(len(block)):
            values = cmnd[row]
            minima = np.flatnonzero((values[1:-1] <= values[:-2])
                                   & (values[1:-1] < values[2:]))+1
            minima = minima[(minima+1 >= low) & (minima+1 <= high)]
            if not len(minima):
                continue
            # First strong period avoids mistaking its multiples for lower octaves.
            strong = minima[values[minima] < .2]
            chosen = int(strong[0] if len(strong) else minima[np.argmin(values[minima])])
            strength = 1-float(values[chosen])
            confidence[begin+row] = max(0., strength)
            if strength < .75 or rms[begin+row] < 1e-5:
                continue
            left, centre, right = values[chosen-1:chosen+2]
            denominator = left-2*centre+right
            adjustment = .5*(left-right)/denominator if abs(denominator) > 1e-12 else 0.
            lag = chosen+1+np.clip(adjustment, -.5, .5)
            pitch = 69+12*np.log2(rate/lag/440.)
            other_pitches = 69+12*np.log2(rate/(minima+1)/440.)
            pc_distance = abs((other_pitches-pitch+6) % 12-6)
            multiples = (minima+1)/lag
            harmonically_related = abs(multiples-np.rint(multiples)) < .07
            competitors = minima[(pc_distance > .8) & ~harmonically_related & (values[minima] < .3)]
            # A second nearly as periodic, differently pitched solution is ambiguous.
            competing = max([1-float(values[k]) for k in competitors], default=0.)
            ambiguity[begin+row] = competing/max(strength, 1e-12)
            pitches[begin+row] = pitch
    floor = max(1e-5, float(np.percentile(rms, 95))*.015)
    pitches[rms < floor] = np.nan
    return {'times': times, 'pitch': pitches, 'f0_hz': 440*2**((pitches-69)/12),
            'voiced': np.isfinite(pitches), 'confidence': confidence, 'rms': rms, 'ambiguity': ambiguity}


# Alias used by the other audio evidence modules.
audio_features = extract_features


def _feature_arrays(features):
    if not features:
        return None
    try:
        times, pitch, confidence = (np.asarray(features[k], dtype=float)
                                    for k in ('times', 'pitch', 'confidence'))
        ambiguity = np.asarray(features.get('ambiguity', np.zeros(len(times))), dtype=float)
    except (KeyError, TypeError, ValueError):
        return None
    if (times.ndim != 1 or len(times) < 5 or any(a.shape != times.shape for a in (pitch, confidence, ambiguity))
            or not np.isfinite(times).all() or not np.all(np.diff(times) > 0)):
        return None
    valid = np.isfinite(pitch) & np.isfinite(confidence) & (confidence >= .8) & (ambiguity < .97)
    return times, pitch, confidence, valid


def _pitch_match(pitch, target):
    return abs(pitch-target) <= .65


def _transition_candidates(before, after, arrays, octave, max_shift):
    times, pitch, confidence, valid = arrays
    boundary = float(after['start'])
    old = valid & _pitch_match(pitch, before['pitch']+octave)
    new = valid & _pitch_match(pitch, after['pitch']+octave)
    hop = float(np.median(np.diff(times)))
    support = max(3, int(np.ceil(.03/hop-1e-6)))
    bridge = max(2, int(np.ceil(.06/hop)))
    candidates = []
    # Stable old and new tones may be separated by a few mixed transition frames.
    for j in np.flatnonzero(new & (abs(times-boundary) <= max_shift+.04)):
        if j and new[j-1]:
            continue
        if j+support > len(times) or not new[j:j+support].all():
            continue
        previous = np.flatnonzero(old[max(0, j-bridge-support):j])+max(0, j-bridge-support)
        if not len(previous):
            continue
        k = int(previous[-1])
        if k-support+1 < 0 or not old[k-support+1:k+1].all() or j-k > bridge:
            continue
        if np.any(confidence[k+1:j] < .55):
            continue
        # Midpoint between the last stable old and first stable new frame removes
        # the centered-window delay without following a later loudness maximum.
        at = float((times[k]+times[j])/2)
        if abs(at-boundary) > max_shift or abs(at-before['end']) > max_shift:
            continue
        strength = float(min(confidence[k-support+1:k+1].mean(), confidence[j:j+support].mean()))
        candidates.append({'time': at, 'confidence': strength, 'octave': octave,
                           'old_last': float(times[k]), 'new_first': float(times[j])})
    return candidates


def _entry_candidate(note, arrays, rms, max_shift):
    """An isolated silence-to-voicing entry, excluding consonants and pitched slides."""
    times, pitch, confidence, valid = arrays
    around = (times >= note['start']-max_shift-.1) & (times <= note['start']+max_shift+.1)
    level = float(np.max(rms[around])) if around.any() else 0.
    if level <= 1e-5:
        return None
    quiet = rms < max(1e-5, level*.06)
    hop = float(np.median(np.diff(times)))
    support = max(4, int(np.ceil(.04/hop-1e-6)))
    proposals = []
    for octave in (-12, 0, 12):
        match = valid & _pitch_match(pitch, note['pitch']+octave)
        for j in np.flatnonzero(match & (abs(times-note['start']) <= max_shift)):
            if j and match[j-1]:
                continue
            if j+support > len(times) or not match[j:j+support].all():
                continue
            before = (times >= times[j]-.1) & (times <= times[j]-.035)
            if before.sum() < 4 or not quiet[before].all():
                continue
            # Audible unpitched consonants or a slide before this stable pitch are
            # part of the syllable. Do not mistake its later vowel for a fresh entry.
            between = (times >= min(note['start'], times[j])-.025) & (times < times[j]-.035)
            if between.any() and not quiet[between].all():
                continue
            at = float(times[j])
            if at < 0 or at >= note['end']-.06:
                continue
            proposals.append({'time': at, 'octave': octave,
                              'confidence': float(confidence[j:j+support].mean())})
    return proposals[0] if len(proposals) == 1 else None


def align_vocals(notes, features, *, max_shift=.25):
    """Move supported monophonic pitch boundaries, preserving notes and their order.

    Every candidate is matched against the complete connected note chain, with a
    single octave relation and monotonic boundary positions. Low-confidence chains
    and competing nearby repetitions are retained rather than guessed.
    """
    result = copy.deepcopy(notes)
    report = {'version': VERSION, 'changed_notes': 0, 'changed_boundaries': 0,
              'changes': [], 'uncertain': [], 'method': 'short-window-f0-transitions'}
    arrays = _feature_arrays(features)
    if arrays is None:
        report['skipped'] = 'missing_or_insufficient_f0'
        return result, report
    if not 0 < max_shift <= .25:
        raise ValueError('max_shift must be positive and no more than 250 ms.')
    times, pitch, confidence, valid = arrays
    voice = sorted((i for i, n in enumerate(notes) if n.get('instrument') == 'voice'),
                   key=lambda i: (notes[i]['start'], notes[i]['end'], notes[i]['pitch']))
    # A note overlapping any other vocal note is not an isolated lead voice.
    polyphonic = set()
    active = []
    for i in voice:
        active = [j for j in active if notes[j]['end'] > notes[i]['start']+.012]
        if active:
            polyphonic.update(active)
            polyphonic.add(i)
        active.append(i)
    report['retained_polyphonic_notes'] = len(polyphonic)
    chains = []
    for i in voice:
        if i in polyphonic:
            if chains and chains[-1]:
                chains.append([])
            continue
        if not chains or not chains[-1] or abs(notes[chains[-1][-1]]['end']-notes[i]['start']) > .035:
            chains.append([i])
        else:
            chains[-1].append(i)
    for chain in chains:
        if len(chain) < 2:
            continue
        # Determine an octave relation from all the phrase's interior frames. This
        # cannot freely switch octave at each candidate and follow a harmony instead.
        octave_scores = []
        for octave in (-12, 0, 12):
            supported = total = 0
            for i in chain:
                n = notes[i]
                mask = valid & (times >= n['start']+.06) & (times <= n['end']-.06)
                total += int(mask.sum())
                supported += int((mask & _pitch_match(pitch, n['pitch']+octave)).sum())
            octave_scores.append((supported/max(total, 1), octave, supported))
        octave_scores.sort(reverse=True)
        agreement, octave, supported = octave_scores[0]
        if agreement < .55 or supported < 6 or agreement-octave_scores[1][0] < .25:
            report['uncertain'].append({'indexes': chain, 'reason': 'uncertain_phrase_pitch_or_octave'})
            continue
        candidates = []
        for left, right in zip(chain, chain[1:]):
            a, b = notes[left], notes[right]
            if a['pitch'] == b['pitch'] or abs(a['pitch']-b['pitch']) >= 12:
                candidates.append([{'time': b['start'], 'fixed': True}])
                continue
            proposals = _transition_candidates(a, b, arrays, octave, max_shift)
            if not proposals:
                candidates.append([{'time': b['start'], 'fixed': True}])
                report['uncertain'].append({'index': right, 'reason': 'ambiguous_or_missing_pitch_transition'})
            else:
                candidates.append(proposals + [{'time': b['start'], 'fixed': True}])
        # Dynamic programming across the phrase permits correcting several early
        # transitions together without reversing their order or erasing short notes.
        states = [(0., [], float(notes[chain[0]]['start']))]
        for index, choices in enumerate(candidates):
            expanded = []
            for choice in choices:
                viable = [(cost, path, at) for cost, path, at in states if choice['time']-at >= .04]
                if not viable:
                    continue
                for cost, path, _ in sorted(viable, key=lambda s: s[0])[:2]:
                    penalty = 1. if choice.get('fixed') and len(choices) > 1 else 0.
                    penalty += abs(choice['time']-notes[chain[index+1]]['start'])*.2
                    expanded.append((cost+penalty, path+[choice], choice['time']))
            states = expanded
            if not states:
                break
        states = [s for s in states if notes[chain[-1]]['end']-s[2] >= .04]
        if not states:
            report['uncertain'].append({'indexes': chain, 'reason': 'no_monotonic_alignment'})
            continue
        states.sort(key=lambda s: s[0])
        if (len(states) > 1 and states[1][0]-states[0][0] < .025
                and any(abs(a['time']-b['time']) > .04 for a, b in zip(states[0][1], states[1][1]))):
            report['uncertain'].append({'indexes': chain, 'reason': 'competing_monotonic_alignments'})
            continue
        _, chosen, _ = states[0]
        for left, right, proposal in zip(chain, chain[1:], chosen):
            if proposal.get('fixed') or abs(proposal['time']-notes[right]['start']) < .015:
                continue
            at = round(proposal['time'], 5)
            result[left]['end'] = at
            result[right]['start'] = at
            report['changes'].append({'index': right, 'previous_index': left,
                                      'before': float(notes[right]['start']), 'after': at,
                                      'previous_end_before': float(notes[left]['end']), 'previous_end_after': at,
                                      'shift_ms': round((at-notes[right]['start'])*1000, 2),
                                      'confidence': round(proposal['confidence'], 4),
                                      'octave': octave, 'reason': 'sustained_f0_pitch_transition'})
    # Phrase entries need a stronger gate than inner pitch transitions: the audio
    # must go directly from silence to a stable matching fundamental. Consonants,
    # breath and slide-ins make the evidence ambiguous and retain the original time.
    rms = np.asarray(features.get('rms', []), dtype=float)
    if rms.shape == times.shape and np.isfinite(rms).all():
        for position, i in enumerate(voice):
            n = notes[i]
            if i in polyphonic:
                continue
            previous_end = max((notes[j]['end'] for j in voice[:position]), default=-1.)
            if n['start']-previous_end < .15:
                continue
            entry = _entry_candidate(n, arrays, rms, max_shift)
            if entry is None:
                report['uncertain'].append({'index': i, 'reason': 'entry_retained_without_clear_silence_to_voicing'})
                continue
            if abs(entry['time']-n['start']) < .015:
                continue
            at = round(entry['time'], 5)
            if at <= previous_end+.06 or at >= result[i]['end']-.06:
                continue
            result[i]['start'] = at
            report['changes'].append({'index': i, 'previous_index': None,
                                      'before': float(n['start']), 'after': at,
                                      'shift_ms': round((at-n['start'])*1000, 2),
                                      'confidence': round(entry['confidence'], 4),
                                      'octave': entry['octave'], 'reason': 'silence_to_stable_f0'})
    report['changed_boundaries'] = len(report['changes'])
    report['changed_notes'] = sum(before != after for before, after in zip(notes, result))
    return result, report
