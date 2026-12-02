"""The tune chosen from what SheetSage2-Refined heard (piano_sheetsage.py). No model is loaded here.

The model listens to the whole song and says, for every 40 ms, which note of the tune is likely, whether one starts
and whether it is sung. The likeliest line through that is the tune: unlike a line measured from a separated voice it
follows the written note, not the slides around it, and says the same when a verse comes back. Three things are
checked against what else is known: the octave against the measured voice and the transcription, missed syllables
against synchronised lyrics, and whether it found the singing at all.
"""
import bisect
import math

import numpy as np

from . import piano_lead

RATE = 25                # Frames a second.
LOWEST, KEYS = 21, 88
ONSET = 2.               # Weight of "a note starts here" against "this note sounds", as the model's authors decode it...
START = .5               # ...and what a note costs.
CHEAPEST = -8.           # What a note may cost, at least, in a line that has too few for its lyrics.
ROUNDS = 6
BRIEF = .04              # Seconds: anything shorter is no note.
OCTAVES = np.array((-24, -12, 0, 12, 24))
MEASURED, TRANSCRIBED, GIVEN = 1.2, .6, .4  # What an octave costs that the voice, the transcription or the model is not in.
LEAP, FREE = .12, 7      # Per semitone of a leap beyond a fifth, less after a rest.
NEAR = 1.6               # Semitones the voice may be from a note in its octave.
COVERED = .5             # Less of the transcribed singing than this, and the model missed the singer.


def read(path):
    """What the model heard, or ValueError."""
    with np.load(path, allow_pickle=False) as stored:
        heard = {name: stored[name].astype('float64') for name in ('pitch', 'on', 'vocal', 'offset')}
    count = len(heard['on'])
    if heard['pitch'].shape != (count, KEYS+1) or any(heard[n].shape != (count,) for n in ('vocal', 'offset')):
        raise ValueError('tune.npz does not hold a tune')
    return heard


def only(heard, share):
    """(note, start) probabilities of one kind of tune (share: how much of each frame's is of it); what is not is a rest."""
    notes = heard['pitch'][:, 1:]
    mine = notes*share[:, None]
    return np.concatenate([heard['pitch'][:, :1]+(notes-mine).sum(axis=1, keepdims=True), mine], axis=1), heard['on']*np.minimum(1, 2*share)


def line(pitch, on, price):
    """(state, whether a note starts) per frame: the likeliest line. State 0 is a rest, k the k-th key."""
    count = len(on)
    logs = np.log(np.clip(pitch, 1e-9, 1))
    on = np.clip(on, 1e-6, 1-1e-6)
    begin, keep = ONSET*np.log(on)-price, ONSET*np.log1p(-on)
    keys = np.arange(KEYS)
    # States: 0 a rest, 1.. a note's first frame, 1+KEYS.. the note held.
    back = np.zeros((count, 1+2*KEYS), dtype=np.int16)
    rest, first, held = logs[0, 0]+keep[0], logs[0, 1:]+begin[0], np.full(KEYS, -np.inf)
    for t in range(1, count):
        f, h = int(first.argmax()), int(held.argmax())
        ends = (rest, first[f], held[h])
        best = int(np.argmax(ends))
        back[t, 0] = (0, 1+f, 1+KEYS+h)[best]
        # A note lasts two frames at least: the next does not start from another's first.
        back[t, 1:1+KEYS] = 0 if rest > held[h] else 1+KEYS+h
        back[t, 1+KEYS:] = np.where(first >= held, 1+keys, 1+KEYS+keys)
        came = max(rest, held[h])
        held = np.maximum(first, held)+keep[t]+logs[t, 1:]
        rest, first = ends[best]+keep[t]+logs[t, 0], came+begin[t]+logs[t, 1:]
    f, h = int(first.argmax()), int(held.argmax())
    state = (0, 1+f, 1+KEYS+h)[int(np.argmax((rest, first[f], held[h])))]
    path, starts = np.zeros(count, dtype=int), np.zeros(count, dtype=bool)
    for t in range(count-1, -1, -1):
        path[t] = 0 if state == 0 else 1+(state-1) % KEYS
        starts[t] = 1 <= state <= KEYS
        state = int(back[t, state])
    return path, starts


def notes_of(path, starts, offset, instrument):
    count = len(path)
    onsets = [t for t in range(count) if path[t] and (starts[t] or not t or path[t] != path[t-1])]
    times = [max(0., (t+.5+float(offset[t]))/RATE) for t in onsets]
    out = []
    for i, t in enumerate(onsets):
        end = t+1
        while end < count and path[end] == path[t] and not starts[end]:
            end += 1
        stop = times[i+1] if i+1 < len(onsets) and onsets[i+1] == end else end/RATE
        if stop-times[i] >= BRIEF:
            out.append({'start': round(times[i], 3), 'end': round(stop, 3), 'pitch': LOWEST-1+int(path[t]), 'instrument': instrument})
    return out


def chosen(heard, share, instrument, spans=()):
    """The line as notes. spans: [(first frame, end frame, syllables)] in piano_lead's frames: a line of lyrics that
    has fewer notes than syllables may have cheaper ones."""
    pitch, on = only(heard, share)
    price = np.full(len(heard['on']), START)
    found = notes_of(*line(pitch, on, price), heard['offset'], instrument)
    low, high, cost = [CHEAPEST]*len(spans), [START]*len(spans), [START]*len(spans)
    def at(frame):
        return max(0, int(round(piano_lead.moment(frame)*RATE-.5)))
    for _ in range(ROUNDS if len(spans) else 0):
        counts = piano_lead.count_in(found, spans)
        for i, (a, b, syllables) in enumerate(spans):
            if syllables <= counts[i] and (cost[i] == START or counts[i] <= syllables*piano_lead.EXTRA+.5):
                continue
            if counts[i] < syllables:
                high[i] = cost[i]
            else:
                low[i] = cost[i]
            cost[i] = (low[i]+high[i])/2
            price[at(a):at(b)] = cost[i]
        found = notes_of(*line(pitch, on, price), heard['offset'], instrument)
    return found


def settle_octaves(notes, voice, track=None):
    """Every note in the octave it is sung in, chosen over the whole line at once.

    The model is sure of a note's name but at times an octave off for a whole verse of a low voice."""
    if not notes:
        return notes
    voice = sorted(voice, key=lambda n: n['start'])
    starts = [n['start'] for n in voice]
    longest = max((n['end']-n['start'] for n in voice), default=0.)
    if track is not None:
        sung = (track[1] < .2) & (track[2] > 1.5*piano_lead.LOUD)
    best, back, before = None, [], None
    for n in notes:
        length = n['end']-n['start']
        own = GIVEN*(OCTAVES != 0)*(1+.5*(np.abs(OCTAVES) > 12))
        if track is not None:
            a, b = (max(0, piano_lead.frame(n[end])) for end in ('start', 'end'))
            here = track[0][a:b][sung[a:b]]
            if len(here) >= 5:
                off = np.abs(here-n['pitch']-OCTAVES[:, None]) < NEAR
                own = own+MEASURED*min(1., length/.2)*(1-off.mean(axis=1))
        same = np.zeros(len(OCTAVES))
        for v in voice[bisect.bisect_left(starts, n['start']-longest):bisect.bisect_left(starts, n['end'])]:
            overlap = min(v['end'], n['end'])-max(v['start'], n['start'])
            if overlap > 0:
                same += overlap*(OCTAVES == v['pitch']-n['pitch'])
        if same.any():
            own = own+TRANSCRIBED*(1-np.minimum(1, same/length))
        if best is None:
            best = own
        else:
            leaps = np.abs((n['pitch']+OCTAVES)[None]-(before['pitch']+OCTAVES)[:, None])
            total = best[:, None]+LEAP*np.maximum(0, leaps-FREE)*math.exp(-max(0., n['start']-before['end'])/3)
            back.append(total.argmin(axis=0))
            best = total.min(axis=0)+own
        before = n
    state = int(best.argmin())
    moved = [state]
    for came in reversed(back):
        state = int(came[state])
        moved.append(state)
    return [dict(n, pitch=n['pitch']+int(OCTAVES[k])) for n, k in zip(notes, reversed(moved))]


def sung(heard, voice, wave=None, scale=frozenset(range(12)), lines=()):
    """The sung tune as voice notes, one at a time; [] where nobody sings or the model did not hear the singer.

    voice: the transcribed singing. wave: the separated lead (piano_lead.read), for the octave and to place lyrics."""
    voice = piano_lead.believable(voice)
    if not voice:
        return []
    track, spans = None, ()
    found = chosen(heard, heard['vocal'], 'voice')
    if wave is not None:
        track = piano_lead.pitch_track(wave)
        if not len(track[0]):
            track = None
    if track is not None and lines:
        path = piano_lead.states(track, sorted({n['start'] for n in voice}), set(scale))
        spans = piano_lead.place_lines(lines, found, path)
    held = np.zeros(len(heard['on'])+1, dtype=bool)
    for n in found:
        held[int(n['start']*RATE):int(n['end']*RATE)+1] = True
    there = np.zeros_like(held)
    for n in voice:
        there[int(n['start']*RATE):int(n['end']*RATE)+1] = True
    if (there & held).sum() < COVERED*there.sum():
        return []
    if spans:
        found = chosen(heard, heard['vocal'], 'voice', spans)
    return [dict(n, pitch_confirmed=True) for n in settle_octaves(found, voice, track)]


def played(heard, voice):
    """The tune of the passages in which instruments have it; all of it where nobody sings."""
    return chosen(heard, 1-heard['vocal'] if voice else np.ones(len(heard['on'])), 'melody')
