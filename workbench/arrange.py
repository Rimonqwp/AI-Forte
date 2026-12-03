"""Fingerstyle guitar arrangement from a MuScriptor transcription.

The melody keeps its register and phrasing where the guitar can hold them. Bass and inner voices
come from the transcription first; estimated chords only fill gaps without accompaniment evidence.
Instrumental passages retain their rhythm and melodic intervals, including piano octave leaps.
Techniques (harmonics, legato, vibrato, between-phrase ornaments) are added by rules and then each
is a candidate that the arranging model may keep or drop. Every version is re-checked by the
independent playability check.
"""
import collections
import copy
import itertools
from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache

import guitarpro as gp
import mido
import numpy as np

from .playability import HARMONIC_INTERVAL, LEGATO, check, hand_shapes, position as hand_position, right_hand_options, shift_needs, summary

OPEN = {1: 64, 2: 59, 3: 55, 4: 50, 5: 45, 6: 40}
VELOCITY = {'melody': 95, 'bass': 63, 'fill': 63, 'ornament': 63}  # Per voice, so MIDI and GP5 agree.
EVENT_FIELDS = ('step', 'string', 'fret', 'pitch', 'role', 'steps', 'source', 'tech', 'vibrato')


class ArrangeError(Exception):
    pass


@dataclass
class Grid:
    """Sixteenth steps from the first downbeat. With tracked beats each beat is split into four
    equal steps, so the grid follows the song's own timing; without them one steady tempo is used."""
    bpm: float
    t0: float
    chords: dict  # name -> (root, third, fifth) pitch classes
    tonic: str
    beats: tuple = ()  # beat times in seconds; beats[0] == t0 is a downbeat

    @property
    def step(self):
        return 60/self.bpm/4

    def position(self, t):
        """Fractional step of a time; beyond the tracked beats the nearest beat period continues."""
        b = self.beats
        if len(b) < 2:
            return (t-self.t0)/self.step
        if t < b[0]:
            return (t-b[0])/(b[1]-b[0])*4
        if t > b[-1]:
            return (len(b)-1)*4+(t-b[-1])/(b[-1]-b[-2])*4
        return float(np.interp(t, b, np.arange(len(b))*4.))

    def to_step(self, t):
        return round(self.position(t))

    def time_of(self, step):
        b = self.beats
        if len(b) < 2:
            return self.t0+step*self.step
        if step < 0:
            return b[0]+step/4*(b[1]-b[0])
        last = (len(b)-1)*4
        if step > last:
            return b[-1]+(step-last)/4*(b[-1]-b[-2])
        return float(np.interp(step, np.arange(len(b))*4., b))


def is_bass(instrument):
    return 'bass' in instrument


SHIFTS = np.arange(-14, 15)*.05  # Candidate offsets of the singing from the grid, in sixteenth steps.


def sung_positions(voice, g, offbeat=.1, prior=.3, hold=3.):
    """Fractional steps of the sung onsets with each phrase's offset from the grid taken out.

    Sung onsets are not on the transcriber's grid the way played notes are: a phrase sits a steady
    fraction of a sixteenth behind or ahead of the band (about 0.56 of a step late in the first verse
    of 《你，好不好？》, half a step off in the verses of 《晴天》). Rounding each note on its own
    then squeezed two sixteenths into one step and stretched others. One offset per note is chosen
    by dynamic programming: it should put the note on a step, change little between neighbouring
    notes (freely across a rest), and be small. Where half a step either way fits equally well the
    one that puts more notes on the eighths wins; a syncopated phrase is otherwise left syncopated.
    """
    times = np.array([n['start'] for n in voice])
    raw = np.array([g.position(t) for t in times])
    moved = raw[:, None]-SHIFTS[None, :]
    nearest = np.round(moved)
    own = np.abs(moved-nearest)+offbeat*(nearest % 2)+prior*np.abs(SHIFTS)[None, :]
    change = np.abs(SHIFTS[:, None]-SHIFTS[None, :])
    cost = own[0].copy()
    back = np.zeros(own.shape, dtype=int)
    for i in range(1, len(voice)):
        through = cost[:, None]+hold*np.exp(-(times[i]-times[i-1]))*change
        back[i] = through.argmin(axis=0)
        cost = through.min(axis=0)+own[i]
    k = int(cost.argmin())
    shifts = np.zeros(len(voice))
    for i in range(len(voice)-1, -1, -1):
        shifts[i] = SHIFTS[k]
        k = back[i][k]
    return raw-shifts, shifts


def sung_steps(voice, positions, g):
    """A step per sung note: notes sung one after another never share a step, notes sung together do."""
    steps = []
    for i, (n, position) in enumerate(zip(voice, positions)):
        step = round(position)
        if i and step <= steps[-1] and n['start']-voice[i-1]['start'] >= .5*g.step:
            step = steps[-1]+1
        steps.append(step)
    return steps


def lead_line(groups, window=4.):
    """One sung pitch per step: the line that continues from the last pick and stays near the solo singing.

    Separated vocals still carry backing harmonies and octave doubles; the lead is sometimes the
    upper and sometimes the lower of the two, so the highest note is not a safe choice.
    """
    solo = [(n['start'], n['pitch']) for options in groups.values() if len({o['pitch'] for o in options}) == 1 for n in options[:1]]
    picked = {}
    previous = None
    for step in sorted(groups):
        options = groups[step]
        start = min(n['start'] for n in options)
        if len({n['pitch'] for n in options}) == 1:
            choice = options[0]
        else:
            near = sorted(p for t, p in solo if abs(t-start) <= window)
            centre = near[len(near)//2] if near else None
            def cost(n):
                total = 0.
                if previous is not None and start-previous[0] <= window: total += abs(n['pitch']-previous[1])
                if centre is not None: total += .5*abs(n['pitch']-centre)
                return total, -n['pitch']
            choice = min(options, key=cost)
        picked[step] = choice
        previous = (choice['start'], choice['pitch'])
    return picked


MELODY_RANGE = (50, 76)  # Open fourth string to the twelfth fret of the first: where a tune sits well.
MELODY_FLOOR = 55        # In a picked passage a lone note below the open third string is the thumb's.
PICKED = 2.              # Mean notes per attack up to which a bar is fingerpicked rather than strummed.
MIN_GAP = .19            # Minimum spacing when reducing strummed accompaniment only.


def voice_octave(voice):
    """Octave shift that leaves the fewest sung notes outside the guitar's melody range; none when equal.

    Moving every low voice up an octave put the chorus of 《晴天》 (sung D3-D5) at the fifteenth
    fret and forced a capo at the fifth; sung where Jay Chou sings it, it lies on the open strings.
    """
    low, high = MELODY_RANGE
    def outside(shift):
        return sum(not low <= n['pitch']+shift <= high for n in voice)
    return min((0, 12, -12), key=lambda shift: (outside(shift), abs(shift)))


def fold(pitch):
    """A pitch moved by octaves into the upper strings' range (G3-E5)."""
    while pitch > 76: pitch -= 12
    while pitch < 55: pitch += 12
    return pitch


def picked_bars(passage):
    """Sparse guitar attacks and keyboard parts; piano chords are not evidence of guitar strumming."""
    counts = collections.defaultdict(list)
    guitars = collections.defaultdict(bool)
    for step, pitches in passage.items():
        counts[step//16].append(len(pitches))
        guitars[step//16] |= any('guitar' in n['instrument'] for n in pitches.values())
    return {bar for bar, c in counts.items() if sum(c)/len(c) <= PICKED or not guitars[bar]}


def passage_octaves(passage):
    """Move a whole instrumental phrase only if its lead exceeds the available guitar range.

    Folding individual piano notes at E5 turned F4-F5-F5 into F4-F4-F4. A capo up to fret 5
    and 15 relative frets can reach C6, so that playable octave leap needs no change at all.
    """
    phrases = []
    for step in sorted(passage):
        if not phrases or step-phrases[-1][-1] > 16:
            phrases.append([])
        phrases[-1].append(step)
    result = {}
    for phrase in phrases:
        pitches = [max(passage[s]) for s in phrase if max(passage[s]) >= MELODY_FLOOR]
        shift = min((0, -12, 12, -24, 24), key=lambda v: (sum(not 40 <= p+v <= 84 for p in pitches), abs(v)))
        for step in phrase:
            # A wide piano passage can span more than the guitar in every octave.
            # Keep the common shift except at attacks it would put beyond every capo.
            top = max(passage[step])
            offset = shift
            while top+offset < OPEN[6]:
                offset += 12
            while top+offset > OPEN[1]+5+15:
                offset -= 12
            result[step] = offset
    return result


def arrange_voice_register(melody):
    """Place sung phrases above the thumb's bass without moving the instrumental introduction.

    A male vocal's Bb2 is correct in the transcription but too low for a featured fingerstyle
    melody. Move whole phrases, preserving their intervals and pitch classes; high choruses can
    stay at their original octave. Breaths, not bar lines, are the boundaries.
    """
    phrases = []
    for n in (m for m in melody if m['source'] == 'voice'):
        if not phrases or n['step']-phrases[-1][-1]['end'] >= 3 or n['step']-phrases[-1][-1]['step'] >= 12:
            phrases.append([])
        phrases[-1].append(n)
    changes = []
    for phrase in phrases:
        def cost(shift):
            pitches = [n['pitch']+shift for n in phrase]
            return (sum(not 50 <= p <= 84 for p in pitches),
                    sum(max(0, 58-p)**2+2*max(0, p-79)**2 for p in pitches)+.05*abs(shift))
        pitches = [n['pitch'] for n in phrase]
        # A line already reaching the open first string can keep a playable low pickup.
        # Compact phrases centred on the lower strings still get the thumb clear of the tune.
        low, high = min(pitches), max(pitches)
        spans_upper_strings = low >= OPEN[6] and high >= OPEN[1] and np.median(pitches) >= 55
        keep_register = high <= 84 and (low >= 55 or spans_upper_strings)
        shift = 0 if keep_register else min((0, 12, -12), key=cost)
        if shift:
            changes.append({'start_step': phrase[0]['step'], 'end_step': phrase[-1]['end'], 'semitones': shift})
            for n in phrase:
                n['pitch'] += shift
    return changes


def build_melody(notes, g):
    """Sung notes where there is singing; elsewhere the other pitched instruments.

    Returns the melody, the accompaniment notes kept as played (picked passages only) and a summary.
    """
    voice = sorted((n for n in notes if n['instrument'] == 'voice'), key=lambda n: n['start'])
    octave = 0  # The lead is adapted phrase by phrase after removing backing harmonies.
    zones = []
    for n in voice:
        if zones and n['start']-zones[-1][1] < 3.:
            zones[-1][1] = max(zones[-1][1], n['end'])
        else:
            zones.append([n['start'], n['end']])
    positions, shifts = sung_positions(voice, g) if voice else ([], [])
    groups = collections.defaultdict(list)
    for n, step, shift in zip(voice, sung_steps(voice, positions, g), shifts):
        groups[step].append(dict(n, end_step=round(g.position(n['end'])-shift)))
    picked = {}
    for step, n in lead_line(groups).items():
        picked[step] = {'step': step, 'pitch': n['pitch']+octave, 'end': max(step+1, n['end_step']), 'source': 'voice'}
        if n.get('pitch_confirmed'):
            picked[step]['pitch_confirmed'] = True
    passage = collections.defaultdict(dict)  # step -> {pitch: note}, outside the sung sections
    for n in notes:
        if n['instrument'] in ('drums', 'voice') or is_bass(n['instrument']):
            continue
        if any(a-.2 <= n['start'] <= b+.2 for a, b in zones):
            continue
        passage[g.to_step(n['start'])].setdefault(n['pitch'], n)
    as_played = picked_bars(passage)
    octaves = passage_octaves(passage)
    gap = 1 if g.step >= MIN_GAP else 2  # An eighth grid keeps fast passages plain enough to play.
    played = []
    last, strummed = -9, None
    ringing = None
    for step in sorted(passage):
        pitches = sorted(passage[step])
        top = passage[step][pitches[-1]]
        if step//16 not in as_played:
            # A strummed bar gives its top line in the phrase's register and on the eighths;
            # the same chord strummed again counts only on the beat.
            pitch = pitches[-1]+octaves[step]
            if step % 2 or step-last < gap or (pitch == strummed and step % 4):
                continue
            last, strummed = step, pitch
            picked[step] = {'step': step, 'pitch': pitch, 'end': g.to_step(top['end']), 'source': top['instrument']}
            ringing = picked[step]
            continue
        # A picked riff is already a rhythmic part. Do not discard alternate sixteenths merely
        # because its tempo is above an arbitrary threshold; the fingering search checks the hands.
        last, strummed = step, None
        # A picked bar is kept as it is played: top note, lowest note and one inner note.
        under_held = ringing and ringing['end'] > step and pitches[-1]+octaves[step] < ringing['pitch']
        if pitches[-1] >= MELODY_FLOOR and not under_held:
            picked[step] = {'step': step, 'pitch': pitches[-1]+octaves[step], 'end': g.to_step(top['end']),
                            'source': top['instrument'], 'played': True}
            ringing = picked[step]
            pitches = pitches[:-1]
        if pitches:
            # A piano's lower voice may be above G3 (e.g. Bb3 under C5); it is still the bass
            # on a strong beat. Keep its actual release, not a fabricated half-note duration.
            role = 'bass' if pitches[0] < MELODY_FLOOR or (step % 4 == 0 and pitches[0] < 60 and pitches[0] <= top['pitch']-7) else 'fill'
            n = passage[step][pitches[0]]
            played.append({'step': step, 'pitch': pitches[0]+octaves[step], 'role': role, 'end': max(step+1, g.to_step(n['end'])),
                           'source': n['instrument'], 'played': True})
        if len(pitches) > 1:
            n = passage[step][pitches[-1]]
            played.append({'step': step, 'pitch': pitches[-1]+octaves[step], 'role': 'fill', 'end': max(step+1, g.to_step(n['end'])),
                           'source': n['instrument'], 'played': True})
    melody = [picked[s] for s in sorted(picked) if s >= 0]
    played = [p for p in played if p['step'] >= 0]
    corrected = fix_octaves(melody)
    register_phrases = arrange_voice_register(melody)
    if len(melody) < 8:
        raise ArrangeError('没有识别到足够的旋律音，无法编配。')
    for a, b in zip(melody, melody[1:]):
        a['end'] = max(a['step']+1, min(a['end'], b['step']))
    melody[-1]['end'] = max(melody[-1]['end'], melody[-1]['step']+1)
    return melody, played, {'octave_shift': octave, 'octave_fixes': corrected, 'voice_notes': sum(m['source'] == 'voice' for m in melody),
                            'instrument_notes': sum(m['source'] != 'voice' for m in melody),
                            'played_bars': len(as_played), 'phrase_shifts': int(sum(abs(x) > .25 for x in shifts)),
                            'register_phrases': register_phrases}


def fix_octaves(melody, window=32, limit=9):
    """Repair brief unsupported octave excursions that return to the same vocal register.

    A new singer or an ascending phrase may sit well above the earlier local median. Only
    shift a short run when the octave change reconnects both ends of the line.
    """
    sung = [m for m in melody if m['source'] == 'voice']
    runs = []
    for n in sung:
        if (not runs or n['step'] - runs[-1][-1]['end'] >= 3
                or abs(n['pitch'] - runs[-1][-1]['pitch']) > limit):
            runs.append([])
        runs[-1].append(n)
    repairs = []
    for left, run, right in zip(runs, runs[1:], runs[2:]):
        first, last = run[0], run[-1]
        if len(run) > 2 or last['end'] - first['step'] > 8 or any(n.get('pitch_confirmed') for n in run):
            continue
        before, after = left[-1], right[0]
        if first['step'] - before['end'] >= 3 or after['step'] - last['end'] >= 3:
            continue
        shift = 12 * round(((before['pitch'] - first['pitch']) + (after['pitch'] - last['pitch'])) / 24)
        # Two distinct attacks can be an intentional high or low response. A two-octave
        # detour has stronger evidence of an error than an ordinary register change.
        if not shift or (len(run) > 1 and abs(shift) == 12):
            continue
        if max(abs(first['pitch'] + shift - before['pitch']), abs(last['pitch'] + shift - after['pitch'])) > 5:
            continue
        around = [n['pitch'] for n in sung if first['step'] - window <= n['step'] <= last['step'] + window
                  and not first['step'] <= n['step'] <= last['step']]
        if len(around) >= 4 and abs(np.median(around) - first['pitch']) > limit:
            repairs.append((run, shift))
    changed = 0
    for run, shift in repairs:
        for n in run:
            n['pitch'] += shift
        changed += len(run)
    return changed


LOW_REGISTER = 53  # Below F3 a piano or guitar note is usually the left hand's root, not a melody.


def low_root(note):
    """A bass note, or a low note of another pitched instrument (the piano's left hand in a ballad without bass)."""
    if note['instrument'] in ('drums', 'voice'):
        return False
    return note['pitch'] < 60 if is_bass(note['instrument']) else note['pitch'] < LOW_REGISTER


def estimate_chords(notes, bars, g):
    """Choose the root diatonically, then check its third against sustained accompaniment.

    Roots come from the bass and, where a song has none, from the low notes of the piano or guitar.
    """
    def coverage(spans):
        # Doubling a short stab on multiple instruments does not turn it into a sustained third.
        total, end = 0., float('-inf')
        for start, stop in sorted(spans):
            total += max(0., stop - max(end, start))
            end = max(end, stop)
        return total

    diatonic = getattr(g, '_diatonic_chords', g.chords)
    borrowed = {}
    chords = []
    previous = g.tonic if g.tonic in diatonic else next(iter(diatonic))
    for half in range(bars*2):
        a, b = g.time_of(half*8), g.time_of((half+1)*8)
        span = b - a
        weight = collections.Counter()
        root_weight = collections.Counter()
        accompaniment = collections.defaultdict(list)
        entry_bass = []
        for n in notes:
            if n['instrument'] == 'drums': continue
            start, end = max(n['start'], a), min(n['end'], b)
            overlap = end - start
            if overlap <= 0: continue
            bass = is_bass(n['instrument']) and n['pitch'] < 60
            factor = .5 if n['instrument'] == 'voice' else 3. if bass else .5 if is_bass(n['instrument']) else 1.
            weight[n['pitch'] % 12] += overlap*factor
            if low_root(n):
                root_weight[n['pitch'] % 12] += overlap*(1. if bass else .8)
            if n['instrument'] != 'voice':
                if not is_bass(n['instrument']):
                    accompaniment[n['pitch'] % 12].append((start, end))
                if n['pitch'] < 60 and start <= a + span/16 and end >= a + span*.1:
                    entry_bass.append(n['pitch'])

        def score(name):
            tones = diatonic[name]
            return (sum(v for k, v in weight.items() if k in tones)-.6*sum(v for k, v in weight.items() if k not in tones)
                    +3.*root_weight[tones[0]]+.15*(name == previous))
        current = max(diatonic, key=score) if weight else previous
        previous = current
        root, third, fifth = diatonic[current]
        interval = (third - root) % 12
        if entry_bass and min(entry_bass) % 12 == root and interval in (3, 4) and fifth == (root+7) % 12:
            other = (root + (4 if interval == 3 else 3)) % 12
            conflicting_bass = any(w >= span*.5 for pc, w in root_weight.items() if pc not in (root, other, fifth))
            if (not conflicting_bass and coverage(accompaniment[other]) >= span*.5
                    and coverage(accompaniment[third]) <= span*.05):
                current = current.removesuffix('m') if interval == 3 else current + 'm'
                borrowed[current] = (root, other, fifth)
        chords.append(current)
    # The fingering and ornament passes need these tones. Keep the song's original vocabulary
    # for root selection, including when the same grid is reused to estimate another passage.
    if borrowed or hasattr(g, '_diatonic_chords'):
        g._diatonic_chords = diatonic
        g.chords = {**diatonic, **borrowed}
    return chords


def build_events(melody, played, chords, capo, notes, g):
    """Preserve the transcribed voices first; chord-pattern notes only fill unsupported sung bars."""
    low = 40+capo
    first, last = min([melody[0]['step']]+[p['step'] for p in played]), max(p['end'] for p in melody+played)
    def register(pitch, role):
        options = [pitch+12*k for k in range(-4, 5) if placements(pitch+12*k, capo, role)]
        return min(options, key=lambda p: (abs(p-pitch), p)) if options else pitch

    events = collections.defaultdict(list)
    for m in melody:
        events[m['step']].append({'role': 'melody', 'pitch': m['pitch'], 'end': m['end'], 'source': m['source'], 'played': m.get('played', False)})
    # Even an unaccompanied pickup is intentional evidence: do not invent a bass under it.
    instrumental = {m['step']//16 for m in melody if m['source'] != 'voice'} | {p['step']//16 for p in played}
    own_bass = set()
    for p in played:
        pitch = register(p['pitch'], p['role'])
        events[p['step']].append(dict(p, pitch=pitch, register_cost=8*abs(pitch-p['pitch'])/12))
        if p['role'] == 'bass':
            own_bass.update(range(p['step']//8, (p['end']-1)//8+1))
    bass_groups = collections.defaultdict(list)
    for n in notes:
        step = g.to_step(n['start'])
        if low_root(n) and first <= step < last:
            bass_groups[step//8].append((step, n))
    supported = set(own_bass)
    for half, group in sorted(bass_groups.items()):
        if half in own_bass:
            continue
        explicit = any(is_bass(n['instrument']) for _, n in group)
        by_step = {}
        for step, n in sorted(group, key=lambda item: item[1]['pitch']):
            if is_bass(n['instrument']) != explicit:
                continue
            # Instrumental piano/guitar notes are already represented by build_melody.
            if not explicit and step//16 in instrumental:
                continue
            by_step.setdefault(step, n)
        for step, n in by_step.items():
            end = max(step+1, min(last, g.to_step(n['end'])))
            events[step].append({'role': 'bass', 'pitch': register(n['pitch'], 'bass'), 'end': end,
                                 'source': n['instrument'], 'played': True})
            supported.update(range(step//8, (end-1)//8+1))
    sounding = {}
    for m in melody:
        for s in range(m['step'], m['end']):
            sounding[s] = m['pitch']
    for half, name in enumerate(chords):
        step = half*8
        if step < first or step >= last or step//16 in instrumental: continue
        tones = g.chords[name]
        if half not in supported:
            pitch = low+((tones[0]-low) % 12)
            events[step].append({'role': 'bass', 'pitch': pitch, 'end': min(last, step+8), 'chord': name})
        fill_step = step+4
        # Clear of the tune for the whole beat: an inner note next to a sung note of the same pitch reads as melody.
        ceiling = min(sounding.get(s, 200) for s in range(fill_step-1, fill_step+4))-3
        options = [low+12+((t-(low+12)) % 12) for t in tones[1:]]
        options = [p for p in options if p <= ceiling]
        if options and fill_step < last:
            events[fill_step].append({'role': 'fill', 'pitch': min(options, key=lambda p: abs(p-57)), 'end': min(last, fill_step+4)})
    return events


def add_strum_support(events, melody, chords, capo, g):
    """A restrained chord accent under a held sung note, at most once per bar.

    These remain optional inner voices in the fingering search. Only contiguous, playable
    groups that survive the final check become actual sweeps; a piano riff gets no added strum.
    """
    used = set()
    density = collections.Counter(m['step']//16 for m in melody)
    for m in melody:
        step = m['step']
        if m['source'] != 'voice' or step % 8 or m['end']-step < 2 or step//16 in used or density[step//16] > 8:
            continue
        tones = g.chords[chords[step//8]]
        if m['pitch'] % 12 not in tones:
            continue
        group = events[step]
        existing = {n['pitch'] for n in group}
        options = [p for p in range(max(52+capo, m['pitch']-17), m['pitch']-2)
                   if p % 12 in tones and p not in existing and placements(p, capo, 'fill')]
        options.sort(key=lambda p: (p % 12 in {n % 12 for n in existing}, abs(p-(m['pitch']-8))))
        for pitch in options[:max(0, 4-len(group))]:
            group.append({'role': 'fill', 'pitch': pitch, 'end': min(m['end'], step+4), 'strum_candidate': True})
        if any(n.get('strum_candidate') for n in group):
            used.add(step//16)


def mark_strums(placed):
    """Mark a low-to-high brush only when every string in the sweep can sound safely."""
    groups = collections.defaultdict(list)
    for e in placed:
        for field in ('strum', 'strum_order', 'strum_steps'):
            e.pop(field, None)
        groups[e['step']].append(e)
    for group in groups.values():
        strings = sorted(e['string'] for e in group)
        if (not any(e.get('strum_candidate') for e in group) or not 3 <= len(group) <= 4
                or strings != list(range(strings[0], strings[-1]+1))
                or any(e['tech'] or e['steps'] < 2 for e in group)):
            continue
        for order, e in enumerate(sorted(group, key=lambda e: -e['string'])):
            e.update(strum='down', strum_order=order, strum_steps=.12)


def placements(pitch, capo, role):
    result = []
    for string, tuned in OPEN.items():
        fret = pitch-tuned-capo
        if not 0 <= fret <= 15: continue
        # The thumb stays on strings 4-6; an inner voice can follow the melody up the neck.
        if role == 'bass' and (string < 4 or fret > 7): continue
        if role == 'fill' and not 2 <= string <= 5: continue
        result.append((string, fret))
    return result


PENALTY = {'bass': 8., 'fill': 2.5}


@lru_cache(maxsize=32768)
def playable_shape(spots, capo):
    return bool(hand_shapes(list(spots), capo))


@lru_cache(maxsize=32768)
def fingerings(spots, capo):
    # Fret 15 played with the little finger and fret 11 with the index need much less travel
    # than the four frets between the notes. Use the same hand model as the independent check.
    return tuple((tuple(sorted(shape.items())), hand_position(shape)) for shape in hand_shapes(list(spots), capo))


def candidates(group, capo):
    """Every playable way to place this step's notes; only bass and fill may be left out."""
    melody = [n for n in group if n['role'] == 'melody']
    others = [n for n in group if n['role'] != 'melody']
    found = []
    for keep in itertools.product(*[(True, False)]*len(others)):
        chosen = melody+[n for n, k in zip(others, keep) if k]
        cost = sum(PENALTY[n['role']]*(2 if n.get('played') else 1) for n, k in zip(others, keep) if not k)
        for spots in itertools.product(*[placements(n['pitch'], capo, n['role']) for n in chosen]):
            if len({s for s, _ in spots}) != len(spots): continue
            # Higher pitch stays on a higher string, so the hands never cross.
            order = sorted(zip(chosen, spots), key=lambda x: -x[0]['pitch'])
            if any(a[1][0] >= b[1][0] for a, b in zip(order, order[1:])): continue
            # The same right-hand rule as the final check, so the search never picks an unpluckable group.
            if not right_hand_options(sorted((s for s, _ in spots), reverse=True)): continue
            if not playable_shape(tuple(sorted(spots)), capo): continue
            own = cost
            for n, (string, fret) in zip(chosen, spots):
                own += .06*fret+.2*max(0, fret-7)+n.get('register_cost', 0)
                if n['role'] == 'melody': own += 5.*max(0, string-3)
            found.append((own, tuple(spots), tuple(chosen)))
    return found


def solve(events, capo, g):
    """Bounded phrase search over fingerings and ringing strings, with melody sustain taking priority.

    Attack-only search could use a melody's string for a cheap fill, cutting the tune short later.
    Carry the ringing notes in each state and charge for lost duration before choosing that path.
    """
    states = {None: (0., None, None, None, ())}
    layers = []
    previous_step = None
    for step in sorted(events):
        options = candidates(events[step], capo)
        if not options:
            return None
        dt = min(g.time_of(step)-g.time_of(previous_step), (step-previous_step)*g.step) if previous_step is not None else 9.
        layer = {}
        for own, spots, chosen in options:
            for key, (cost, last_position, _, _, sounding) in states.items():
                active = [n for n in sounding if n[2] > step]
                taken = {s for s, _ in spots}
                lost = [n for n in active if n[0] in taken]
                held = [n for n in active if n[0] not in taken]
                for n in sorted(held, key=lambda n: {'fill': 0, 'bass': 1, 'melody': 2}[n[3]]):
                    if playable_shape(tuple(sorted([tuple(n[:2]) for n in held]+list(spots))), capo):
                        break
                    held.remove(n)
                    lost.append(n)
                # Losing a whole melody beat costs more than omitting an optional accompaniment.
                sustain_cost = sum({'melody': 40., 'bass': 2., 'fill': .5}[n[3]]*(n[2]-step)/4 for n in lost)
                ringing = tuple(sorted(held+[(s, f, n['end'], n['role']) for n, (s, f) in zip(chosen, spots)]))
                before = dict(key[3]) if key is not None else {}
                for fingering, position in fingerings(tuple(sorted(n[:2] for n in ringing)), capo):
                    fingers = dict(fingering)
                    if any(n[:2] in before and fingers.get(n[:2]) != before[n[:2]] for n in held if n[1]):
                        continue
                    moved = abs(position-last_position) if position is not None and last_position is not None else 0
                    if dt < shift_needs(moved): continue
                    carried = position if position is not None else last_position
                    new_key = (spots, carried, ringing, fingering)
                    total = cost+own+2*moved+sustain_cost
                    if new_key not in layer or total < layer[new_key][0]:
                        layer[new_key] = (total, carried, key, chosen, ringing)
        if not layer:
            return None
        # Ringing voices increase the state space; bound the beam for full-length songs.
        layer = dict(sorted(layer.items(), key=lambda item: item[1][0])[:48])
        layers.append((step, layer))
        states = layer
        previous_step = step
    key = min(states, key=lambda k: states[k][0])
    total = states[key][0]
    placed = []
    for step, layer in reversed(layers):
        _, _, back, chosen, _ = layer[key]
        for n, (string, fret) in zip(chosen, key[0]):
            placed.append({'step': step, 'string': string, 'fret': fret, 'pitch': n['pitch'], 'role': n['role'],
                           'end': n['end'], 'source': n.get('source'), 'tech': None, 'vibrato': False,
                           'played': n.get('played', False), 'strum_candidate': n.get('strum_candidate', False)})
        key = back
    placed.sort(key=lambda e: (e['step'], e['string']))
    return total, placed


def resolve_sustain(placed, capo, release_at=frozenset()):
    """Let notes ring only while the hand can still hold them; a note stops when its string is reused."""
    for e in placed:
        e['steps'] = max(1, e['end']-e['step'])
    by_step = collections.defaultdict(list)
    for e in placed:
        by_step[e['step']].append(e)
    active = []
    for step in sorted(by_step):
        active = [e for e in active if e['step']+e['steps'] > step]
        new = by_step[step]
        taken = {e['string'] for e in new}
        for e in list(active):
            if e['string'] in taken:
                e['steps'] = step-e['step']; active.remove(e)
        if step in release_at:
            for e in active: e['steps'] = step-e['step']
            active = []
        # A ringing harmonic needs no finger, so it never blocks a shape.
        held = [e for e in active if e['tech'] != 'harmonic']
        # Release the least important held notes until the shape is legal.
        for e in sorted(held, key=lambda x: {'ornament': 0, 'fill': 0, 'bass': 1, 'melody': 2}[x['role']]):
            if hand_shapes([(x['string'], x['fret']) for x in held+new], capo):
                break
            e['steps'] = step-e['step']; active.remove(e); held.remove(e)
        active += new
    return placed


def nearest_fretted(placed, step, direction, g):
    """Closest fretted attack before (-1) or after (+1) a step, as (seconds away, fret)."""
    options = [e for e in placed if e['fret'] and (e['step']-step)*direction > 0]
    if not options:
        return None
    e = min(options, key=lambda x: abs(x['step']-step))
    return abs(e['step']-step)*g.step, e['fret']


def add_harmonics(placed, capo, g, limit=14):
    """Turn phrase-ending melody notes into natural harmonics when the same pitch exists on an open string."""
    melody = [e for e in placed if e['role'] == 'melody']
    last = -99
    count = 0
    for a, b in zip(melody, melody[1:]+[None]):
        if count >= limit or (b and b['step']-a['step'] < 4) or a['step']-last < 16 or a.get('played'):
            continue
        others = [e for e in placed if e['step'] == a['step'] and e is not a]
        if any(e['fret'] > 0 for e in others):
            continue
        options = [(s, fret) for fret, interval in sorted(HARMONIC_INTERVAL.items(), reverse=True) for s in (1, 2, 3, 4, 5)
                   if OPEN[s]+capo+interval == a['pitch'] and all(e['string'] != s for e in others)]
        around = [x for x in (nearest_fretted(placed, a['step'], -1, g), nearest_fretted(placed, a['step'], 1, g)) if x]
        options = [o for o in options if all(dt >= shift_needs(abs(o[1]-fret)) for dt, fret in around)]
        if options:
            a['plain'] = (a['string'], a['fret'])
            a['string'], a['fret'] = min(options, key=lambda o: sum(abs(o[1]-fret) for _, fret in around))
            a['tech'] = 'harmonic'
            a['end'] = min(a['end'], a['step']+12)
            last = a['step']
            count += 1


def add_ornaments(placed, chords, capo, g):
    """In melody rests of at least three eighths, add up to three rising chord tones on the top strings."""
    melody = [e for e in placed if e['role'] == 'melody']
    attacks = {e['step'] for e in placed}
    added = []
    for a, b in zip(melody, melody[1:]):
        if b['step']-a['step'] < 6 or a.get('played') or b.get('played'):
            continue
        floor = 0
        count = 0
        # Space between attacks is not necessarily a rest: never ornament over a held melody.
        start = max(a['end'], a['step']+2)
        start += start % 2
        for step in range(start, b['step']-1, 2):
            if count == 3 or step in attacks or step//8 >= len(chords):
                continue
            tones = g.chords[chords[step//8]]
            ringing = a if a['step']+a['steps' if 'steps' in a else 'end']-(0 if 'steps' in a else a['step']) > step else None
            options = []
            for string in (4, 3, 2, 1):
                for fret in range(0, 4):
                    pitch = OPEN[string]+capo+fret
                    if pitch % 12 not in tones or pitch <= floor or pitch > 72:
                        continue
                    if ringing and (ringing['string'] == string or (ringing['fret'] and fret and abs(ringing['fret']-fret) > 3)):
                        continue
                    options.append((fret > 0, pitch, string, fret))
            if options:
                _, pitch, string, fret = min(options)
                added.append({'step': step, 'string': string, 'fret': fret, 'pitch': pitch, 'role': 'ornament',
                              'end': step+2, 'source': None, 'tech': None, 'vibrato': False})
                floor = pitch
                count += 1
    placed += added
    placed.sort(key=lambda e: (e['step'], e['string']))


def add_legato(placed, blocked):
    """Slides, hammer-ons and pull-offs between neighbouring melody notes on one string."""
    for e in placed:
        if e['tech'] in LEGATO: e['tech'] = None
        e['vibrato'] = False
    melody = [e for e in placed if e['role'] == 'melody']
    per_bar = collections.Counter()
    use_slide = True
    sources = set()
    for a, b in zip(melody, melody[1:]):
        gap = b['step']-a['step']
        delta = b['fret']-a['fret']
        if b['step'] in blocked or a['tech'] or b['tech'] or id(a) in sources or per_bar[b['step']//16] >= 2:
            continue
        if a.get('played') or b.get('played'):  # A part kept as played gets no technique it did not have.
            continue
        if a['string'] != b['string'] or a['step']+a['steps'] != b['step'] or not 2 <= gap <= 4 or not 1 <= abs(delta) <= 4:
            continue
        if any(e['step'] == b['step'] and e is not b for e in placed):
            continue
        other_fret_held = any(e['step'] < b['step'] < e['step'] + e['steps']
                              and e['fret'] > 0 and e['tech'] != 'harmonic' for e in placed)
        # A slide needs the fretting hand free. Keep already sounding voices
        # and use a hammer-on or pull-off when a finger is still holding them.
        if a['fret'] and b['fret'] and use_slide and not other_fret_held:
            b['tech'] = 'slide'
        elif delta > 0:
            b['tech'] = 'hammer'
        elif a['fret']:
            b['tech'] = 'pull'
        else:
            continue
        use_slide = not use_slide
        sources.add(id(b))
        per_bar[b['step']//16] += 1
    source_ids = set()
    for a, b in zip(melody, melody[1:]):
        if b['tech'] in LEGATO: source_ids.add(id(a))
    for e in melody:
        if e['steps'] >= 6 and e['fret'] and not e['tech'] and id(e) not in source_ids and e['step'] not in blocked and not e.get('played'):
            e['vibrato'] = True


def cell_text(e, previous_fret):
    if e['tech'] == 'slide':
        mark = '/' if e['fret'] > previous_fret else '\\'
    else:
        mark = {'hammer': 'h', 'pull': 'p', 'harmonic': '*'}.get(e['tech'], '')
    text = f"{mark}{e['fret']}{'~' if e['vibrato'] else ''}"
    return text.rjust(2, '-').ljust(3, '-')


def render_text(placed, chords, capo, bars, title, g):
    grid = {}
    previous = {}
    sweeps = {e['step']: e['strum'] for e in placed if e.get('strum')}
    for e in sorted(placed, key=lambda x: x['step']):
        grid[(e['step'], e['string'])] = cell_text(e, previous.get(e['string'], 0))
        previous[e['string']] = e['fret']
    lines = [title, f'调弦：标准（E A D G B E），变调夹第 {capo} 品；谱上品位从变调夹算起，0 = 空弦',
             f'速度：约 {g.bpm:g} BPM，4/4（自动估计）。每小节 16 格，一格是十六分音符。',
             '同一竖列同时拨弦。右手：4-6 弦低音用拇指，1-3 弦旋律和内声部用 i m a。',
             '技巧：h 击弦  p 勾弦  / 上滑  \\ 下滑（这三种都不再拨弦）  *12 自然泛音（轻触弦，不按下）  ~ 揉弦', '']
    if sweeps:
        lines.insert(-1, '扫弦行：v 下扫（低音弦到高音弦），^ 上扫；仅扫该列标出的连续弦。')
    for start in range(0, bars, 2):
        pair = [b for b in (start, start+1) if b < bars]
        lines.append(''.join(f'小节 {b+1}'.ljust(49) for b in pair))
        lines.append('  '+''.join((chords[b*2].ljust(24)+chords[b*2+1].ljust(25)) for b in pair))
        lines.append('  '+''.join('1  .  &  .  2  .  &  .  3  .  &  .  4  .  &  . '+' ' for _ in pair))
        if sweeps:
            lines.append('扫 '+ '|'.join(''.join(('v' if sweeps.get(b*16+i) == 'down' else '^' if sweeps.get(b*16+i) == 'up' else ' ').center(3)
                                               for i in range(16)) for b in pair))
        for string, label in zip(range(1, 7), 'eBGDAE'):
            cells = [''.join(grid.get((b*16+i, string), '---') for i in range(16)) for b in pair]
            lines.append(f'{label}|'+'|'.join(cells)+'|')
        lines.append('')
    return '\n'.join(lines)


def bend_value(semitones):
    return max(-8192, min(8191, round(semitones/12*8191)))  # Bend range is set to 12 semitones below.


def write_midi(path, placed, g, roles=None):
    """One channel per string, as guitar MIDI does, so a slide or vibrato bends only its own string."""
    ticks = 120
    midi = mido.MidiFile(ticks_per_beat=480)
    track = mido.MidiTrack()
    midi.tracks.append(track)
    points = [(0, 0, mido.MetaMessage('time_signature', numerator=4, denominator=4))]
    if len(g.beats) > 1:
        # A tempo per beat, so the MIDI keeps the recording's timing (and lines up with it from t0).
        for i, (a, b) in enumerate(zip(g.beats, g.beats[1:])):
            points.append((i*4*ticks, 0, mido.MetaMessage('set_tempo', tempo=round((b-a)*1e6))))
    else:
        points.append((0, 0, mido.MetaMessage('set_tempo', tempo=mido.bpm2tempo(g.bpm))))
    for channel in range(6):
        points.append((0, 1, mido.Message('program_change', channel=channel, program=25)))
        for control, value in ((101, 0), (100, 0), (6, 12), (38, 0)):
            points.append((0, 1, mido.Message('control_change', channel=channel, control=control, value=value)))
    by_string = collections.defaultdict(list)
    for e in placed:
        if roles is None or e['role'] in roles:
            by_string[e['string']].append(e)
    for string, notes in by_string.items():
        channel = string-1
        notes.sort(key=lambda e: e['step'])
        for e, after in zip(notes, notes[1:]+[None]):
            if e['tech'] == 'slide' and roles is None:
                continue
            offset = e.get('strum_order', 0)*e.get('strum_steps', 0) if e.get('strum') else 0
            start, stop = round((e['step']+offset)*ticks), (e['step']+e['steps'])*ticks
            velocity = VELOCITY[e['role']]-(16 if e['tech'] in LEGATO else 0)
            end = stop
            if after and after['tech'] == 'slide' and roles is None:
                semitones = after['fret']-e['fret']
                end = (after['step']+after['steps'])*ticks
                ramp = min(ticks, stop-start)
                for i in range(1, 7):
                    points.append((stop-ramp+ramp*i//6-1, 2, mido.Message('pitchwheel', channel=channel, pitch=bend_value(semitones*i/6))))
                points.append((end, 1, mido.Message('pitchwheel', channel=channel, pitch=0)))
            # Order at one tick: note off, bend reset, note on.
            points.append((end, 0, mido.Message('note_off', channel=channel, note=e['pitch'], velocity=0)))
            points.append((start, 3, mido.Message('note_on', channel=channel, note=e['pitch'], velocity=velocity)))
            if e['vibrato']:
                begin = start+(stop-start)//4
                for i, tick in enumerate(range(begin, stop-20, 20)):
                    swing = [0, .25, 0, -.25][i % 4]
                    points.append((tick, 2, mido.Message('pitchwheel', channel=channel, pitch=bend_value(swing))))
                points.append((stop, 1, mido.Message('pitchwheel', channel=channel, pitch=0)))
    now = 0
    for tick, _, message in sorted(points, key=lambda p: (p[0], p[1])):
        track.append(message.copy(time=tick-now))
        now = tick
    midi.save(path)


NOTE_VALUES = ((16, 1, False), (12, 2, True), (8, 2, False), (6, 4, True), (4, 4, False), (3, 8, True), (2, 8, False), (1, 16, False))


def split_length(position, length):
    """Note values for a span: largest value that fits and sits on its own grid."""
    values = []
    while length > 0:
        for steps, value, dotted in NOTE_VALUES:
            if steps <= length and position % min(steps, 4 if steps > 4 else steps) == 0:
                values.append((value, dotted, steps))
                position += steps; length -= steps
                break
    return values


def write_voice(voice, notes, bar, sources):
    """Write one bar of one voice exactly: a note held across a beat continues as a tie."""
    start, stop = bar*16, (bar+1)*16
    cuts = {start, stop}
    for e in notes:
        for point in (e['step'], e['step']+e['steps']):
            if start < point < stop: cuts.add(point)
    voice.beats.clear()
    points = sorted(cuts)
    for a, c in zip(points, points[1:]):
        sounding = [e for e in notes if e['step'] <= a < e['step']+e['steps']]
        pieces = split_length(a-start, c-a)
        at = a
        for value, dotted, steps in pieces:
            beat = gp.Beat(voice, status=gp.BeatStatus.normal if sounding else gp.BeatStatus.rest)
            beat.duration = gp.Duration(value=value, isDotted=dotted)
            for e in sounding:
                note = gp.Note(beat, value=e['fret'], string=e['string'], velocity=VELOCITY[e['role']],
                               type=gp.NoteType.normal if at == e['step'] else gp.NoteType.tie)
                if e['tech'] == 'harmonic':
                    note.effect.harmonic = gp.NaturalHarmonic()
                note.effect.vibrato = e['vibrato']
                # A legato technique belongs to the last sounding piece of the note before it.
                if at+steps == e['step']+e['steps'] and id(e) in sources:
                    if sources[id(e)] == 'slide':
                        note.effect.slides = [gp.SlideType.legatoSlideTo]
                    else:
                        note.effect.hammer = True
                beat.notes.append(note)
            sweep = next((e for e in sounding if e['step'] == at and e.get('strum')), None)
            if sweep:
                direction = gp.BeatStrokeDirection.down if sweep['strum'] == 'down' else gp.BeatStrokeDirection.up
                beat.effect.stroke = gp.BeatStroke(direction, value=gp.Duration.sixtyFourth)
            voice.beats.append(beat)
            at += steps


def write_gp5(path, placed, capo, bars, title, g):
    """Melody in voice 1, accompaniment in voice 2, so neither cuts the other short."""
    # GP5 stores text in cp1252, so characters it cannot hold (such as Chinese) are left out of the title.
    song = gp.Song(title=title.encode('cp1252', 'ignore').decode('cp1252').strip(' -') or 'Fingerstyle guitar', tempo=round(g.bpm))
    track = song.tracks[0]
    track.name = 'Fingerstyle guitar'
    track.offset = capo
    track.channel.instrument = 25
    while len(track.measures) < bars:
        song.newMeasure()
    sources = {}
    by_string = collections.defaultdict(list)
    for e in placed:
        by_string[e['string']].append(e)
    for notes in by_string.values():
        notes.sort(key=lambda e: e['step'])
        for a, b in zip(notes, notes[1:]):
            if b['tech'] in LEGATO:
                sources[id(a)] = b['tech']
    # A stroke belongs to one GP beat. Put the swept accompaniment in the melody voice so a
    # single brush includes the entire chord; write_voice keeps each note's releases and ties.
    melody = [e for e in placed if e['role'] == 'melody' or e.get('strum')]
    others = [e for e in placed if e['role'] != 'melody' and not e.get('strum')]
    for bar in range(bars):
        voices = track.measures[bar].voices
        write_voice(voices[0], [e for e in melody if e['step'] < (bar+1)*16 and e['step']+e['steps'] > bar*16], bar, sources)
        write_voice(voices[1], [e for e in others if e['step'] < (bar+1)*16 and e['step']+e['steps'] > bar*16], bar, sources)
    gp.write(song, str(path))
    gp.parse(str(path))  # Round-trip: a file Guitar Pro cannot read fails here, not for the player.


def tab_data(placed, capo, bars, chords, g, extra=None):
    data = {'format': 'guitar-tab-v1', 'capo': capo, 'bpm': g.bpm, 'step_seconds': g.step, 't0': g.t0, 'bars': bars,
            'chords': chords, 'events': [{k: e[k] for k in EVENT_FIELDS} for e in placed]}
    for target, original in zip(data['events'], placed):
        target.update({k: original[k] for k in ('strum', 'strum_order', 'strum_steps') if k in original})
    if g.beats:
        # Beat times in the recording, so playback beside the original follows its timing.
        data['beats'] = list(g.beats[:bars*4+1])
    data.update(extra or {})
    return data


def checked(placed, capo, bars, chords, g, title):
    data = tab_data(placed, capo, bars, chords, g)
    text = render_text(placed, chords, capo, bars, title, g)
    problems, fingering = check(data, text)
    return data, text, problems, fingering


def arrange_rules(notes, analysis, title, log=print, *, chord_estimator=None):
    """Rule-based draft with every technique the rules can place; returns everything later steps need."""
    notes = [n for n in notes if n['end'] > n['start']]
    g = Grid(analysis['bpm'], analysis['t0'], {k: tuple(v) for k, v in analysis['chords'].items()}, analysis['tonic_chord'],
             tuple(analysis.get('beats', ())))
    melody, played, melody_info = build_melody(notes, g)
    bars = (max(m['end'] for m in melody+played)+15)//16+1
    chords = (chord_estimator or estimate_chords)(notes, bars, g)
    results = []
    for capo in range(0, 6):
        events = build_events(melody, played, chords, capo, notes, g)
        add_strum_support(events, melody, chords, capo, g)
        solved = solve(events, capo, g)
        if solved is None:
            log(f'变调夹 {capo}：找不到可弹的指位')
            continue
        total, placed = solved
        results.append((total, capo, placed))
        log(f'变调夹 {capo}：代价 {total:.0f}，最高 {max(e["fret"] for e in placed)} 品')
    if not results:
        raise ArrangeError('这首歌的旋律在任何变调夹位置都排不出可弹的指位。')
    # A cheap attack path is not enough: prefer a capo whose entire sustained arrangement also
    # passes the independent checker, before considering any embellishments.
    for total, capo, placed in sorted(results, key=lambda r: r[0]):
        plain = copy.deepcopy(placed)
        blocked = set()
        for _ in range(12):
            resolve_sustain(plain, capo, frozenset(blocked))
            _, _, plain_problems, _ = checked(plain, capo, bars, chords, g, title)
            release = {step for kind, step, _ in plain_problems if kind.startswith('left_hand_')}-blocked
            if not release:
                break
            blocked.update(release)
        if not plain_problems:
            break
        log(f'变调夹 {capo}：完整延音检查有 {len(plain_problems)} 处问题，尝试其他指位方案')
    else:
        raise ArrangeError('候选指位未通过完整可弹性检查，无法导出可靠的吉他谱。')
    add_harmonics(placed, capo, g)
    add_ornaments(placed, chords, capo, g)
    removed = collections.Counter()
    for _ in range(80):
        resolve_sustain(placed, capo, frozenset(blocked))
        add_legato(placed, blocked)
        _, _, problems, _ = checked(placed, capo, bars, chords, g, title)
        if not problems:
            break
        changed = False
        for kind, step, _ in problems:
            for e in [x for x in placed if x['step'] == step]:
                if e['role'] == 'ornament':
                    placed.remove(e); removed['ornament'] += 1; changed = True
                elif e['tech'] == 'harmonic':
                    e['string'], e['fret'] = e.pop('plain'); e['tech'] = None; removed['harmonic'] += 1; changed = True
            if kind == 'left_hand_transition':
                for e in [x for x in placed if x['tech'] == 'harmonic' and abs(x['step']-step) <= 16]:
                    e['string'], e['fret'] = e.pop('plain'); e['tech'] = None; removed['harmonic'] += 1; changed = True
            if step not in blocked:
                blocked.add(step); changed = True
        if not changed:
            break
    data, text, problems, fingering = checked(placed, capo, bars, chords, g, title)
    if problems:
        # Fall back to the plain fingering, which the solver proved playable step by step.
        log(f'规则加花后仍有 {len(problems)} 处问题，改用不加花的版本')
        placed = plain
        data, text, problems, fingering = checked(placed, capo, bars, chords, g, title)
    mark_strums(plain)
    mark_strums(placed)
    data, text, problems, fingering = checked(placed, capo, bars, chords, g, title)
    return {'grid': g, 'capo': capo, 'bars': bars, 'chords': chords, 'placed': placed, 'plain': plain,
            'melody_info': melody_info, 'removed_by_check': dict(removed), 'problems': problems,
            'text': text, 'data': data, 'fingering': fingering}


def embellishment_candidates(placed, g):
    """Each technique or ornament group the rules placed, as something the model may keep or drop."""
    found = []
    ornaments = sorted((i for i, e in enumerate(placed) if e['role'] == 'ornament'), key=lambda i: placed[i]['step'])
    group = []
    for i in ornaments:
        if group and placed[i]['step']-placed[group[-1]]['step'] > 4:
            found.append({'kind': 'ornament', 'events': group}); group = []
        group.append(i)
    if group:
        found.append({'kind': 'ornament', 'events': group})
    for i, e in enumerate(placed):
        if e['tech'] in ('harmonic', 'hammer', 'pull', 'slide'):
            found.append({'kind': e['tech'], 'events': [i]})
        if e['vibrato']:
            found.append({'kind': 'vibrato', 'events': [i]})
    found.sort(key=lambda c: (placed[c['events'][0]]['step'], c['kind']))
    for cid, c in enumerate(found):
        first = placed[c['events'][0]]
        c['id'] = cid
        c['step'] = first['step']
        c['bar'] = first['step']//16+1
        c['beat'] = round(first['step'] % 16/4+1, 2)
        c['notes'] = [{'string': placed[i]['string'], 'fret': placed[i]['fret'], 'pitch': placed[i]['pitch']} for i in c['events']]
    return found


def remove_ornaments(placed, drop):
    """Recover the original note tails in gaps left by discarded ornaments."""
    if not drop:
        return placed
    removed_steps = {placed[i]['step'] for i in drop}
    kept = [e for i, e in enumerate(placed) if i not in drop]
    attacks = sorted({e['step'] for e in kept})
    vacated = removed_steps.difference(attacks)
    for e in kept:
        release = e['step'] + e['steps']
        if release not in vacated or release >= e['end']:
            continue
        # Up to the next surviving attack, the hand can keep exactly the shape
        # it already held. The source release still bounds intentional rests.
        following = bisect_right(attacks, release)
        end = min(e['end'], attacks[following]) if following < len(attacks) else e['end']
        e['steps'] = end - e['step']
    return kept


def apply_selection(state, chosen_ids, title, log=print):
    """Drop the candidates not chosen; re-check and restore nearby candidates until the tab is playable."""
    g, capo, bars, chords = state['grid'], state['capo'], state['bars'], state['chords']
    base = state['placed']
    found = state['candidates']
    keep = set(chosen_ids)
    restored = []
    for _ in range(12):
        placed = copy.deepcopy(base)
        drop = set()
        for c in found:
            if c['id'] in keep: continue
            for i in c['events']:
                e = placed[i]
                if c['kind'] == 'ornament':
                    drop.add(i)
                elif c['kind'] == 'harmonic' and e.get('plain'):
                    e['string'], e['fret'] = e['plain']; e['tech'] = None
                    # A fretted note needs the hand, so it may not ring over the next melody attack.
                    following = [x['step'] for x in placed if x['step'] > e['step'] and x['role'] == 'melody']
                    if following: e['steps'] = min(e['steps'], following[0]-e['step'])
                elif c['kind'] in LEGATO:
                    e['tech'] = None
                elif c['kind'] == 'vibrato':
                    e['vibrato'] = False
        placed = remove_ornaments(placed, drop)
        mark_strums(placed)
        data, text, problems, fingering = checked(placed, capo, bars, chords, g, title)
        if not problems:
            return {'placed': placed, 'data': data, 'text': text, 'fingering': fingering,
                    'kept': sorted(keep), 'restored': sorted(restored)}
        steps = {p[1] for p in problems}
        near = [c['id'] for c in found if c['id'] not in keep and any(abs(c['step']-s) <= 16 for s in steps)]
        if not near:
            break
        keep.update(near); restored += near
        log(f'有 {len(problems)} 处可弹性问题，恢复附近 {len(near)} 个加花')
    log('筛选后的版本无法通过检查，保留全部规则加花')
    return {'placed': base, 'data': state['data'], 'text': state['text'], 'fingering': state['fingering'],
            'kept': [c['id'] for c in found], 'restored': [c['id'] for c in found if c['id'] not in set(chosen_ids)]}


def difficulty_level(report, bars, seconds):
    """A 1-5 star estimate for the catalogue, from attack rate, reach and technique count."""
    rate = report['events']/max(seconds, 1)
    score = 1+(rate > 2.5)+(rate > 4)+(report['max_fret'] > 7)+(report['max_plucks'] >= 3)
    return max(1, min(5, score))


def export(out_dir, placed, data, text, capo, bars, chords, g, title):
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir/'fingerstyle_tab.txt').write_text(text, encoding='utf-8')
    write_midi(out_dir/'fingerstyle.mid', placed, g)
    write_midi(out_dir/'melody.mid', placed, g, roles={'melody'})
    write_midi(out_dir/'accompaniment.mid', placed, g, roles={'bass', 'fill', 'ornament'})
    write_gp5(out_dir/'fingerstyle.gp5', placed, capo, bars, title, g)


def report_for(data, problems, fingering):
    return summary(data, problems, fingering)
