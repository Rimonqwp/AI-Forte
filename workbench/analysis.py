"""Tempo, downbeat and key from transcribed notes, so the arranger needs no per-song constants.

All estimates assume one steady tempo and 4/4, which suits most pop songs; the result
records the evidence so the page can show how sure it is.
"""
import collections
import math

import numpy as np

KICK = {35, 36}
SNARE = {38, 40, 37, 39}
FLAT_KEYS = {5, 10, 3, 8, 1, 6}  # F Bb Eb Ab Db Gb major spell with flats
SHARP_NAMES = 'C C# D D# E F F# G G# A A# B'.split()
FLAT_NAMES = 'C Db D Eb E F Gb G Ab A Bb B'.split()
MAJOR_PROFILE = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
MINOR_PROFILE = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]


def is_bass(instrument):
    return 'bass' in instrument


def onset_weight(note):
    if note['instrument'] == 'drums':
        if note['pitch'] in KICK: return 2.
        if note['pitch'] in SNARE: return 1.5
        return .4
    if is_bass(note['instrument']): return 1.2
    if note['instrument'] == 'voice': return .6
    return .5


def grid_fit(times, weights, bpm):
    """How tightly onsets sit on one tempo's sixteenth grid (0-1), and where that grid lies.

    Each onset becomes a unit vector at its angle within a sixteenth; on-grid onsets point the
    same way, so the weighted mean vector is long. A grid twice as fine fits equally well,
    which is why the caller only compares a tempo with its own doubles and halves.
    """
    period = 60/bpm/4
    z = (weights*np.exp(2j*np.pi*times/period)).sum()/weights.sum()
    return abs(z), (np.angle(z)/(2*np.pi)*period) % period


def estimate_tempo(notes):
    """Tempo from how onsets line up on a sixteenth grid, then the beat among the four sixteenths.

    Autocorrelation was fooled by syncopation: kicks every three sixteenths made 4/3 of the
    real tempo look strongest. Grid fit cannot pick such a tempo, because the real sixteenths
    do not land on its grid.
    """
    times = np.array([n['start'] for n in notes])
    weights = np.array([onset_weight(n) for n in notes])
    tempos = np.arange(50, 220.01, .05)
    fits = np.array([grid_fit(times, weights, bpm)[0] for bpm in tempos])
    best = tempos[int(fits.argmax())]
    # The best peak and its octave relatives; among those that fit nearly as well, prefer the
    # usual counting range around 100 BPM (64 vs 128, 80 vs 160 are the same grid).
    options = []
    for factor in (.25, .5, 1, 2, 4):
        target = best*factor
        if not 60 <= target <= 180:
            continue
        near = (tempos > target*.985) & (tempos < target*1.015)
        if near.any():
            k = int(np.flatnonzero(near)[fits[near].argmax()])
            options.append((tempos[k], fits[k]))
    top = max(fit for _, fit in options) if options else 0
    candidates = [bpm for bpm, fit in options if fit >= .8*top] or [best]
    coarse = min(candidates, key=lambda bpm: abs(math.log2(bpm/100)))
    fine = np.arange(coarse-.3, coarse+.301, .01)
    bpm = float(fine[int(np.argmax([grid_fit(times, weights, b)[0] for b in fine]))])
    _, offset = grid_fit(times, weights, bpm)
    # The beat is the sixteenth position where drums and bass land most.
    sixteenth = 60/bpm/4
    strong = [0.]*4
    for n in notes:
        weight = (n['instrument'] == 'drums' and n['pitch'] in KICK | SNARE)*1. + is_bass(n['instrument'])*.6
        if weight:
            position = (n['start']-offset)/sixteenth
            if abs(position-round(position)) < .3:
                strong[round(position) % 4] += weight
    phase = offset+max(range(4), key=lambda i: strong[i])*sixteenth
    return round(bpm, 2), phase


def estimate_downbeat(notes, bpm, phase):
    """Of the four beat phases, the bar starts where kicks and bass roots land most."""
    period = 60/bpm
    weight = [0.]*4
    for n in notes:
        strong = (n['instrument'] == 'drums' and n['pitch'] in KICK)*1. + is_bass(n['instrument'])*.6
        if not strong: continue
        beat = (n['start']-phase)/period
        if abs(beat-round(beat)) < .2:
            weight[round(beat) % 4] += strong
    downbeat = max(range(4), key=lambda i: weight[i])
    total = sum(weight) or 1.
    return phase+downbeat*period, weight[downbeat]/total


def estimate_key(notes):
    """Krumhansl-Schmuckler on duration-weighted pitch classes; returns the relative-major tonic too."""
    hist = [0.]*12
    for n in notes:
        if n['instrument'] == 'drums': continue
        hist[n['pitch'] % 12] += (n['end']-n['start'])*(1.5 if is_bass(n['instrument']) else 1.)
    def corr(profile, tonic):
        rotated = profile[-tonic:]+profile[:-tonic] if tonic else profile
        return float(np.corrcoef(hist, rotated)[0, 1])
    options = [(corr(MAJOR_PROFILE, t), t, 'major') for t in range(12)]+[(corr(MINOR_PROFILE, t), t, 'minor') for t in range(12)]
    options.sort(reverse=True)
    score, tonic, mode = options[0]
    major_tonic = tonic if mode == 'major' else (tonic+3) % 12
    names = FLAT_NAMES if major_tonic in FLAT_KEYS else SHARP_NAMES
    return {'tonic': tonic, 'mode': mode, 'major_tonic': major_tonic, 'name': names[tonic]+('' if mode == 'major' else 'm'),
            'confidence': round(score-options[1][0], 3), 'spelling': 'flat' if names is FLAT_NAMES else 'sharp'}


def diatonic_chords(key):
    """I ii iii IV V vi of the relative major; the diminished vii is left out on purpose."""
    names = FLAT_NAMES if key['spelling'] == 'flat' else SHARP_NAMES
    root = key['major_tonic']
    chords = collections.OrderedDict()
    for degree, quality in ((0, ''), (2, 'm'), (4, 'm'), (5, ''), (7, ''), (9, 'm')):
        r = (root+degree) % 12
        third = 3 if quality else 4
        chords[names[r]+quality] = (r, (r+third) % 12, (r+7) % 12)
    tonic_name = names[key['tonic']]+('' if key['mode'] == 'major' else 'm')
    return chords, tonic_name


def analyse(notes):
    notes = [n for n in notes if n['end'] > n['start']]
    if len(notes) < 20:
        raise ValueError('识别到的音符太少，无法估计节拍。')
    bpm, phase = estimate_tempo(notes)
    first_downbeat, downbeat_share = estimate_downbeat(notes, bpm, phase)
    bar = 4*60/bpm
    first_note = min(n['start'] for n in notes)
    # Grid origin: the last downbeat at or before the first note.
    t0 = first_downbeat-math.ceil((first_downbeat-first_note)/bar)*bar if first_downbeat > first_note else \
        first_downbeat-math.floor((first_downbeat-first_note)/bar)*bar
    while t0 > first_note: t0 -= bar
    while t0+bar <= first_note: t0 += bar
    key = estimate_key(notes)
    chords, tonic_name = diatonic_chords(key)
    return {'bpm': bpm, 't0': round(t0, 4), 'step_seconds': 60/bpm/4, 'downbeat_share': round(downbeat_share, 3),
            'key': key, 'chords': {k: list(v) for k, v in chords.items()}, 'tonic_chord': tonic_name}
