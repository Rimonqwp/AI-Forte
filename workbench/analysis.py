"""Tempo, beats, downbeat and key from transcribed notes, so the arranger needs no per-song constants.

The tempo is estimated once for the whole song, then every beat is tracked on its own, so a song
that drifts or holds a pause before the last chorus still lands on its beats (one fixed grid put
220 s of 《你，好不好？》 a sixteenth off the beat). A beat that turns out to be twice the counted
one (nothing plays between its eighths) is halved. The meter is assumed to be 4/4, which suits
most pop songs; the result records the evidence so the page can show how sure it is.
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


def local_fit(times, weights, bpm, window=12.):
    """Grid fit measured in windows of a few seconds and then averaged, so each window has its own phase.

    One phase for the whole song let a held pause (which moves every later onset off the old
    grid) cancel the two halves out, and then a wrong tempo could fit better.
    """
    period = 60/bpm/4
    v = weights*np.exp(2j*np.pi*times/period)
    index = (times//window).astype(int)
    sums = np.bincount(index, v.real)+1j*np.bincount(index, v.imag)
    return float(np.abs(sums).sum()/weights.sum())


def estimate_tempo(notes):
    """Tempo from how onsets line up on a sixteenth grid, then the beat among the four sixteenths.

    Autocorrelation was fooled by syncopation: kicks every three sixteenths made 4/3 of the
    real tempo look strongest. Grid fit cannot pick such a tempo, because the real sixteenths
    do not land on its grid.
    """
    times = np.array([n['start'] for n in notes])
    weights = np.array([onset_weight(n) for n in notes])
    tempos = np.arange(50, 220.01, .05)
    fits = np.array([local_fit(times, weights, bpm) for bpm in tempos])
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
    bpm = float(fine[int(np.argmax([local_fit(times, weights, b) for b in fine]))])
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


FPS = 100  # Onset envelope frames per second; MuScriptor times are in hundredths.


def beat_weight(note):
    """Onset weight for beat tracking: like the tempo weight, plus the low notes a piano's left hand plays on the beat."""
    weight = onset_weight(note)
    if note['instrument'] not in ('drums', 'voice') and not is_bass(note['instrument']) and note['pitch'] < 55:
        weight += .6
    return weight


def track_beats(notes, bpm, tightness=100.):
    """Beat times by dynamic programming over a note-onset envelope (Ellis 2007).

    Each beat is placed where onsets are strong, at about one period after the last; a beat
    period far from the song's tempo is penalised by the squared log ratio, so the tempo may
    drift and a held pause only shifts the beats after it instead of every later note.
    """
    end = max(n['start'] for n in notes)
    envelope = np.zeros(int(end*FPS)+FPS)
    for n in notes:
        envelope[int(round(n['start']*FPS))] += beat_weight(n)
    kernel = np.exp(-.5*(np.arange(-6, 7)/2.)**2)
    envelope = np.convolve(envelope, kernel, 'same')
    envelope /= envelope.std() or 1.
    period = 60/bpm*FPS
    lags = np.arange(int(period*.75), int(period*1.6)+1)  # up to a held beat 60% long
    penalty = -tightness*np.log(lags/period)**2
    score = envelope.copy()
    back = np.full(len(envelope), -1)
    for t in range(int(lags[0]), len(envelope)):
        before = t-lags
        ok = before >= 0
        options = score[before[ok]]+penalty[ok]
        best = int(options.argmax())
        if options[best] > 0:
            score[t] += options[best]
            back[t] = before[ok][best]
    tail = int(period)
    t = len(envelope)-tail+int(np.argmax(score[-tail:]))
    beats = []
    while t >= 0:
        beats.append(t)
        t = back[t]
    return np.array(beats[::-1])/FPS


def extend_beats(beats, start, end):
    """Continue the tracked beats with the nearest period until they cover start..end; also how many were put in front."""
    beats = list(beats)
    first, last = beats[1]-beats[0], beats[-1]-beats[-2]
    front = 0
    while beats[0] > start:
        beats.insert(0, beats[0]-first)
        front += 1
    while beats[-1] < end:
        beats.append(beats[-1]+last)
    return beats, front


def strong_weight(note):
    """How much an onset marks a beat: kicks, bass notes and the low notes of a piano or guitar."""
    return (note['instrument'] == 'drums' and note['pitch'] in KICK)*1. + is_bass(note['instrument'])*.6 + \
        (note['instrument'] not in ('drums', 'voice') and not is_bass(note['instrument']) and note['pitch'] < 55)*.4


def half_time(notes, beats, floor=60., *, respect_vocals=False):
    """True when the tracked beat is twice as fast as the song is counted.

    《晴天》 tracked at 136 BPM: the guitar, bass and drums never play between its eighths and the
    snare falls on every fourth beat, so the song is really 68 BPM with sixteenths. On the finer
    grid the sung notes (which lead or lag by a few hundredths) were rounded onto sixteenths that
    nobody plays, and the tab came out syncopated and twice as long.
    """
    beats = np.asarray(beats)
    if len(beats) < 8 or 60/float(np.median(np.diff(beats)))/2 < floor:
        return False
    if respect_vocals:
        from .vocal_refined import vocal_needs_fine_grid
        if vocal_needs_fine_grid(notes, beats):
            return False
    steps = np.arange(len(beats))*4.
    played = odd = 0
    snares = [0]*4
    for n in notes:
        if n['instrument'] == 'voice' or not beats[0] <= n['start'] <= beats[-1]:
            continue
        step = round(float(np.interp(n['start'], beats, steps)))
        played += 1
        odd += step % 2
        if n['instrument'] == 'drums' and n['pitch'] in SNARE and step % 4 == 0:
            snares[step//4 % 4] += 1
    if not played or odd/played >= .05:
        return False
    # A backbeat on every other beat means the beat is already the counted one.
    return sum(snares) < 8 or max(snares) >= .75*sum(snares)


def every_other_beat(notes, beats):
    """The half of the tracked beats that kicks, snares, bass and low notes land on."""
    beats = np.asarray(beats)
    weight = [0., 0.]
    for n in notes:
        strong = strong_weight(n)+(n['instrument'] == 'drums' and n['pitch'] in SNARE)*1.
        if not strong: continue
        i = int(np.abs(beats-n['start']).argmin())
        if abs(beats[i]-n['start']) < .08:
            weight[i % 2] += strong
    return beats[int(weight[1] > weight[0])::2]


def beat_downbeat(notes, beats):
    """Index (0-3) of the first bar's downbeat among the tracked beats: where kicks, bass and low notes land most.

    A two-chord-per-bar loop puts as many kicks and roots on beat 3 as on beat 1; the beat the
    song opens on then decides, since an intro starts on a downbeat far more often than half a bar early.
    """
    weight = [0.]*4
    beats = np.asarray(beats)
    for n in notes:
        strong = strong_weight(n)
        if not strong: continue
        i = int(np.abs(beats-n['start']).argmin())
        if abs(beats[i]-n['start']) < .08:
            weight[i % 4] += strong
    downbeat = max(range(4), key=lambda i: weight[i])
    first = min(n['start'] for n in notes)
    i = int(np.abs(beats-first).argmin())
    if abs(beats[i]-first) < .08 and i % 4 == (downbeat+2) % 4 and weight[i % 4] >= .85*weight[downbeat]:
        downbeat = i % 4
    return downbeat, weight[downbeat]/(sum(weight) or 1.)


MAJOR_SCALE = (0, 2, 4, 5, 7, 9, 11)


def estimate_key(notes):
    """Which major scale holds the most sounding time, then Krumhansl-Schmuckler for major or relative minor.

    Profile correlation alone confused neighbouring keys: in 《你，好不好？》 (B-flat major, no E at
    all) a piano that dwells on F made F major win, and the chords then used C and Am instead of Cm
    and E-flat. Counting the notes outside each scale tells such neighbours apart directly.
    """
    hist = [0.]*12
    for n in notes:
        if n['instrument'] == 'drums': continue
        hist[n['pitch'] % 12] += (n['end']-n['start'])*(1.5 if is_bass(n['instrument']) else 1.)
    total = sum(hist) or 1.
    def corr(profile, tonic):
        rotated = profile[-tonic:]+profile[:-tonic] if tonic else profile
        return float(np.corrcoef(hist, rotated)[0, 1])
    def inside(root):
        return sum(hist[(root+d) % 12] for d in MAJOR_SCALE)/total
    shares = sorted(((inside(root), root) for root in range(12)), reverse=True)
    # Scales that hold nearly as much are told apart by the profile, as before.
    close = [root for share, root in shares if share >= shares[0][0]-.02]
    options = sorted([(corr(MAJOR_PROFILE, r), r, 'major') for r in close]+[(corr(MINOR_PROFILE, (r+9) % 12), (r+9) % 12, 'minor') for r in close],
                     reverse=True)
    _, tonic, mode = options[0]
    major_tonic = tonic if mode == 'major' else (tonic+3) % 12
    names = FLAT_NAMES if major_tonic in FLAT_KEYS else SHARP_NAMES
    others = [share for share, root in shares if root != major_tonic]
    return {'tonic': tonic, 'mode': mode, 'major_tonic': major_tonic, 'name': names[tonic]+('' if mode == 'major' else 'm'),
            'confidence': round(inside(major_tonic)-max(others), 3), 'spelling': 'flat' if names is FLAT_NAMES else 'sharp'}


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


def analyse(notes, *, respect_vocals=False):
    notes = [n for n in notes if n['end'] > n['start']]
    if len(notes) < 20:
        raise ValueError('识别到的音符太少，无法估计节拍。')
    bpm, phase = estimate_tempo(notes)
    first_note = min(n['start'] for n in notes)
    last_note = max(n['end'] for n in notes)
    tracked = list(track_beats(notes, bpm))
    if len(tracked) < 8:
        # Too few onsets to track: one steady grid through the tempo's own phase.
        tracked = list(np.arange(phase, max(n['start'] for n in notes)+60/bpm, 60/bpm))
    if half_time(notes, tracked, respect_vocals=respect_vocals):
        tracked = [float(t) for t in every_other_beat(notes, tracked)]
        bpm /= 2
    elif respect_vocals and bpm <= 72.5:
        from .vocal_refined import vocal_needs_fine_grid
        if vocal_needs_fine_grid(notes, tracked, after_halving=False):
            doubled = list(track_beats(notes, bpm * 2.0))
            if len(doubled) >= 8:
                tracked = doubled
                bpm *= 2.0
    downbeat, downbeat_share = beat_downbeat(notes, tracked)
    # Grid origin: the last downbeat at or before the first note. Beats added in front keep the
    # tracked bar phase, and beats run on a bar past the last note.
    beats, front = extend_beats(tracked, first_note-4*60/bpm, last_note+4*60/bpm)
    bar_phase = (downbeat+front) % 4
    first = max(i for i in range(bar_phase, len(beats), 4) if beats[i] <= first_note+1e-6)
    beats = beats[first:]
    period = float(np.median(np.diff(beats)))
    key = estimate_key(notes)
    chords, tonic_name = diatonic_chords(key)
    return {'bpm': round(60/period, 2), 't0': round(beats[0], 4), 'step_seconds': period/4, 'downbeat_share': round(downbeat_share, 3),
            'beats': [round(t, 3) for t in beats], 'key': key, 'chords': {k: list(v) for k, v in chords.items()},
            'tonic_chord': tonic_name}
