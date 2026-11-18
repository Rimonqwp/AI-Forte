"""Distinguish the native vocal track from backing notes audible in a full-mix F0 contour."""
import math

import numpy as np


# The two entry points used by the workbench keep the polyphonic F0 extractor
# and the initial note vote identical for the baseline and the reviewed melody.
def evidence(audio, cache, digest):
    from .mix_pitch import evidence as extract
    return extract(audio, cache, digest)


def score_notes(notes, grid, pitch, confidence, *, report=None):
    from .mix_pitch import score_notes as initial_score
    refined = initial_score(notes, grid, pitch, confidence, report=report)
    return review_mix_notes(notes, refined, pitch, confidence, report=report)


def review_mix_notes(native_notes, refined_notes, pitch, confidence, *, frame=.01, report=None):
    """Check absolute pitches only. Keep the transcribed note boundaries and articulations."""
    size = len(pitch)
    vocal = np.zeros((128, size), dtype=bool)
    instruments = np.zeros_like(vocal)

    def span(note):
        start = max(0, math.ceil(note['start']/frame-1e-8))
        end = max(0, min(size, math.ceil(note['end']/frame-1e-8)))
        return slice(start, end)

    for note in native_notes:
        if note['instrument'] == 'voice':
            vocal[note['pitch'], span(note)] = True
        elif note['instrument'] != 'drums':
            instruments[note['pitch'], span(note)] = True

    checked, changes = [], []
    for note in refined_notes:
        if note['instrument'] != 'voice':
            checked.append(note)
            continue
        region = span(note)
        contour, strength = pitch[region], confidence[region]
        key = note['pitch']
        if len(contour) < 4:
            checked.append(note)
            continue
        sung = vocal[:, region]
        matches = np.abs(contour-key) <= .65
        consensus = sung[key] & matches & (strength >= .45)
        if (np.count_nonzero(consensus) >= max(4, math.ceil(.35*len(contour)))
                and np.convolve(consensus, [1, 1, 1, 1], mode='valid').max() == 4):
            checked.append(dict(note, pitch_confirmed=True))
            continue
        # Only override a weak contour that follows a documented backing pitch. A
        # native harmony, a confident acoustic disagreement or a short overlap
        # is insufficient to assign a different pitch to the singer.
        if (sung[key].any() or instruments[key, region].mean() < .75
                or matches.mean() < .5 or np.quantile(strength, .9) >= .4):
            checked.append(note)
            continue
        coverage = sung.mean(axis=1)
        candidates = np.flatnonzero(coverage >= .25)
        if len(candidates) == 1:
            target = int(candidates[0])
            # A sustained native note may release halfway through its final grid cell.
            # Check that it was already held for an entire cell and crosses this onset.
            previous = vocal[target, max(0, region.start-len(contour)):region.start]
            held = (len(previous) == len(contour) and previous.all()
                    and sung[target, :(len(contour)+1)//2].all())
            if abs(target-key) >= 5 and (coverage[target] >= .75 or held):
                changes.append({'start': note['start'], 'end': note['end'], 'from': key, 'to': target})
                note = dict(note, pitch=target)
        checked.append(note)
    if report is not None:
        report['backing_conflicts'] = changes
        report['confirmed_pitches'] = sum(note.get('pitch_confirmed', False) for note in checked
                                          if note['instrument'] == 'voice')
    return checked
