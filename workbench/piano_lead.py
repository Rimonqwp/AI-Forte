"""The tune as the lead singer sings it, from the separated lead voice. No model is loaded.

The cloud run returns the lead without its harmonies (piano_runner.py). Its pitch is measured directly (YIN), and
notes are cut where that pitch moves; the transcription's onsets only tell apart syllables on one pitch.
MuScriptor alone hears the right voice but often cuts a note late or a semitone beside.
"""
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
APART = 10                 # Frames between two syllables on one pitch.
LEAP = 8                   # Semitones from both neighbours that call a pitch's octave into question.
DIP = .8                   # The voice gives way before a new syllable: below this much of what surrounds it.
ENOUGH = .5                # Less of the transcribed singing than this, and the separation missed the singer.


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


def runs(path):
    """[first frame, end frame, pitch], slides given to the note they lead to."""
    edges = [0, *(np.flatnonzero(np.diff(path))+1).tolist(), len(path)]
    out = [[a, b, int(path[a])] for a, b in zip(edges, edges[1:]) if b > a and path[a]]
    i = 0
    while i < len(out):
        first, end, pitch = out[i]
        if end-first < BRIEF:
            after = out[i+1] if i+1 < len(out) and out[i+1][0]-end <= 3 else None
            before = out[i-1] if i and first-out[i-1][1] <= 3 else None
            if after and abs(after[2]-pitch) <= 2:
                after[0] = first
            elif before and abs(before[2]-pitch) <= 2:
                before[1] = end
            elif end-first >= 7:
                i += 1
                continue
            out.pop(i)
            continue
        i += 1
    return out


def syllables(first, end, level, onsets):
    """Where a run on one pitch is sung again: the transcription heard an onset and the voice gave way."""
    edges = [first]
    for at in onsets:
        if not first < at < end or at-edges[-1] < APART or end-at < APART:
            continue
        around = min(level[max(0, at-15):at-3].max(), level[at+2:at+15].max())
        if level[at-6:at+4].min() < DIP*around:
            edges.append(at)
    return [*edges, end]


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


def lead_notes(wave, voice, scale=frozenset(range(12))):
    """The sung tune as voice notes, one at a time; [] where the separated lead does not hold the singing."""
    track = pitch_track(wave)
    shares = np.zeros(12)
    for n in voice:
        shares[n['pitch'] % 12] += n['end']-n['start']
    scale = set(scale) | {pc for pc in range(12) if shares[pc] >= OFTEN*shares.sum()}
    onsets = sorted({n['start'] for n in voice})
    if not onsets or not len(track[0]):
        return []
    at = sorted({frame(t) for t in onsets})
    out = []
    for first, end, pitch in runs(states(track, onsets, scale)):
        edges = syllables(first, end, track[2], at)
        out += [{'start': moment(a), 'end': moment(b), 'pitch': pitch, 'instrument': 'voice'} for a, b in zip(edges, edges[1:])]
    settle_octaves(out, voice)
    heard = np.zeros(len(track[0]), dtype=bool)
    for n in voice:
        heard[max(0, frame(n['start'])):max(0, frame(n['end']))] = True
    found = np.zeros(len(heard), dtype=bool)
    for n in out:
        found[max(0, frame(n['start'])):max(0, frame(n['end']))] = True
    return out if (heard & found).sum() >= ENOUGH*heard.sum() else []


def read(path):
    """A mono wave at RATE, or ValueError."""
    import soundfile as sf
    wave, rate = sf.read(path, dtype='float32', always_2d=True)
    if rate != RATE:
        raise ValueError(f'lead voice at {rate} Hz')
    return wave.mean(axis=1)
