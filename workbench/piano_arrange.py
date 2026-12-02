"""Two-hand piano scores from the cloud transcriptions. Pure computation: no model is loaded here.

solo      The whole song for one pianist: the sung tune (the leading instrument where nobody sings) in the right
          hand with the harmony notes that fit under it, bass and accompaniment in the left.
original  Only what the piano on the recording plays, divided between the hands.

Both use the workbench's sixteenth grid and come out in the same format (piano-score-v1). Each hand holds at
most five notes within a ninth; whatever does not fit is released early, moved to the other hand or left out,
and the report says how much.
"""
import bisect
import collections
import math

from . import arrange, piano_chords, piano_ring

FORMAT = 'piano-score-v1'
MODES = {'solo': '独奏改编', 'original': '原曲钢琴'}
LOWEST, HIGHEST = 21, 108
MAX_FINGERS = 5
MAX_SPAN = 14          # A major ninth.
JUMP = 22              # Semitones a hand may move between neighbouring attacks...
JUMP_SECONDS = .16     # ...that are closer together than this.
VELOCITY = {'melody': 86, 'bass': 68, 'inner': 54, 'accompaniment': 56}
KEYBOARDS = ('piano', 'organ', 'harpsichord', 'clavinet', 'celesta', 'keyboard')
STRUCK, ROLLED = .06, .08  # Seconds between notes struck together, and between those of a rolled chord...
ROLL, HELD = .3, .4    # ...which takes this long at most, and whose notes are all held this long after it.
MATCH = .08            # Seconds between two transcriptions of one attack.
NOTE_FIELDS = ('step', 'steps', 'pitch', 'hand', 'role', 'velocity', 'source')
PEDALLED = .6          # Of a passage kept as played: that much pedal was heard, so it was heard well.
LEVEL, RANGE = 74, .6  # The velocity of the tune in passages kept as played, and how much of their own range they keep.
ALONE, STRAY = 3, .1   # Notes a bar the piano plays on its own, and the share of them another instrument may seem to play.
CHORD_WINDOW = 8       # Chords are estimated per half bar.


class PianoError(Exception):
    pass


def is_keyboard(instrument):
    return any(name in instrument for name in KEYBOARDS)


def grid_of(analysis):
    return arrange.Grid(analysis['bpm'], analysis['t0'], {k: tuple(v) for k, v in analysis['chords'].items()},
                        analysis['tonic_chord'], tuple(analysis.get('beats', ())))


def usable(notes):
    return [n for n in notes if n['end'] > n['start'] and LOWEST <= n['pitch'] <= HIGHEST]


class Attacks:
    """Find notes of one pitch that start near a time."""

    def __init__(self, notes):
        self.by_pitch = collections.defaultdict(list)
        for n in notes:
            self.by_pitch[n['pitch']].append((n['start'], n.get('velocity')))
        for values in self.by_pitch.values():
            values.sort(key=lambda v: v[0])

    def near(self, pitch, start, window=MATCH):
        values = self.by_pitch.get(pitch)
        if not values:
            return None
        times = [v[0] for v in values]
        i = bisect.bisect_left(times, start-window)
        return values[i] if i < len(values) and times[i] <= start+window else None


def snapped(note, g, **extra):
    """The note on the grid: {'step', 'steps', ...}."""
    step = g.to_step(note['start'])
    return dict({'step': step, 'steps': max(1, g.to_step(note['end'])-step), 'pitch': note['pitch'],
                 'velocity': note.get('velocity'), 'source': note['instrument']}, **extra)


def together(notes, g):
    """[the notes on the grid], those of one chord on one step: hands are never exactly together, and a chord rolled
    upwards is written as a chord instead of a run of sixteenths."""
    groups = []
    for n in sorted(notes, key=lambda n: (n['start'], n['pitch'])):
        group = groups[-1] if groups else []
        last = group[-1] if group else None
        if last and n['start']-group[0]['start'] <= ROLL and n['pitch'] not in {m['pitch'] for m in group} and \
                (n['start']-last['start'] <= STRUCK or n['start']-last['start'] <= ROLLED and n['pitch'] > last['pitch'] and
                 all(m['end']-n['start'] >= HELD for m in group+[n])):
            group.append(n)
        else:
            groups.append([n])
    out = []
    for group in groups:
        # Two notes one after the other are a figure; three held ones are a chord.
        rolled = any(b['start']-a['start'] > STRUCK for a, b in zip(group, group[1:]))
        steps = [g.to_step(n['start']) for n in group]
        if len(group) > 1 and not (rolled and len(group) < 3):
            # The strongest beat among those its notes fall on.
            steps = [max(set(steps), key=lambda s: (next(k for k in (16, 8, 4, 2, 1) if s % k == 0), s))]*len(group)
        for n, step in zip(group, steps):
            out.append(dict(snapped(n, g), start=n['start'], step=step, steps=max(1, g.to_step(n['end'])-step)))
    return out


def fold_into(pitch, low, high):
    while pitch > high: pitch -= 12
    while pitch < low: pitch += 12
    return pitch


# ---- The piano on the recording.

def solo_recording(notes):
    """True for a piano recording without singing or a band: then the mix is better evidence than a separated stem."""
    pitched = [n for n in notes if n['instrument'] != 'drums']
    if not pitched:
        return False
    keyboard = sum(is_keyboard(n['instrument']) for n in pitched)
    voice = sum(n['instrument'] == 'voice' for n in pitched)
    return keyboard >= .85*len(pitched) and voice <= .05*len(pitched) and len(notes)-len(pitched) <= .03*len(notes)


def sounding(notes, lead=.1, ring=1.):
    """A test whether any of the notes sounds at a time, or rang a moment before it."""
    spans = []
    for n in sorted(notes, key=lambda n: n['start']):
        if spans and n['start']-lead <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], n['end']+ring)
        else:
            spans.append([n['start']-lead, n['end']+ring])
    starts = [a for a, _ in spans]

    def test(t):
        i = bisect.bisect_right(starts, t)-1
        return i >= 0 and t <= spans[i][1]
    return test


def piano_notes(notes, piano, fitting=lambda n: True):
    """(notes, pedals, report) of the recorded piano: Transkun checked against MuScriptor's instrument labels.

    fitting: whether a note goes with the song's key or chords, asked where nothing else says the piano plays it."""
    if solo_recording(notes):
        found = usable(piano['mix']['notes'])
        return found, piano['mix']['pedals'], {'source': 'mix', 'notes': len(found), 'removed': 0}
    keyboard = Attacks([n for n in notes if is_keyboard(n['instrument'])])
    # Singing and bass leak into a separated piano stem; a soft stem note on top of one of theirs is not the piano.
    leaking = Attacks([n for n in notes if n['instrument'] == 'voice' or arrange.is_bass(n['instrument'])])
    # Where nothing else sounds there is no leak, however softly the piano is played: the mix has the same notes then.
    mix, company = Attacks(usable(piano['mix']['notes'])), sounding([n for n in notes if not is_keyboard(n['instrument'])])
    kept = []
    stem = usable(piano['stem']['notes'])
    for n in stem:
        if keyboard.near(n['pitch'], n['start']):
            kept.append(n)
        elif not company(n['start']) and mix.near(n['pitch'], n['start']) and fitting(n):
            kept.append(n)
        elif n['velocity'] >= 40 and n['end']-n['start'] >= .08 and not leaking.near(n['pitch'], n['start']) and fitting(n):
            kept.append(n)
    return kept, piano['stem']['pedals'], {'source': 'stem', 'notes': len(kept), 'removed': len(stem)-len(kept)}


def has_piano(notes, found, report):
    if len(found) < 40:
        return False
    if report['source'] == 'mix':
        return True
    pitched = sum(n['instrument'] != 'drums' for n in notes) or 1
    keyboard = sum(is_keyboard(n['instrument']) for n in notes)
    return keyboard >= .03*pitched


def split_hands(notes):
    """Give every note a hand. Viterbi over where each attack is cut: compact hands that move little and do not cross."""
    groups = collections.defaultdict(list)
    for n in notes:
        groups[n['step']].append(n)
    states = {None: (0., 48., 72., ())}  # cut -> cost, left centre, right centre, path
    for step in sorted(groups):
        group = sorted(groups[step], key=lambda n: n['pitch'])
        pitches = [n['pitch'] for n in group]
        following = {}
        for cost, left, right, path in states.values():
            for cut in range(len(group)+1):
                low, high = pitches[:cut], pitches[cut:]
                total, l, r = cost, left, right
                if low:
                    centre = (low[0]+low[-1])/2
                    total += .12*abs(centre-left)+2.*max(0, low[-1]-low[0]-MAX_SPAN)+4.*max(0, len(low)-MAX_FINGERS)
                    total += .25*max(0, low[-1]-62)
                    l = .5*left+.5*centre
                if high:
                    centre = (high[0]+high[-1])/2
                    total += .12*abs(centre-right)+2.*max(0, high[-1]-high[0]-MAX_SPAN)+4.*max(0, len(high)-MAX_FINGERS)
                    total += .25*max(0, 58-high[0])
                    r = .5*right+.5*centre
                total += .2*max(0, l-r+6)
                if cut not in following or total < following[cut][0]:
                    following[cut] = (total, l, r, (path, cut))
        states = following
    if not groups:
        return []
    path, cuts = min(states.values(), key=lambda s: s[0])[3], []
    while path:
        path, cut = path
        cuts.append(cut)
    out = []
    for step, cut in zip(sorted(groups), reversed(cuts)):
        for i, n in enumerate(sorted(groups[step], key=lambda n: n['pitch'])):
            out.append(dict(n, hand='L' if i < cut else 'R'))
    return out


def original_events(notes, piano, g, bars, chords, fitting=lambda n: True):
    found, pedals, report = piano_notes(notes, piano, fitting)
    if not has_piano(notes, found, report):
        raise PianoError('这首歌里没有足够的钢琴，无法生成原曲钢琴谱，可以使用独奏改编。')
    events = {}
    for e in together(found, g):
        if e['step'] < 0:
            continue
        key = e['step'], e['pitch']
        if key not in events or (e['velocity'] or 0) > (events[key]['velocity'] or 0):
            events[key] = e
    placed = split_hands(list(events.values()))
    tops, bottoms = {}, {}
    for e in placed:
        tops[e['step']] = max(tops.get(e['step'], 0), e['pitch'])
        bottoms[e['step']] = min(bottoms.get(e['step'], 200), e['pitch'])
    for e in placed:
        e['role'] = ('melody' if e['hand'] == 'R' and e['pitch'] == tops[e['step']] else
                     'bass' if e['hand'] == 'L' and e['pitch'] == bottoms[e['step']] else
                     'inner' if e['hand'] == 'R' else 'accompaniment')
    spans = [(max(0, g.to_step(p['start'])), g.to_step(p['end'])) for p in pedals]
    spans = [{'step': a, 'steps': b-a} for a, b in spans if b > a]
    others = [snapped(n, g) for n in notes if n['instrument'] not in ('drums', 'voice')]
    sung = {step//16 for n in notes if n['instrument'] == 'voice' for step in (g.to_step(n['start']), g.to_step(n['end']))}
    alone = piano_alone(list(events.values()), others, [bar for bar in range(bars) if bar not in sung])
    spans = outside(spans, alone)+kept_pedals(spans, alone, found, chords, g)
    return placed, sorted(spans, key=lambda s: s['step']), report


# ---- The whole song for one pianist.

def piano_alone(recorded, others, free):
    """Bars of the passages in which only the piano plays. It is kept there as played, rests and all: choosing bar by
    bar would put a made-up accompaniment between two recorded bars of one introduction.

    recorded: the piano's notes; others: every instrument's except drums and singing; free: bars nobody sings in."""
    piano, band = (collections.Counter(e['step']//16 for e in events) for events in
                   (recorded, [e for e in others if not is_keyboard(e['source'])]))
    out, run = set(), []
    for bar in sorted(free)+[None]:
        if run and bar != run[-1]+1:
            played = [piano[b] for b in run if piano[b]]
            if played and sum(played) >= ALONE*len(played):
                out.update(run)
            run = []
        # A stray note is a mistake in the transcription rather than a band.
        if bar is not None and band[bar] <= STRAY*piano[bar]:
            run.append(bar)
    return out


def outside(spans, bars):
    """What of the spans lies in other bars."""
    out = []
    for s in spans:
        end, piece = s['step']+s['steps'], None
        for bar in range(s['step']//16, (end-1)//16+1):
            a, b = max(s['step'], bar*16), min(end, (bar+1)*16)
            if bar in bars:
                piece = None
            elif piece:
                piece['steps'] = b-piece['step']
            else:
                piece = {'step': a, 'steps': b-a}
                out.append(piece)
    return out


def kept_pedals(spans, kept, found, chords, g):
    """The pedalling of the bars kept as played. Where the recording rings on although hardly any pedal was heard in it,
    the pedal follows the harmony, as a pianist would have it."""
    out, runs = [], []
    for bar in sorted(kept):
        if runs and runs[-1][-1] == bar-1:
            runs[-1].append(bar)
        else:
            runs.append([bar])
    for run in runs:
        first, stop = run[0]*16, (run[-1]+1)*16
        own = [{'step': a, 'steps': b-a} for a, b in ((max(first, s['step']), min(stop, s['step']+s['steps'])) for s in spans) if b > a]
        notes = [n for n in found if first <= g.position(n['start']) < stop]
        if sum(s['steps'] for s in own) >= PEDALLED*(stop-first) or piano_ring.rings(notes) is False:
            out += own
            continue
        struck = {g.to_step(n['start'])//CHORD_WINDOW for n in notes}
        new = []
        for half in range(first//CHORD_WINDOW, stop//CHORD_WINDOW):
            if half % 2 and chords[half] == chords[half-1] and new and new[-1]['step']+new[-1]['steps'] == half*CHORD_WINDOW:
                new[-1]['steps'] += CHORD_WINDOW
            elif half in struck:
                new.append({'step': half*CHORD_WINDOW, 'steps': CHORD_WINDOW})
        out += new
    return out


def levelled(events):
    """The kept passages as loud as the arranged ones around them. A soft introduction would be lost beside these."""
    tops = {}
    for e in events:
        if e.get('velocity') and e['pitch'] > tops.get(e['step'], {'pitch': 0})['pitch']:
            tops[e['step']] = e
    if not tops:
        return events
    middle = sorted(e['velocity'] for e in tops.values())[len(tops)//2]
    return [dict(e, velocity=max(1, min(110, round(LEVEL+RANGE*(e['velocity']-middle))))) if e.get('velocity') else e for e in events]


def sung_zones(voice):
    zones = []
    for n in voice:
        if zones and n['start']-zones[-1][1] < 3.:
            zones[-1][1] = max(zones[-1][1], n['end'])
        else:
            zones.append([n['start'], n['end']])
    return zones


HEARD, LEAP, HEIGHT = 12., .2, .1  # Weights: how strongly a note sounds, how far the line moves, how far it lies under others.


def sung_lead(groups):
    """{step: the lead's note} where singers overlap: what sounds strongest, as a line without needless leaps.

    Chosen over all notes at once, so one doubtful note cannot pull the rest of a chorus into a harmony part. At
    nearly equal evidence the upper part is the tune.
    """
    best, last = {None: (0., ())}, None
    for step in sorted(groups):
        options = {}
        for n in sorted(groups[step], key=lambda n: n['end']-n['start']):
            options[n['pitch']] = n
        loudest = max(n.get('strength') or 0. for n in options.values())
        start = min(n['start'] for n in options.values())
        near = math.exp(last-start) if last is not None else 0.
        following = {}
        for pitch, n in options.items():
            weaker = 1-n['strength']/loudest if loudest and n.get('strength') is not None else 0.
            own = HEARD*weaker+HEIGHT*(max(options)-pitch)
            came = min(best, key=lambda q: best[q][0]+(LEAP*near*min(12, abs(pitch-q)) if q is not None else 0.))
            cost = best[came][0]+(LEAP*near*min(12, abs(pitch-came)) if came is not None else 0.)
            following[pitch] = cost+own, (best[came][1], step, n)
        best, last = following, start
    path, lead = min(best.values(), key=lambda b: b[0])[1], {}
    while path:
        path, step, n = path
        lead[step] = n
    return lead


def without_slides(group, g):
    """A step's sung notes without the ones that only slide into the next: too short to write, and over when it starts."""
    return [n for n in group if n['end']-n['start'] >= .5*g.step
            or not any(m is not n and m['start'] >= n['end']-.03 and m['end']-m['start'] > n['end']-n['start'] for m in group)]


def sung_melody(voice, g, scale=frozenset(range(12))):
    """The lead singing on the grid, moved by whole octaves to where a right hand plays a tune."""
    if not voice:
        return []
    positions, shifts = arrange.sung_positions(voice, g)
    groups = collections.defaultdict(list)
    for n, step, shift in zip(voice, arrange.sung_steps(voice, positions, g), shifts):
        groups[step].append(dict(n, end_step=round(g.position(n['end'])-shift)))
    groups = {step: without_slides(group, g) for step, group in groups.items()}
    lead = sung_lead(groups) if any('strength' in n for n in voice) else arrange.lead_line(groups)
    def pitch(n):  # What sounds beside the transcribed note is a slide unless it belongs to the key.
        heard = n.get('heard', n['pitch'])
        return heard if heard % 12 in scale else n['pitch']
    picked = [dict(n, step=step, pitch=pitch(n)) for step, n in sorted(lead.items()) if step >= 0]
    melody = [{'step': n['step'], 'steps': max(1, n['end_step']-n['step']), 'pitch': n['pitch'], 'source': 'voice',
               'pitch_confirmed': n.get('pitch_confirmed', False)} for n in picked]
    for m in melody:
        m['end'] = m['step']+m['steps']
    arrange.fix_octaves(melody)
    for m in melody:
        del m['end'], m['pitch_confirmed']
    def outside(shift):
        return sum(max(0, 60-m['pitch']-shift)+max(0, m['pitch']+shift-84) for m in melody)
    octave = min((0, 12, -12, 24), key=lambda s: (outside(s), abs(s)))
    for m in melody:
        m['pitch'] += octave
    return melody


def skyline(events):
    """The top line of an instrumental passage: what sounds above everything still held."""
    line, ringing = [], None
    by_step = collections.defaultdict(list)
    for e in events:
        by_step[e['step']].append(e)
    for step in sorted(by_step):
        top = max(by_step[step], key=lambda e: e['pitch'])
        if ringing and ringing['step']+ringing['steps'] > step and top['pitch'] < ringing['pitch']-2:
            continue
        line.append(top)
        ringing = top
    return line


def chord_tones(chords, g, step):
    name = chords[min(len(chords)-1, step//CHORD_WINDOW)]
    return g.chords.get(name.split('/')[0]) or next(iter(g.chords.values()))


def chord_bass(chords, g, step):
    low = piano_chords.bass_of(chords[min(len(chords)-1, step//CHORD_WINDOW)])
    return chord_tones(chords, g, step)[0] if low is None else low


def left_hand(half, tones, root, bass, accompaniment, top):
    """One half bar of left hand: bass where it was heard, then what the accompaniment plays, else a broken chord."""
    first = half*CHORD_WINDOW
    out = []
    low = {}
    for e in bass:
        low.setdefault(e['step']-e['step'] % 2, e)  # Eighths are enough for a left hand that also fills the harmony.
    for step, e in sorted(low.items()):
        out.append({'step': step, 'pitch': fold_into(e['pitch'], 29, 48), 'role': 'bass', 'source': e['source'], 'steps': 2})
    if first not in low:
        out.append({'step': first, 'pitch': fold_into(36+root, 33, 47), 'role': 'bass', 'source': 'harmony', 'steps': 4})
    taken = {e['step'] for e in out}
    heard = collections.defaultdict(collections.Counter)
    for e in accompaniment:
        if e['pitch'] % 12 in tones:
            heard[e['step']-e['step'] % 2][e['pitch'] % 12] += 1
    ceiling = min(64, top-3)
    for step in sorted(heard):
        if step in taken:
            continue
        pc = heard[step].most_common(1)[0][0]
        pitch = fold_into(48+pc, 48, 59)
        if pitch <= ceiling:
            out.append({'step': step, 'pitch': pitch, 'role': 'accompaniment', 'source': 'accompaniment', 'steps': 2})
    if len(out) < 3:
        base = next(e['pitch'] for e in out if e['role'] == 'bass')
        pattern = [fold_into(48+tones[i], 46, 60) for i in (2, 0, 1)]
        for step, pitch in zip((first+2, first+4, first+6), pattern):
            if step not in {e['step'] for e in out} and pitch > base+2 and pitch <= ceiling:
                out.append({'step': step, 'pitch': pitch, 'role': 'accompaniment', 'source': 'harmony', 'steps': 2})
    # Notes ring to the next one of the hand, and the last to the end of the half bar.
    out.sort(key=lambda e: e['step'])
    for e, after in zip(out, out[1:]+[{'step': first+CHORD_WINDOW}]):
        e['steps'] = max(1, after['step']-e['step'])
    return out


def soloist(events):
    """The line of the instrument that plays a melody rather than chords here (one note at a time, and moving), or []."""
    best = []
    lines = collections.defaultdict(list)
    for e in events:
        lines[e['source']].append(e)
    for line in lines.values():
        attacks = len({e['step'] for e in line})
        if len(line) <= 1.3*attacks and len({e['pitch'] for e in line}) >= 3 and attacks > len({e['step'] for e in best}):
            best = line
    return best


def rests_between(line, bars):
    """Parts of bars with singing in which nobody sings for a beat or more: [(from, to)]."""
    out = []
    sung = {m['step']//16 for m in line}
    edges = [(0, 0)]+[(m['step'], m['step']+m['steps']) for m in line]+[(bars*16, bars*16)]
    for (_, end), (start, _) in zip(edges, edges[1:]):
        while end < start:
            stop = min(start, (end//16+1)*16)
            if end//16 in sung and stop-end >= 4:
                out.append((end, stop))
            end = stop
    return out


def solo_events(notes, piano, g, bars, chords, scale, lead=(), tune=(), fitting=lambda n: True):
    notes = usable(notes)
    voice = sorted(lead or (n for n in notes if n['instrument'] == 'voice'), key=lambda n: n['start'])
    zones = sung_zones(voice)
    found, pedals, report = piano_notes(notes, piano, fitting)
    if not has_piano(notes, found, report):
        found = []
    def sung(n):
        return any(a-.2 <= n['start'] <= b+.2 for a, b in zones)
    bass = [snapped(n, g) for n in notes if arrange.is_bass(n['instrument']) and fitting(n)]
    others = [snapped(n, g) for n in notes if n['instrument'] not in ('drums', 'voice') and not arrange.is_bass(n['instrument'])]
    recorded = [dict(e, sung=sung(e)) for e in together(found, g)]
    melody = sung_melody(voice, g, scale)
    carried = collections.defaultdict(list)  # The tune instruments carry, per bar, where it is known.
    for n in tune:
        e = snapped(n, g)
        carried[e['step']//16].append(e)
    played_bars = collections.Counter(e['step']//16 for e in recorded if not e['sung'])
    sung_bars = {m['step']//16 for m in melody}
    right, left, whole, whole_bars = [], [], [], set()
    bands = [e for e in others if e['pitch'] >= 52 and not is_keyboard(e['source'])]
    led = {}  # Bars of an interlude in which another instrument has the tune.
    bar = 0
    while bar < bars:
        stop = bar+1
        while bar not in sung_bars and stop < bars and stop not in sung_bars:
            stop += 1
        if bar not in sung_bars:
            solo = soloist([e for e in bands if bar*16 <= e['step'] < stop*16])
            played = {e['step'] for e in recorded if bar*16 <= e['step'] < stop*16}
            if len({e['step'] for e in solo}) > max(3*(stop-bar), len(played)):
                led.update({b: [e for e in solo if e['step']//16 == b] for b in range(bar, stop)})
        bar = stop
    alone = piano_alone(recorded, others+bass, [bar for bar in range(bars) if bar not in sung_bars])
    entries = {}  # The bar in which the singer joins such a passage -> the first sung step.
    for bar in sorted(sung_bars):
        first = min(m['step'] for m in melody if m['step']//16 == bar)
        if bar-1 in alone and first % 16 >= CHORD_WINDOW and not any(e['step']//16 == bar and not is_keyboard(e['source']) for e in others+bass):
            entries[bar] = first
    for bar in range(bars):
        here = [e for e in recorded if e['step']//16 == bar]
        if bar in entries:
            # The piano goes on to the end of the bar, under the upbeat.
            low = min(m['pitch'] for m in melody if m['step']//16 == bar)
            whole.extend(e for e in here if e['step'] < entries[bar] or e['pitch'] < low)
            whole_bars.add(bar)
            continue
        if bar in sung_bars:
            continue
        if bar in led:
            # The piano's own top line only where the soloist pauses for a beat.
            top = skyline(led[bar])
            at = [e['step'] for e in top]
            top += [e for e in skyline([e for e in here if e['pitch'] >= 55])
                     if min((s for s in at if s >= e['step']), default=(bar+1)*16)-max((s for s in at if s <= e['step']), default=bar*16-4) >= 4
                     and not any(t['step'] <= e['step'] < t['step']+t['steps'] for t in top)]
            right.extend(dict(e, role='melody', hand='R', pitch=fold_into(e['pitch'], 55, 91)) for e in top)
            continue
        if bar in alone or played_bars[bar] >= 6:
            # The pianist has the stage: keep what is played.
            whole.extend(here)
            whole_bars.add(bar)
            continue
        lead = carried[bar] or skyline([e for e in others if e['step']//16 == bar and e['pitch'] >= 55] or [e for e in here if e['pitch'] >= 55])
        right.extend(dict(e, role='melody', hand='R', pitch=fold_into(e['pitch'], 55, 91)) for e in lead)
    right.extend(dict(m, role='melody', hand='R') for m in melody)
    filled = 0
    for first, stop in rests_between(melody, bars):
        # While the singer rests, what answers is part of the tune; a chord struck again is not.
        def line_of(events):
            return skyline([e for e in events if first <= e['step'] < stop and e['pitch'] >= 52])
        options = [line_of(recorded or [e for e in others if is_keyboard(e['source'])]), line_of(soloist([e for e in bands if first <= e['step'] < stop]))]
        own = [e for e in carried[first//16] if first <= e['step'] < stop and e['pitch'] >= 52]
        answer = own if len({e['pitch'] for e in own}) >= 3 else max(options, key=lambda line: len({e['pitch'] for e in line}))
        if len({e['pitch'] for e in answer}) < 3:
            continue
        filled += len(answer)
        right.extend(dict(e, role='melody', hand='R', pitch=fold_into(e['pitch'], 55, 91), steps=min(e['steps'], stop-e['step'])) for e in answer)
    right.sort(key=lambda e: e['step'])
    line = []
    for e in right:  # One note at a time, and nothing under a bar that keeps the recorded piano.
        upbeat = e['step']//16 in entries and e['step'] >= entries[e['step']//16]
        if e['step'] < 0 or (e['step']//16 in whole_bars and not upbeat) or (line and line[-1]['step'] == e['step']):
            continue
        line.append(e)
    for a, b in zip(line, line[1:]):
        a['steps'] = max(1, min(a['steps'], b['step']-a['step']))
    for e in line:  # A long last note must not run into a bar where the recorded piano takes over.
        bar_end = (e['step']//16+1)*16
        if bar_end//16 in whole_bars and bar_end//16 not in entries:
            e['steps'] = max(1, min(e['steps'], bar_end-e['step']))
    if len(line)+len(whole) < 16:
        raise PianoError('没有识别到足够的旋律音，无法改编成钢琴独奏。')
    low = sorted(bass or [snapped(n, g) for n in notes if arrange.low_root(n)], key=lambda e: e['step'])
    half_bass, half_acc = collections.defaultdict(list), collections.defaultdict(list)
    for e in low:
        half_bass[e['step']//CHORD_WINDOW].append(e)
    for e in (recorded or others):
        half_acc[e['step']//CHORD_WINDOW].append(e)
    tops = collections.defaultdict(list)
    for e in line:
        for half in range(e['step']//CHORD_WINDOW, (e['step']+e['steps']-1)//CHORD_WINDOW+1):
            tops[half].append(e['pitch'])
    for half in range(bars*2):
        if half//2 in whole_bars or not (tops[half] or half_bass[half] or half_acc[half]):
            continue
        left.extend(dict(e, hand='L') for e in left_hand(half, chord_tones(chords, g, half*CHORD_WINDOW), chord_bass(chords, g, half*CHORD_WINDOW),
                                                         half_bass[half], half_acc[half], min(tops[half], default=76)))
    inner = []
    heard = collections.defaultdict(set)
    for e in (recorded+others):
        heard[e['step']//4].add(e['pitch'] % 12)
    for e in line:
        if e['step'] % 4 or e['steps'] < 2 or e['step']//16 in whole_bars:
            continue
        tones = chord_tones(chords, g, e['step'])
        options = [p for p in range(e['pitch']-3, e['pitch']-10, -1) if p % 12 in tones and p >= 57]
        options.sort(key=lambda p: (p % 12 not in heard[e['step']//4], e['pitch']-p))
        limit = 2 if e['step'] % 16 == 0 and e['steps'] >= 4 else 1
        inner.extend({'step': e['step'], 'steps': e['steps'], 'pitch': p, 'role': 'inner', 'hand': 'R', 'source': 'harmony'} for p in options[:limit])
    events = line+inner+left
    for e in split_hands(levelled(whole)):
        events.append(dict(e, role='melody' if e['hand'] == 'R' else 'accompaniment'))
    # The sustain pedal follows the harmony where the recording's own pedalling is not used.
    spans = []
    for half in range(bars*2):
        if half and half % 2 and chords[half] == chords[half-1] and spans and half//2 not in whole_bars:
            spans[-1]['steps'] += CHORD_WINDOW
        elif half//2 not in whole_bars:
            spans.append({'step': half*CHORD_WINDOW, 'steps': CHORD_WINDOW})
    own = [{'step': a, 'steps': b-a} for a, b in ((g.to_step(p['start']), g.to_step(p['end'])) for p in pedals) if b > a]
    spans += kept_pedals(own, whole_bars, found, chords, g)
    report = dict(report, sung_notes=len(melody), recorded_bars=len(whole_bars), answers=filled)
    return events, sorted((s for s in spans if s['steps'] > 0), key=lambda s: s['step']), report


# ---- Hands.

PRIORITY = {'melody': 0, 'bass': 1, 'inner': 2, 'accompaniment': 3}


def fits(pitches):
    return len(pitches) <= MAX_FINGERS and (not pitches or max(pitches)-min(pitches) <= MAX_SPAN)


def reduce_attacks(events):
    """Every attack fits its hand: a note that does not goes to the other hand when that one has room, else it is left out."""
    attacks = collections.defaultdict(list)
    for e in events:
        attacks[e['step']].append(e)
    kept, moved, removed = [], 0, 0
    for step in sorted(attacks):
        hands = {'L': [], 'R': []}
        for e in sorted(attacks[step], key=lambda e: (PRIORITY[e['role']], -(e.get('velocity') or 0))):
            if any(e['pitch'] == other['pitch'] for hand in hands.values() for other in hand):
                removed += 1
                continue
            for hand in (e['hand'], 'L' if e['hand'] == 'R' else 'R'):
                pitches = [x['pitch'] for x in hands[hand]]
                crossed = (hands['R'] and hand == 'L' and e['pitch'] >= min(x['pitch'] for x in hands['R'])) or \
                          (hands['L'] and hand == 'R' and e['pitch'] <= max(x['pitch'] for x in hands['L']))
                if fits(pitches+[e['pitch']]) and not crossed:
                    moved += hand != e['hand']
                    hands[hand].append(dict(e, hand=hand))
                    break
            else:
                removed += 1
        kept.extend(hands['L']+hands['R'])
    return kept, moved, removed


def release(events):
    """Shorten held notes so that what a hand holds and strikes together always fits it, and no key is struck while down."""
    events = sorted(events, key=lambda e: (e['step'], e['pitch']))
    starts = collections.defaultdict(list)
    for e in events:
        starts[e['pitch']].append(e['step'])
    for e in events:
        later = [s for s in starts[e['pitch']] if s > e['step']]
        if later:
            e['steps'] = min(e['steps'], later[0]-e['step'])
    for hand in 'LR':
        held = []
        attacks = collections.defaultdict(list)
        for e in events:
            if e['hand'] == hand:
                attacks[e['step']].append(e)
        for step in sorted(attacks):
            held = [e for e in held if e['step']+e['steps'] > step]
            struck = [e['pitch'] for e in attacks[step]]
            # Farthest from the new notes goes first; the pedal carries its sound on.
            while held and not fits(struck+[e['pitch'] for e in held]):
                far = max(held, key=lambda e: (max(abs(e['pitch']-p) for p in struck), PRIORITY[e['role']]))
                far['steps'] = max(1, step-far['step'])
                held.remove(far)
            held.extend(attacks[step])
    return events


def too_far(events, g):
    """Attacks a hand cannot reach in time: [(step, hand, the event group)]."""
    out = []
    for hand in 'LR':
        attacks = collections.defaultdict(list)
        for e in events:
            if e['hand'] == hand:
                attacks[e['step']].append(e)
        steps = sorted(attacks)
        for a, b in zip(steps, steps[1:]):
            before, after = (sorted(e['pitch'] for e in attacks[s]) for s in (a, b))
            centre = abs((before[0]+before[-1])/2-(after[0]+after[-1])/2)
            if centre > JUMP and g.time_of(b)-g.time_of(a) < JUMP_SECONDS:
                out.append((b, hand, attacks[a], attacks[b]))
    return out


def ease_jumps(events, g):
    removed = 0
    while True:
        problems = too_far(events, g)
        if not problems:
            return events, removed
        _, _, before, after = problems[0]
        weaker = min((before, after), key=lambda group: (-min(PRIORITY[e['role']] for e in group), sum(e['steps'] for e in group)))
        gone = {id(e) for e in weaker}
        events = [e for e in events if id(e) not in gone]
        removed += len(weaker)


def check(score):
    """Independent playability check of a finished score: [[kind, step, hand], ...]."""
    problems = []
    for hand in 'LR':
        notes = sorted((n for n in score['notes'] if n['hand'] == hand), key=lambda n: n['step'])
        held = []
        for step in sorted({n['step'] for n in notes}):
            held = [n for n in held if n['step']+n['steps'] > step]
            struck = [n for n in notes if n['step'] == step]
            pitches = [n['pitch'] for n in held+struck]
            if len(pitches) > MAX_FINGERS:
                problems.append(['fingers', step, hand])
            if max(pitches)-min(pitches) > MAX_SPAN:
                problems.append(['span', step, hand])
            held.extend(struck)
    down = {}
    for n in sorted(score['notes'], key=lambda n: n['step']):
        if down.get(n['pitch'], 0) > n['step']:
            problems.append(['overlap', n['step'], n['hand']])
        down[n['pitch']] = n['step']+n['steps']
    g = arrange.Grid(score['bpm'], score['t0'], {}, '', tuple(score.get('beats', ())))
    problems.extend(['jump', step, hand] for step, hand, _, _ in too_far(score['notes'], g))
    return problems


def difficulty(score):
    seconds = max(1., score['bars']*16*score['step_seconds'])
    attacks = len({(n['step'], n['hand']) for n in score['notes']})/seconds
    thick = sum(1 for n in score['notes'])/max(1, len({(n['step'], n['hand']) for n in score['notes']}))
    level = 1+(attacks > 2.5)+(attacks > 4.5)+(attacks > 7)+(thick > 1.7)
    return int(min(5, level))


def report_for(score, problems, extra=None):
    by_hand = collections.defaultdict(list)
    for n in score['notes']:
        by_hand[n['hand']].append(n)
    def widest(hand):
        groups = collections.defaultdict(list)
        for n in by_hand[hand]:
            groups[n['step']].append(n['pitch'])
        return max((max(p)-min(p) for p in groups.values()), default=0), max((len(p) for p in groups.values()), default=0)
    return dict({'problems': problems, 'notes': len(score['notes']), 'right': len(by_hand['R']), 'left': len(by_hand['L']),
                 'max_span': max(widest('L')[0], widest('R')[0]), 'max_fingers': max(widest('L')[1], widest('R')[1]),
                 'lowest': min((n['pitch'] for n in score['notes']), default=0), 'highest': max((n['pitch'] for n in score['notes']), default=0)},
                **(extra or {}))


def key_scale(analysis):
    return {(analysis['key']['major_tonic']+i) % 12 for i in NATURAL}


def make(mode, notes, piano, analysis, title, lead=(), tune=(), harmony=()):
    """(score, report) for one mode, or PianoError when the song cannot be played that way.

    lead: the singer's tune as piano_lead.py measured it; without it the tune is picked from the transcribed voices.
    tune: what instruments carry of it, and harmony: [[seconds, chord]], as SheetSage2-Refined heard them."""
    g = grid_of(analysis)
    clean = usable(notes)
    last = max([g.to_step(n['start']) for n in clean if n['instrument'] != 'drums'], default=0)
    bars = last//16+1
    chords = arrange.estimate_chords([n for n in notes if n['end'] > n['start']], bars, g)
    scale, fitting = key_scale(analysis), lambda n: True
    if harmony:
        chords, tones = piano_chords.harmony(harmony, bars, g, analysis['key'], chords)
        g.chords = {**g.chords, **tones}

        def fitting(n):
            step, name = max(0, g.to_step(n['start'])), n['pitch'] % 12
            return name in scale or name in chord_tones(chords, g, step) or name == chord_bass(chords, g, step)
    if mode == 'original':
        events, pedals, source = original_events(clean, piano, g, bars, chords, fitting)
    elif mode == 'solo':
        events, pedals, source = solo_events(clean, piano, g, bars, chords, scale, lead, usable(tune), fitting)
    else:
        raise PianoError('没有这种钢琴谱。')
    events = [dict(e) for e in events if 0 <= e['step'] < bars*16 and LOWEST <= e['pitch'] <= HIGHEST]
    events, moved, removed = reduce_attacks(events)
    events, jumps = ease_jumps(events, g)
    events = release(events)
    for e in events:
        # The grid works on numpy arrays when the beats follow the recording; scores are plain numbers.
        e['step'], e['pitch'] = int(e['step']), int(e['pitch'])
        e['steps'] = int(min(e['steps'], bars*16-e['step'], 64))
        e['velocity'] = int(e.get('velocity') or VELOCITY[e['role']])
    pedals = [{'step': int(p['step']), 'steps': int(min(p['steps'], bars*16-p['step']))} for p in pedals if p['step'] < bars*16]
    key = analysis['key']
    score = {'format': FORMAT, 'mode': mode, 'title': title, 'key': key['name'], 'bpm': float(analysis['bpm']), 'step_seconds': float(g.step),
             't0': float(analysis['t0']), 'bars': int(bars), 'fifths': fifths(key), 'spelling': key['spelling'], 'chords': chords, 'pedals': pedals,
             'notes': [{k: e.get(k) for k in NOTE_FIELDS} for e in sorted(events, key=lambda e: (e['step'], e['hand'], e['pitch']))]}
    if g.beats:
        score['beats'] = [float(b) for b in g.beats[:bars*4+1]]
    score['level'] = difficulty(score)
    return score, report_for(score, check(score), {'moved': moved, 'removed': removed+jumps, 'source': source})


# ---- Notation shared by the exports.

LETTERS = 'CDEFGAB'
NATURAL = (0, 2, 4, 5, 7, 9, 11)


def fifths(key):
    """Sharps (+) or flats (-) in the key signature, from the major tonic's pitch class."""
    sharps = key['major_tonic']*7 % 12
    return sharps-12 if sharps > 6 or (sharps == 6 and key['spelling'] == 'flat') else sharps


def speller(count):
    """pitch -> (letter, alteration, octave): scale notes as the key signature writes them, others with its accidentals."""
    altered = [0]*7
    order = [3, 0, 4, 1, 5, 2, 6] if count > 0 else [6, 2, 5, 1, 4, 0, 3]
    for i in order[:abs(count)]:
        altered[i] += 1 if count > 0 else -1
    names = {}
    for i, base in enumerate(NATURAL):
        names[(base+altered[i]) % 12] = (i, altered[i])
    for i, base in enumerate(NATURAL):
        names.setdefault(base, (i, 0))
    for i, base in enumerate(NATURAL):
        names.setdefault((base+(1 if count >= 0 else -1)) % 12, (i, 1 if count >= 0 else -1))
    def spell(pitch):
        letter, alter = names[pitch % 12]
        return LETTERS[letter], alter, (pitch-NATURAL[letter]-alter)//12-1
    return spell


def split_length(position, length):
    """Note values for a span; anything shorter than a beat stays inside its beat, so every beat can be seen."""
    values = []
    while length > 0:
        steps = next(v for v in (16, 12, 8, 6, 4, 3, 2, 1) if v <= length and (position % 4 == 0 if v >= 4 else position % 4+v <= 4))
        values.append(steps)
        position += steps
        length -= steps
    return values


def measures(score, hand):
    """One voice per hand: per bar [(start in bar, length, sorted pitches, tied onward)], rests with no pitches.

    An attack lasts to the next one of the hand at most; a gap under an eighth is closed instead of written as a rest.
    """
    total = score['bars']*16
    groups = collections.defaultdict(list)
    for n in score['notes']:
        if n['hand'] == hand:
            groups[n['step']].append(n)
    steps = sorted(groups)
    spans, at = [], 0
    for step, after in zip(steps, steps[1:]+[total]):
        if step > at:
            spans.append((at, step, ()))
        end = min(after, step+max(n['steps'] for n in groups[step]))
        if after-end < 2:
            end = after
        spans.append((step, end, tuple(sorted({n['pitch'] for n in groups[step]}))))
        at = end
    if at < total:
        spans.append((at, total, ()))
    bars = [[] for _ in range(score['bars'])]
    for start, end, pitches in spans:
        while start < end:
            bar = start//16
            stop = min(end, (bar+1)*16)
            for steps_here in split_length(start-bar*16, stop-start):
                bars[bar].append((start-bar*16, steps_here, pitches, bool(pitches) and start+steps_here < end))
                start += steps_here
    return bars
