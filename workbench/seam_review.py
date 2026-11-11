"""Recheck very short notes at MuScriptor's five-second chunk seams.

A seam triggers two context-shifted model inferences, not deletion by duration. Only
disagreement from BOTH inferences plus absent pitch/attack evidence can remove a note.
Neighbouring notes and breaths are never stretched to fill its place.
"""
import copy

import numpy as np

VERSION = 1


def boundary_candidates(notes):
    result = []
    for i, n in enumerate(notes):
        if n['instrument'] == 'drums' or not 0 < n['end']-n['start'] <= .080001:
            continue
        boundary = round((n['start']+n['end'])/10)*5.
        if boundary > 0 and min(abs(n['start']-boundary), abs(n['end']-boundary)) <= .100001:
            result.append({'index': i, 'boundary': boundary})
    return result


def _absence(note, data):
    """Conservative absence on the shared feature scale; missing/silent data is unknown."""
    if data is None or not 36 <= note['pitch'] <= 96:
        return None
    times = data['times']
    mask = (times >= note['start']) & (times <= note['end'])
    if mask.sum() < 2:
        return None
    energy = np.max(data['salience'][:, mask], axis=1)
    reference = float(energy.max())
    pitch_energy = float(energy[note['pitch']])
    attacks = (times >= note['start']-.02) & (times <= note['end']+.02)
    pitch_attack = float(data['onsets'][note['pitch'], attacks].max())
    if reference < 1e-6:
        return None
    return {'absent': pitch_energy <= reference*.025 and pitch_attack <= reference*.015,
            'pitch_energy': pitch_energy, 'reference_energy': reference, 'pitch_attack': pitch_attack}


def _contradicts(note, prediction):
    same = [n for n in prediction if n['instrument'] == note['instrument']]
    if any(n['pitch'] == note['pitch'] and n['end'] >= note['start']-.03
           and n['start'] <= note['end']+.03 for n in same):
        return False
    # An empty/failed transcription is not evidence against the original.
    return any(max(0, min(n['end'], note['end'])-max(n['start'], note['start']))
               >= .8*(note['end']-note['start']) for n in same)


def review_seams(notes, probes, evidence):
    result = copy.deepcopy(notes)
    candidates = boundary_candidates(notes)
    report = {'version': VERSION, 'method': 'two-shifted-contexts-and-audio',
              'candidate_notes': len(candidates), 'changed_notes': 0, 'removed_notes': 0,
              'changes': [], 'uncertain': []}
    for candidate in candidates:
        i, boundary = candidate['index'], candidate['boundary']
        n = notes[i]
        stem = 'vocals' if n['instrument'] == 'voice' else 'accompaniment'
        predictions = probes.get((stem, boundary), [])
        proof = _absence(n, evidence.get(stem))
        adjacent_same = any(j != i and other['instrument'] == n['instrument'] and other['pitch'] == n['pitch']
                            and min(abs(other['end']-n['start']), abs(n['end']-other['start'])) <= .02
                            for j, other in enumerate(notes))
        group = [j for j, other in enumerate(notes) if other['instrument'] == n['instrument']
                 and abs(other['start']-n['start']) < .001 and abs(other['end']-n['end']) < .001]
        supported_chord = len(group) > 1 and any(
            (p := _absence(notes[j], evidence.get(stem))) is None or not p['absent'] for j in group)
        if (len(predictions) != 2 or not all(_contradicts(n, p) for p in predictions)
                or proof is None or not proof['absent'] or supported_chord or adjacent_same):
            report['uncertain'].append(dict(candidate, note=copy.deepcopy(n),
                                             reason='双窗口或音频证据不足，保留原音'))
            continue
        result[i] = None
        report['changes'].append({'index': i, 'before': copy.deepcopy(n), 'after': None,
                                  'boundary': boundary, 'evidence': proof,
                                  'reason': '两次错位窗口均识别为其他音，原短音没有独立音高或起音支持'})
    report['changed_notes'] = report['removed_notes'] = len(report['changes'])
    return [n for n in result if n is not None], report


def infer_review(model, notes, audio, vocal_source=None, cfg=1.):
    """Run on the already-loaded model. Return review metadata embedded in notes.json.

    Non-vocal windows use the original mix, as in the first pass. No forced instrument
    relabelling is applied. This deliberately retains ambiguous accompaniment notes.
    """
    import soundfile as sf
    import torch
    from muscriptor import NoteEndEvent
    from .timing import audio_features

    candidates = boundary_candidates(notes)
    requested = sorted({('vocals' if notes[c['index']]['instrument'] == 'voice' else 'accompaniment', c['boundary'])
                        for c in candidates})
    sources = {}
    if requested:
        wave, rate = sf.read(str(audio), dtype='float32', always_2d=True)
        sources['accompaniment'] = (wave, rate)
        if vocal_source is not None:
            wav, rate = vocal_source
            sources['vocals'] = (wav.cpu().numpy().T, rate)
    probes, evidence, windows = {}, {}, []
    for stem, boundary in requested:
        if stem not in sources:
            continue
        wave, rate = sources[stem]
        if stem not in evidence:
            evidence[stem] = audio_features(wave, rate)
        predictions = []
        for offset in (3., 2.):
            start = boundary-offset
            clip = wave[round(start*rate):round((start+5)*rate)]
            # Full context on both sides is required, including at the end of a recording.
            if len(clip) < round(5*rate):
                continue
            events = model.transcribe((torch.from_numpy(clip.T.copy()), rate), cfg_coef=cfg,
                                      instruments=['voice'] if stem == 'vocals' else None,
                                      use_sampling=False, prelude_forcing=True)
            predicted = [{'start': round(e.start_event.start_time+start, 6), 'end': round(e.end_time+start, 6),
                          'pitch': e.start_event.pitch, 'instrument': e.start_event.instrument}
                         for e in events if isinstance(e, NoteEndEvent)]
            predictions.append(predicted)
            windows.append({'source': stem, 'start': start, 'end': start+5, 'notes': predicted})
        probes[(stem, boundary)] = predictions
    reviewed, report = review_seams(notes, probes, evidence)
    report['reviewed_windows'] = len(windows)
    report['reviewed_candidates'] = sum(len(probes.get((
        'vocals' if notes[c['index']]['instrument'] == 'voice' else 'accompaniment', c['boundary']), [])) == 2
        for c in candidates)
    status = 'applied' if report['reviewed_candidates'] == len(candidates) else 'partial'
    return dict(report, status=status, notes=reviewed, windows=windows)
