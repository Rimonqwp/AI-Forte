"""Conservative piano cleanup from aligned accompaniment pitch evidence.

This is an audit, not chord-based reharmonisation. Weak notes are retained unless another
transcribed piano note explains them as a harmonic, or a neighbouring semitone has sustained
and onset evidence. All thresholds are ratios on a shared feature scale. They deliberately
leave ambiguous quiet notes alone; a missing pitch estimate is not proof of a wrong note.
"""
import copy

import numpy as np


def cleanup_piano(notes, features):
    """Return copied notes in their original order and an auditable change report.

    ``times`` is a strictly increasing seconds array; ``salience`` and ``onsets`` are
    nonnegative (128, T) arrays on one shared pitch scale, without per-pitch normalisation.
    Empty, silent or insufficient evidence leaves the notes unchanged. Metadata is preserved.
    """
    original = copy.deepcopy(notes)
    result = copy.deepcopy(notes)
    piano = [i for i, n in enumerate(original) if 'piano' in n.get('instrument', '')]
    report = {'method': 'conservative-audio-pitch-v1', 'input_notes': len(notes),
              'output_notes': len(notes), 'piano_notes': len(piano), 'changed_notes': 0,
              'removed_notes': 0, 'corrected_notes': 0, 'uncertain_notes': 0,
              'changes': [], 'uncertain': []}
    times = np.asarray(features.get('times', []), dtype=float)
    if times.ndim == 1 and not times.size:
        return result, report
    salience = np.asarray(features.get('salience', np.zeros((128, len(times)))), dtype=float)
    onsets = np.asarray(features.get('onsets', np.zeros((128, len(times)))), dtype=float)
    if times.ndim != 1 or salience.shape != (128, len(times)) or onsets.shape != salience.shape:
        raise ValueError('Pitch features must have shapes (T,), (128, T), (128, T).')
    if (not np.all(np.isfinite(times)) or not np.all(np.isfinite(salience))
            or not np.all(np.isfinite(onsets)) or np.any(np.diff(times) <= 0)
            or np.any(salience < 0) or np.any(onsets < 0)):
        raise ValueError('Pitch features must be finite, nonnegative and ordered in time.')
    if len(times) < 6 or not piano or not salience.any():
        return result, report
    frame = float(np.median(np.diff(times)))
    evidence = {}
    for i in piano:
        n = original[i]
        start, end, pitch = n['start'], n['end'], n['pitch']
        if (not 0 <= pitch < 128 or not np.isfinite(start+end) or end-start < .09
                or start < times[0]-frame or end > times[-1]+frame):
            continue
        sustain = np.flatnonzero((times >= start+.02) & (times < end-.01))
        attack = np.flatnonzero((times >= start-.035) & (times <= start+.045))
        if len(sustain) < 6 or len(attack) < 2:
            continue
        energy = np.quantile(salience[:, sustain], .75, axis=1)
        peaks = onsets[:, attack].max(axis=1)
        noise = float(np.quantile(energy[36:96], .75))
        onset_noise = float(np.quantile(peaks[36:96], .75))
        reference = float(energy[24:108].max())
        # A tiny residual after background subtraction is not independent pitch evidence.
        weak_floor = max(1e-12, 1.5*noise, .025*reference)
        evidence[i] = (sustain, attack, energy, peaks, noise, onset_noise, weak_floor)

    def change(i, action, reason, proof, after=None):
        report['changes'].append({'index': i, 'action': action, 'reason': reason,
                                  'before': original[i], 'after': copy.deepcopy(after), 'evidence': proof})
        result[i] = after

    def uncertain(i, reason, proof):
        report['uncertain'].append({'index': i, 'note': original[i], 'reason': reason, 'evidence': proof})

    def overlaps(a, b):
        return max(0., min(a['end'], b['end'])-max(a['start'], b['start']))

    # Duplicate entries of the same piano pitch require overlapping durations and one attack.
    # Keep the earlier entry, never merge or extend its duration beyond the transcription.
    for i in piano:
        if i not in evidence or result[i] is None:
            continue
        n = original[i]
        for j in piano:
            if j == i or result[j] is None or j not in evidence:
                continue
            other = original[j]
            if (other['instrument'] != n['instrument'] or other['pitch'] != n['pitch']
                    or (other['start'], j) >= (n['start'], i)
                    or n['start']-other['start'] > .04
                    or overlaps(n, other) < .8*max(n['end']-n['start'], other['end']-other['start'])):
                continue
            window = np.flatnonzero((times >= other['start']-.035) & (times <= n['start']+.045))
            curve = onsets[n['pitch'], window]
            strong = max(float(curve.max()), 1e-12)
            peaks = [k for k in range(1, len(curve)-1)
                     if curve[k] > curve[k-1] and curve[k] >= curve[k+1] and curve[k] >= .3*strong]
            # No audible attack is uncertainty, not permission to discard a quiet note.
            if strong > 1e-12 and len(peaks) == 1:
                change(i, 'remove_duplicate', '重叠同音仅有一次清晰起音证据',
                       {'reference_index': j, 'onset_separation_seconds': n['start']-other['start'],
                        'independent_attacks': 1})
                break

    for i in piano:
        if i not in evidence or result[i] is None:
            continue
        n = original[i]
        pitch = n['pitch']
        sustain, attack, energy, peaks, noise, onset_noise, weak_floor = evidence[i]
        source_energy, source_attack = float(energy[pitch]), float(peaks[pitch])
        if source_energy > weak_floor:
            continue
        changed = False
        # The lower explanation must exist in the transcription and cover the candidate.
        for j in piano:
            if j == i or result[j] is None:
                continue
            lower = result[j]
            if (lower['instrument'] != n['instrument'] or pitch-lower['pitch'] not in (12, 19, 24, 28)
                    or abs(lower['start']-n['start']) > .035
                    or overlaps(n, lower) < .9*(n['end']-n['start'])):
                continue
            lp = lower['pitch']
            low_energy, low_attack = float(energy[lp]), float(peaks[lp])
            proof = {'reference_index': j, 'harmonic_interval': pitch-lp,
                     'pitch_energy': source_energy, 'reference_energy': low_energy,
                     'pitch_onset': source_attack, 'reference_onset': low_attack,
                     'weak_floor': weak_floor}
            supported = (salience[lp, sustain] > max(4*noise, 1e-12)) & (
                salience[pitch, sustain] <= .08*salience[lp, sustain])
            coverage = float(supported.mean())
            proof['harmonic_explanation_coverage'] = coverage
            if (low_energy >= max(8*source_energy, 5*noise, 1e-10) and coverage >= .9
                    and low_attack >= max(3*onset_noise, .08*low_energy, 1e-10)
                    and source_attack <= .08*low_attack):
                change(i, 'remove_harmonic', '钢琴弱音无独立起音，持续被同步低音的谐波解释', proof)
                changed = True
                break
            uncertain(i, '疑似谐波音，但独立音高或起音证据不足以删除', proof)
        if changed:
            continue
        neighbours = [p for p in (pitch-1, pitch+1) if 0 <= p < 128]
        if not neighbours:
            continue
        target = max(neighbours, key=lambda p: energy[p])
        target_energy, target_attack = float(energy[target]), float(peaks[target])
        if target_energy < max(8*source_energy, 4*weak_floor):
            continue
        dominance = (salience[target, sustain] >= 8*salience[pitch, sustain]) & (
            salience[target, sustain] >= max(4*noise, .15*target_energy, 1e-10))
        coverage = float(dominance.mean())
        proof = {'pitch_energy': source_energy, 'target_energy': target_energy,
                 'pitch_onset': source_attack, 'target_onset': target_attack,
                 'target_pitch': target, 'dominance_coverage': coverage, 'weak_floor': weak_floor}
        collision = any(j != i and other is not None and other['instrument'] == n['instrument']
                        and other['pitch'] == target and overlaps(n, other) > 0
                        for j, other in enumerate(result))
        if (coverage >= .9 and not collision
                and target_attack >= max(4*source_attack, 3*onset_noise, .08*target_energy, 1e-10)):
            after = dict(result[i], pitch=int(target))
            change(i, 'correct_semitone', '相邻半音在完整时值及起音均有显著更强的音频证据', proof, after)
        else:
            uncertain(i, '邻音可能更强，但持续证据、独立起音或重叠检查未通过',
                      dict(proof, would_overlap_existing_note=collision))
    changed_indices = {c['index'] for c in report['changes']}
    report['uncertain'] = [c for c in report['uncertain'] if c['index'] not in changed_indices]
    report['uncertain_notes'] = len({c['index'] for c in report['uncertain']})
    result = [n for n in result if n is not None]
    report['output_notes'] = len(result)
    report['changed_notes'] = len(report['changes'])
    report['removed_notes'] = sum(c['after'] is None for c in report['changes'])
    report['corrected_notes'] = report['changed_notes']-report['removed_notes']
    return result, report
