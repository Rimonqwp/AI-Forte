"""The tune as the lead singer sings it, from the separated lead voice. No model is loaded.

The cloud run returns the lead without its harmonies (piano_runner.py). Its pitch is measured directly (YIN). A note
is a syllable, not a stretch of one pitch: singers slide into a syllable from the tone below and sing several on one
pitch, so cutting where the pitch moves writes slides as notes and loses repeated ones. Cuts are chosen over a whole
phrase at once, from consonants in the recording and from the onsets MuScriptor heard; the pitch is the one a syllable
settles on. Where the separated lead holds nothing, the transcribed singing fills in. Synchronised lyrics, where the
song has them, say how many syllables a line has.
"""
import collections
import math

import numpy as np

RATE, HOP = 16000, 160     # The lead is kept at this rate; one pitch every 10 ms.
SIZE = 1024
LONGEST, SHORTEST = RATE//80, RATE//900  # Periods in samples: sung notes from about E2 to A5.
CENTRE = .032              # A frame's pitch is that of its middle.
PITCHES = np.arange(40, 88)
CLEAR, LOUD = .25, .004    # A frame this periodic and this loud is sung.
CHANGE, AT_ONSET = 8., 3.5  # What moving to another pitch costs, in semitone frames; less where an onset was heard.
OUTSIDE = .25              # Per frame, for a pitch neither in the key nor often sung: usually a slide.
OFTEN = .03                # Share of the singing that makes a pitch class part of the tune whatever the key.
BRIEF = 9                  # Frames: anything shorter is a slide into what follows.
LEAP = 8                   # Semitones from both neighbours that call a pitch's octave into question.
ENOUGH = .3                # Less of the transcribed singing than this, and the separation missed the singer.

# Cutting a phrase into syllables. Costs are in semitone frames, like the pitch track's.
CUT = 18.                  # What another syllable costs...
ONSET, CONSONANT = 12., 9.  # ...less where the transcription has an onset, and where a consonant is heard.
REACH = 6                  # Frames between a heard onset and the cut it supports.
PAUSE = 25                 # Frames of silence between two phrases.
SHORT = 11                 # Frames: the shortest syllable.
LONG = 400                 # Frames: the longest syllable considered where there is another way.
SLIDE, SLIDE_SHARE = 20, .6  # A syllable may slide into its pitch for this many frames, and this much of itself...
FROM_BELOW, FROM_ABOVE = .25, .4  # ...at this much of the cost, ...
RELEASE, LET_GO = 12, .4   # ...and fall away at its end.
OFF = 1.5                  # A frame can be this far off its syllable's pitch at most.
STRANGE = .15              # Per frame, for a syllable outside the scale.
VOTE = 4.                  # For the pitch the transcription heard throughout the syllable.
CROWD = 3                  # More transcribed voices than this at one instant is the model losing its way.
REST = 150                 # Frames without a lead that the transcribed singing may fill freely.

# Synchronised lyrics.
SHIFTS = np.arange(-12, 12.01, .05)  # How far a lyric sheet's clock may be off, in seconds.
CERTAIN = 1.3              # How much better the best shift must be than any other.
AGREE = .4                 # Share of the syllables by which the notes may miss the lyrics' count.
LOOSEST, TIGHTEST = 8., 26.  # Range of CUT when a line's number of syllables is known.
EXTRA = 1.12               # Notes per syllable that still count as agreeing: some syllables have two.


def pitch_track(wave):
    """(pitch in semitones, how far from periodic, loudness) per frame of a mono wave at RATE."""
    count = max(0, (len(wave)-SIZE-LONGEST)//HOP)
    pitch, doubt, level = (np.zeros(count) for _ in range(3))
    lags = np.arange(LONGEST+1)
    for first in range(0, count, 512):
        starts = np.arange(first, min(count, first+512))*HOP
        frames = wave[starts[:, None]+np.arange(SIZE+LONGEST)].astype('float64')
        spectrum = np.fft.rfft(frames, 4096)
        same = np.fft.irfft(spectrum*np.conj(np.fft.rfft(frames[:, :SIZE], 4096)), 4096)[:, :LONGEST+1]
        power = np.concatenate([np.zeros((len(starts), 1)), np.cumsum(frames**2, axis=1)], axis=1)
        energy = power[:, SIZE+lags]-power[:, lags]
        difference = np.maximum(0, energy[:, :1]+energy-2*same)
        difference[:, 0] = 0
        normal = difference*lags/np.maximum(1e-9, np.cumsum(difference, axis=1))
        for row, d in enumerate(normal):
            window = d[SHORTEST:LONGEST]
            below = np.flatnonzero(window < .15)
            if len(below):
                i = below[0]
                while i+1 < len(window) and window[i+1] < window[i]:
                    i += 1
            else:
                i = int(window.argmin())
            lag = i+SHORTEST
            a, b, c = d[lag-1:lag+2]
            bend = a+c-2*b
            at = lag+np.clip((a-c)/(2*bend), -.5, .5) if bend > 0 else lag
            pitch[first+row], doubt[first+row] = 69+12*np.log2(RATE/at/440), b
        level[starts//HOP] = np.sqrt(energy[:, 0]/SIZE)
    return pitch, doubt, level


def states(track, onsets, scale):
    """The sung pitch (or 0) of every frame: the steadiest line through what was measured."""
    pitch, doubt, level = track
    count, silent = len(pitch), len(PITCHES)
    sung = (doubt < CLEAR) & (level > LOUD)
    cost = np.zeros((count, silent+1))
    cost[:, :-1] = np.where(sung[:, None], np.minimum(np.abs(pitch[:, None]-PITCHES), 2.5), .4)
    cost[:, :-1] += OUTSIDE*np.array([p % 12 not in scale for p in PITCHES])*sung[:, None]
    cost[:, -1] = np.where(sung, 1.2, np.where(level > LOUD, .2, 0.))
    change = np.full(count, CHANGE)
    for time in onsets:
        i = frame(time)
        change[max(0, i-5):max(0, i+6)] = AT_ONSET
    total, back = cost[0].copy(), np.zeros((count, silent+1), dtype=np.int16)
    own = np.arange(silent+1)
    for t in range(1, count):
        best = int(total.argmin())
        moved = total[best]+change[t]
        back[t] = np.where(total <= moved, own, best)
        total = np.minimum(total, moved)+cost[t]
    path, state = np.zeros(count, dtype=int), int(total.argmin())
    for t in range(count-1, -1, -1):
        path[t] = 0 if state == silent else PITCHES[state]
        state = back[t][state]
    return path


def frame(time):
    return int(round((time-CENTRE)*RATE/HOP))


def moment(frame_index):
    return round(frame_index*HOP/RATE+CENTRE, 3)


def consonants(wave, track):
    """Per frame, how much it looks like the start of a syllable (0 to 1): the voice gives way, loses its pitch or changes its vowel."""
    _, doubt, level = track
    count, size = len(level), 512
    edges, freqs = np.geomspace(100, 7500, 25), np.fft.rfftfreq(size, 1/RATE)
    bands = np.maximum(0, 1-np.abs(np.log(np.maximum(freqs, 1)/edges[:, None]))/np.log(edges[1]/edges[0])).T
    colour, window = np.zeros((count, len(edges))), np.hanning(size)
    starts = np.arange(count)*HOP+(SIZE-size)//2
    for first in range(0, count, 2048):
        frames = wave[starts[first:first+2048, None]+np.arange(size)]*window
        colour[first:first+2048] = np.log(1e-4+np.abs(np.fft.rfft(frames)) @ bands)
    loudness = 20*np.log10(np.maximum(level, 1e-4))
    out = np.zeros(count)
    for t in range(8, count-8):
        if level[t:t+8].max() < 2*LOUD:
            continue
        dip = min(loudness[max(0, t-18):t-2].max(), loudness[t:t+12].max())-loudness[t-6:t+2].min()
        noise = doubt[t-6:t+2].max()-max(np.median(doubt[max(0, t-18):t-4]), np.median(doubt[t+2:t+14]))
        before, after = colour[t-7:t-2].mean(axis=0), colour[t+1:t+6].mean(axis=0)
        turn = np.abs((after-after.mean())-(before-before.mean())).mean()
        out[t] = .45*np.clip((dip-1)/8, 0, 1)+.35*np.clip(noise, 0, .4)/.4+.35*np.clip((turn-.35)/.7, 0, 1)
    return np.minimum(out, 1)


def peaks(values, least, apart=5):
    """Frames of the strongest values, at least so strong and so far apart."""
    out = []
    for t in np.argsort(-values, kind='stable'):
        if values[t] < least:
            break
        if all(abs(t-other) > apart for other in out):
            out.append(int(t))
    return sorted(out)


def believable(voice):
    """The transcribed singing without the chords the model writes when it loses its way."""
    at = collections.Counter(round(n['start'], 2) for n in voice)
    return [n for n in voice if at[round(n['start'], 2)] <= CROWD]


def phrases(wave, track, voice, scale):
    """Every sung phrase as (frames it may be cut at, {(i, j): (cost, pitch)} of a syllable between two, support of each cut)."""
    pitch, _, level = track
    count, sung = len(pitch), (track[1] < CLEAR) & (level > LOUD)
    path = states(track, sorted({n['start'] for n in voice}), scale)
    heard, onset = consonants(wave, track), np.zeros(count)
    votes = np.zeros((count+1, 128))
    starts = set()
    for n in voice:
        a, b = max(0, frame(n['start'])), min(count, max(0, frame(n['end'])))
        here = pitch[a:b][sung[a:b]]
        votes[a+1:b+1, n['pitch']] = 1
        if not len(here) or (np.abs(here-n['pitch']) < 1.5).mean() <= .25:
            continue  # A harmony's onset says nothing about the lead.
        starts.add(a)
        for t in range(max(0, a-REACH), min(count, a+REACH+1)):
            onset[t] = max(onset[t], min(1., 1.5*(1-abs(t-a)/(REACH+1))))
    votes = np.cumsum(votes, axis=0)
    cuts = set(peaks(heard, .18)) | {int(t) for t in np.flatnonzero(np.diff(path))+1}
    cuts |= {t for t in starts if not any(t+d in cuts for d in range(-REACH, REACH+1))}
    outside = np.array([p % 12 not in scale for p in range(128)])
    at = np.flatnonzero(sung & (path > 0))
    if not len(at):
        return [], path
    breaks = np.flatnonzero(np.diff(at) > PAUSE)
    out = []
    for first, end in zip([at[0], *at[breaks+1]], [*(at[breaks]+1), at[-1]+1]):
        first, end = int(first), int(end)
        if end-first < BRIEF:
            continue
        points = [first, *(t for t in sorted(cuts) if first+SHORT <= t <= end-SHORT), end]
        costs = {}
        for j in range(1, len(points)):
            reached = False
            for i in range(j-1, -1, -1):
                a, b = points[i], points[j]
                if b-a < SHORT and i:
                    continue
                if b-a > LONG and reached:
                    break
                reached = True
                costs[i, j] = syllable(pitch[a:b], sung[a:b], votes[b]-votes[a], outside)
        def near(values, t):
            return values[max(0, t-2):t+3].max()
        out.append((points, costs, [ONSET*near(onset, t)+CONSONANT*near(heard, t) if t < count else 0. for t in points]))
    return out, path


def syllable(pitch, sung, votes, outside):
    """(cost, pitch) of singing these frames as one note; no pitch where there is too little of one."""
    length, at = len(pitch), np.flatnonzero(sung)
    options = np.arange(0)
    if len(at) >= 3:
        low, high = np.percentile(pitch[at], (5, 95))
        options = np.arange(max(PITCHES[0], int(np.floor(low))), min(PITCHES[-1], int(np.ceil(high)))+1)
    if not len(options):
        return len(at)+1., None
    off = pitch[at]-options[:, None]
    weight, slide = np.ones_like(off), min(SLIDE, SLIDE_SHARE*length)
    weight[(at < slide) & (off < 0)] = FROM_BELOW
    weight[(at < .6*slide) & (off > 0)] = FROM_ABOVE
    weight[:, at >= length-min(RELEASE, .3*length)] = LET_GO
    cost = (np.minimum(np.abs(off), OFF)*weight).sum(axis=1)+STRANGE*len(at)*outside[options]-VOTE*votes[options]/length
    best = int(cost.argmin())
    return float(cost[best]), int(options[best])


def cut(found, track, prices):
    """The cheapest way to sing every phrase, given what a cut costs at each frame."""
    sung, out = (track[1] < CLEAR) & (track[2] > LOUD), []
    for points, costs, support in found:
        best, back = [0.]+[math.inf]*(len(points)-1), [None]*len(points)
        for (i, j), (cost, pitch) in costs.items():  # In order of j.
            total = best[i]+cost+(max(1., prices[points[i]]-support[i]) if i else 0.)
            if total < best[j]:
                best[j], back[j] = total, (i, pitch)
        j, notes = len(points)-1, []
        while j:
            i, pitch = back[j]
            last = np.flatnonzero(sung[points[i]:points[j]])
            if pitch is not None and points[j]-points[i] >= 7:
                notes.append({'start': moment(points[i]), 'end': moment(min(points[j], points[i]+int(last[-1])+2)),
                              'pitch': pitch, 'instrument': 'voice'})
            j = i
        out += reversed(notes)
    return out


def fill(notes, voice, track):
    """Transcribed singing, one note at a time, where the separated lead holds nothing."""
    level, covered = track[2], np.zeros(len(track[0]), dtype=bool)
    for n in notes:
        covered[max(0, frame(n['start'])):max(0, frame(n['end']))] = True
    at, out = np.flatnonzero(covered), []
    # The strongest of the voices first; what overlaps it is its harmony.
    for n in sorted(voice, key=lambda n: (-(n.get('strength') or 0), n['start'], -n['pitch'])):
        a, b = max(0, frame(n['start'])), min(len(covered), frame(n['end']))
        if b-a < 8 or covered[a:b].mean() > .3:
            continue
        i = np.searchsorted(at, (a+b)//2)
        gap = (at[i] if i < len(at) else math.inf)-(at[i-1] if i else -math.inf)
        if gap < REST and (level[a:b] > 2*LOUD).mean() <= .3:
            continue
        if any(min(n['end'], m['end'])-max(n['start'], m['start']) > .3*min(n['end']-n['start'], m['end']-m['start']) for m in out):
            continue
        out.append(dict(n))
    # A filled note belongs in the octave the lead sings in around it.
    for n in out:
        near = [m['pitch'] for m in notes if m['start'] < n['end']+2 and m['end'] > n['start']-2]
        if near:
            middle = float(np.median(near))
            n['pitch'] += 12*round((middle-n['pitch'])/12) if abs(n['pitch']-middle) >= LEAP else 0
    return sorted(out, key=lambda n: n['start'])


def count_in(notes, spans):
    starts = np.array(sorted(frame(n['start']) for n in notes))
    return np.array([np.searchsorted(starts, b)-np.searchsorted(starts, a) for a, b, _ in spans])


def place_lines(lines, notes, path):
    """Synchronised lyrics [(seconds, syllables)] as [(first frame, end frame, syllables)] of this recording, or [] when
    it cannot be told where they belong. The lines of a sheet begin where phrases do; its clock may be shifted."""
    starts = np.array([t for t, syllables in lines if syllables])
    at = np.flatnonzero(path > 0)
    if len(starts) < 8 or len(at) < 2:
        return []
    gaps = [(int(at[0]), 60), *((int(b), min(60, int(b-a))) for a, b in zip(at, at[1:]) if b-a > 6)]
    begin = np.array([moment(t) for t, length in gaps if length > 20])
    score = np.array([np.exp(-((np.abs(begin[:, None]-starts-shift).min(axis=0)/.2)**2)).mean() for shift in SHIFTS])
    best = int(score.argmax())
    if score[best] < CERTAIN*score[np.abs(SHIFTS-SHIFTS[best]) > .6].max():
        return []
    places, lengths = np.array([t for t, _ in gaps]), np.array([length for _, length in gaps])
    edges = []
    for t, _ in lines:
        # A line begins where the voice comes back after the longest rest nearby.
        t = frame(t+SHIFTS[best])
        near = np.abs(places-t) <= 60
        edges.append(int(places[np.where(near, lengths-.5*np.abs(places-t), -math.inf).argmax()]) if near.any() else t)
    spans = []
    for (_, syllables), first, after in zip(lines, edges, [*edges[1:], len(path)]):
        end = min(after-4, len(path), first+max(400, 60*syllables))
        if syllables and end > first:
            spans.append((max(0, first-4), end, syllables))
    wanted = np.array([s for *_, s in spans])
    if not len(wanted) or np.abs(count_in(notes, spans)-wanted).sum() > AGREE*wanted.sum():
        return []
    return spans


def recut(found, track, voice, spans):
    """Cut again so that every line has about as many notes as syllables."""
    prices = np.full(len(track[0])+1, CUT)
    filled = count_in(fill(cut(found, track, prices), voice, track), spans)
    low, high, price = [LOOSEST]*len(spans), [TIGHTEST]*len(spans), [CUT]*len(spans)
    for _ in range(7):
        counts = count_in(cut(found, track, prices), spans)
        for i, (a, b, syllables) in enumerate(spans):
            wanted = syllables-filled[i]
            if wanted <= 0 or wanted <= counts[i] <= wanted*EXTRA+.5:
                continue
            if counts[i] < wanted:
                high[i] = price[i]
            else:
                low[i] = price[i]
            price[i] = (low[i]+high[i])/2
            prices[a:b] = price[i]
    return cut(found, track, prices)


def settle_octaves(notes, voice):
    """A note an octave off the line, which the transcription did not hear there either, was measured an octave off."""
    for i, n in enumerate(notes):
        near = [m['pitch'] for m in notes[max(0, i-1):i+2] if m is not n and m['start'] < n['end']+1 and m['end'] > n['start']-1]
        if not near or min(abs(p-n['pitch']) for p in near) < LEAP:
            continue
        if any(v['pitch'] == n['pitch'] and v['start'] < n['end'] and v['end'] > n['start'] for v in voice):
            continue
        n['pitch'] = min((n['pitch'], n['pitch']-12, n['pitch']+12), key=lambda p: sum(abs(p-q) for q in near))
    return notes


def lead_notes(wave, voice, scale=frozenset(range(12)), lines=()):
    """The sung tune as voice notes, one at a time; [] where the separated lead does not hold the singing.

    lines: [(seconds, syllables)] of synchronised lyrics; a line of no syllables only ends the one before."""
    track = pitch_track(wave)
    voice = believable(voice)
    if not voice or not len(track[0]):
        return []
    shares = np.zeros(12)
    for n in voice:
        shares[n['pitch'] % 12] += n['end']-n['start']
    scale = set(scale) | {pc for pc in range(12) if shares[pc] >= OFTEN*shares.sum()}
    found, path = phrases(wave, track, voice, scale)
    out = cut(found, track, np.full(len(track[0])+1, CUT))
    heard, held = np.zeros(len(track[0]), dtype=bool), np.zeros(len(track[0]), dtype=bool)
    for notes, mark in ((voice, heard), (out, held)):
        for n in notes:
            mark[max(0, frame(n['start'])):max(0, frame(n['end']))] = True
    if (heard & held).sum() < ENOUGH*heard.sum():
        return []
    spans = place_lines(lines, out+fill(out, voice, track), path) if lines else []
    if spans:
        out = recut(found, track, voice, spans)
    settle_octaves(out, voice)
    return sorted(out+fill(out, voice, track), key=lambda n: n['start'])


def read(path):
    """A mono wave at RATE, or ValueError."""
    import soundfile as sf
    wave, rate = sf.read(path, dtype='float32', always_2d=True)
    if rate != RATE:
        raise ValueError(f'lead voice at {rate} Hz')
    return wave.mean(axis=1)
