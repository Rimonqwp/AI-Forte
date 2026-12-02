"""Whether a finished piano score flows: where its sound tears, what is struck to pieces, what drowns. Pure computation.

Finds what could be wrong and mends what is asked for. Nothing is added or removed: a mended score has the notes it had,
at the same pitches, and the tune where it was. What the recording proves wrong is always mended ('certain'); the rest
is offered to the arranging model (piano_smooth.py), which hears no audio but sees the bars around it.

  gap      all sound stops although the recording goes on       -> the pedal holds it to the next attack
  scatter  one chord spread over neighbouring sixteenths        -> struck together on the stronger one
  faint    a note of the tune far softer than those around it   -> brought up to them
"""
import bisect
import collections

from .piano_arrange import VELOCITY, check, is_keyboard, report_for, sounding
from .piano_levels import BAR, HALF, grid_of, line_of

GAP = .1                 # Seconds without any sound that are heard as a tear.
SUNK = -14.              # dB the recording must fall for its own silence to count as one.
STOPPED = -9.            # dB it must fall for a sudden stop not to be made up.
SPREAD, ROLLED = .35, .33  # Seconds one chord may be spread over, and over which four notes are certainly one.
FAINT, LOST = .62, .42   # Of the tune around it: softer than it should be, and lost.
PEDALLED = .5            # Of a half bar: it has its pedal.
LIFT = (-12, 24)         # Most a passage may be turned down or up.
MOST = 60                # Offered to the model.


class Recording:
    """How loud the recording is, every 20 ms."""
    HOP = .02

    def __init__(self, path, others=()):
        """others: the notes of everything but the piano."""
        import numpy as np
        import soundfile as sf
        wave, rate = sf.read(path, dtype='float32', always_2d=True)
        size = int(rate*self.HOP)
        wave = wave.mean(1)[:len(wave)//size*size].reshape(-1, size)
        self.levels = 10*np.log10(np.mean(wave**2, axis=1)+1e-9)

        self.company = sounding([n for n in others if n['instrument'] != 'drums' and not is_keyboard(n['instrument'])])

    def fall(self, start, end, before=.4):
        """dB between what sounds up to a time and what is left of it at the end, or None outside the recording."""
        import numpy as np
        a, b, c = (int(t/self.HOP) for t in (start-before, start, end))
        if a < 0 or c <= b or c > len(self.levels):
            return None
        return float(np.percentile(self.levels[b:c], 70)-np.median(self.levels[a:b]))

    def stops(self, start, end):
        """Whether the recording falls silent there itself."""
        inside = .2*(end-start)
        fall = self.fall(start+inside, end-inside, 1.)
        return fall is None or fall <= STOPPED


def sounding_ends(score):
    """The step at which each note is damped: the pedal carries it on, until the key is struck again (as the player does)."""
    pedals = sorted(score['pedals'], key=lambda p: p['step'])
    starts, strikes, out = [p['step'] for p in pedals], collections.defaultdict(list), []
    for n in score['notes']:
        strikes[n['pitch']].append(n['step'])
    for steps in strikes.values():
        steps.sort()
    for n in score['notes']:
        end = n['step']+n['steps']
        # Pedals seldom overlap; a few back are enough to find the one that is down.
        at = bisect.bisect_left(starts, end)
        down = next((p for p in pedals[max(0, at-4):at] if p['step']+p['steps'] > end), None)
        if down:
            end = down['step']+down['steps']
        steps = strikes[n['pitch']]
        again = bisect.bisect_right(steps, n['step'])
        if again < len(steps):
            end = min(end, max(steps[again], n['step']+1))
        out.append(end)
    return out


def gaps(score):
    """[(step the sound stops, next attack, last attack before)] wherever everything is silent in between."""
    spans = sorted((n['step'], end) for n, end in zip(score['notes'], sounding_ends(score)))
    out, until, last = [], None, None
    for step, end in spans:
        if until is not None and step > until:
            out.append((until, step, last))
        until, last = max(until or 0, end), step
    return out


def scattered(score):
    """[[notes to move], the step they belong on] of chords spread over neighbouring steps."""
    g = grid_of(score)
    by_step = collections.defaultdict(list)
    for n in score['notes']:
        by_step[n['step']].append(n)
    out, taken = [], set()
    for step in sorted(by_step):
        run = [step]
        while run[-1]+1 in by_step and len(run) < 3:
            run.append(run[-1]+1)
        notes = [n for s in run for n in by_step[s]]
        if len(run) < 2 or len(notes) < 3 or taken & set(run) or g.time_of(run[-1])-g.time_of(run[0]) > SPREAD:
            continue
        # A scale or a figure goes on; a chord is held from its first note to well past its last.
        if any(n['step']+n['steps'] < run[-1]+3 for n in notes) or run[-1]+1 in by_step or run[0]-1 in by_step:
            continue
        lows = [min(n['pitch'] for n in by_step[s]) for s in run]
        if lows != sorted(lows) or len({n['pitch'] for n in notes}) < len(notes):
            continue
        home = max(run, key=lambda s: next(k for k in (16, 8, 4, 2, 1) if s % k == 0))
        moving = [n for n in notes if n['step'] != home]
        # The tune stays where it is: what moves lies under a note of the chord that does not.
        if home % 4 or max(n['pitch'] for n in moving) > max(n['pitch'] for n in by_step[home]):
            continue
        out.append((moving, home))
        taken |= set(run)
    return out


def faint(score):
    """[(a note of the tune, the velocity around it)]."""
    line = line_of(score)
    loud = [n['velocity'] or VELOCITY['melody'] for n in line]
    out = []
    for i, n in enumerate(line):
        near = [v for j, v in enumerate(loud) if j != i and abs(j-i) <= 3 and abs(line[j]['step']-n['step']) <= 2*BAR]
        if len(near) >= 3:
            around = sorted(near)[len(near)//2]
            if loud[i] < FAINT*around:
                out.append((n, around))
    return out


def find(score, recording=None):
    """What may not flow, in the order of the song: [{id, kind, step, certain, detail, ...}]."""
    g, out = grid_of(score), []
    for stop, again, last in gaps(score):
        seconds = g.time_of(again)-g.time_of(stop)
        fall = recording.fall(g.time_of(stop), g.time_of(again)) if recording else None
        if seconds < GAP or last+BAR <= stop or (fall is not None and fall <= SUNK):
            continue
        # The piano of a band rests while the others play on; alone, or standing for all of them, it does not.
        if score['mode'] == 'original' and (fall is None or recording.company(g.time_of(stop)) or recording.company(g.time_of(again))):
            continue
        out.append({'kind': 'gap', 'step': last, 'until': min(again, last+BAR), 'certain': fall is not None,
                    'detail': f'静默 {seconds:.2f} 秒'+('，录音里声音没有断' if fall is not None else '')})
    for moving, home in scattered(score):
        notes = sorted(moving, key=lambda n: (n['step'], n['pitch']))
        steps = [n['step'] for n in moving]+[home]
        whole = len(moving)+sum(n['step'] == home for n in score['notes']) >= 4 and g.time_of(max(steps))-g.time_of(min(steps)) <= ROLLED
        out.append({'kind': 'scatter', 'step': home, 'notes': [[n['step'], n['pitch'], n['hand']] for n in notes], 'certain': whole,
                    'detail': f"{len(notes)} 个音散在相邻的十六分音符上"})
    for n, around in faint(score):
        velocity = n['velocity'] or VELOCITY['melody']
        out.append({'kind': 'faint', 'step': n['step'], 'note': [n['step'], n['pitch'], n['hand']], 'velocity': round(.85*around),
                    'certain': velocity < LOST*around, 'detail': f'力度 {velocity}，前后约 {around}'})
    out.sort(key=lambda c: (c['step'], c['kind']))
    return [dict(c, id=i) for i, c in enumerate(out)]


def pedalled(score):
    """Per half bar, how much of it the pedal is down."""
    share = [0]*(score['bars']*2)
    for half in range(len(share)):
        down = set()
        for p in score['pedals']:
            down.update(range(max(p['step'], half*HALF), min(p['step']+p['steps'], (half+1)*HALF)))
        share[half] = len(down)/HALF
    return share


def described(score, loud=()):
    """What the model is told of each bar."""
    ends, share, silent = sounding_ends(score), pedalled(score), collections.defaultdict(int)
    for stop, again, _ in gaps(score):
        for step in range(stop, again):
            silent[step//BAR] += 1
    notes = collections.defaultdict(list)
    sounding = collections.Counter()
    for n, end in zip(score['notes'], ends):
        notes[n['step']//BAR].append(n)
        for bar in range(n['step']//BAR, (end-1)//BAR+1):
            sounding[bar] += min(end, (bar+1)*BAR)-max(n['step'], bar*BAR)
    tune = collections.defaultdict(list)
    for n in line_of(score):
        tune[n['step']//BAR].append(n['velocity'] or VELOCITY['melody'])
    out = []
    for bar in range(score['bars']):
        here = notes[bar]
        item = {'bar': bar+1, 'chords': score['chords'][bar*2:bar*2+2], 'attacks': len({n['step'] for n in here}),
                'ringing': round(sounding[bar]/BAR, 1), 'pedal': [round(100*x) for x in share[bar*2:bar*2+2]]}
        if here:
            item['played'] = [middle(n['velocity'] or VELOCITY[n['role']] for n in here)]+([middle(tune[bar])] if tune[bar] else [])
        if silent[bar]:
            item['silent'] = silent[bar]
        if loud:
            item['loud'] = loud[bar]
        out.append(item)
    return out


def middle(values):
    values = sorted(values)
    return values[len(values)//2]


def joined(spans):
    out = []
    for p in sorted(spans, key=lambda p: p['step']):
        if out and p['step'] < out[-1]['step']+out[-1]['steps']:
            out[-1]['steps'] = max(out[-1]['steps'], p['step']+p['steps']-out[-1]['step'])
        else:
            out.append({'step': p['step'], 'steps': p['steps']})
    return out


def pedal_over(score, first, last):
    """The pedals with one per harmony in the half bars, of these bars, that have none to speak of. (pedals, half bars filled)"""
    share, struck = pedalled(score), {n['step']//HALF for n in score['notes']}
    filled = [half for half in range(first*2, (last+1)*2) if share[half] < PEDALLED and half in struck]
    kept = []
    for p in score['pedals']:
        # What little there was makes way, so the pedal changes with the harmony only.
        a, b = p['step'], p['step']+p['steps']
        for half in range(a//HALF, (b-1)//HALF+1):
            x, y = max(a, half*HALF), min(b, (half+1)*HALF)
            if half in filled:
                continue
            if kept and kept[-1]['step']+kept[-1]['steps'] == x and x != a:
                kept[-1]['steps'] = y-kept[-1]['step']
            else:
                kept.append({'step': x, 'steps': y-x})
    new = []
    for half in filled:
        if half % 2 and half-1 in filled and score['chords'][half] == score['chords'][half-1]:
            new[-1]['steps'] += HALF
        else:
            new.append({'step': half*HALF, 'steps': HALF})
    return sorted(kept+new, key=lambda p: p['step']), len(filled)


def apply(score, issues, pedal=(), balance=()):
    """(the mended score, how often each was done). issues: of find(); pedal: [[first bar, last bar]] from 0; balance:
    [([first bar, last bar], by how much)]."""
    done = collections.Counter()
    out = dict(score, notes=[dict(n) for n in score['notes']], pedals=[dict(p) for p in score['pedals']])
    at = {(n['step'], n['pitch'], n['hand']): n for n in out['notes']}
    for c in issues:
        if c['kind'] == 'scatter':
            moving = [at[tuple(key)] for key in c['notes'] if tuple(key) in at]
            if len(moving) == len(c['notes']):
                for n in moving:
                    n['steps'], n['step'] = max(1, n['step']+n['steps']-c['step']), c['step']
                done['scatter'] += 1
        elif c['kind'] == 'faint' and tuple(c['note']) in at:
            at[tuple(c['note'])]['velocity'] = max(1, min(120, c['velocity']))
            done['faint'] += 1
    for (first, last), by in balance:
        for n in out['notes']:
            if first <= n['step']//BAR <= last:
                n['velocity'] = max(20, min(112, (n['velocity'] or VELOCITY[n['role']])+by))
        done['balance'] += 1
    for first, last in pedal:
        out['pedals'], filled = pedal_over(out, first, last)
        done['pedal'] += filled
    for c in issues:
        if c['kind'] == 'gap':
            out['pedals'] = joined(out['pedals']+[{'step': c['step'], 'steps': c['until']-c['step']}])
            done['gap'] += 1
    out['notes'].sort(key=lambda n: (n['step'], n['hand'], n['pitch']))
    return out, {kind: count for kind, count in done.items() if count}


def mend(score, recording=None, chosen=None, pedal=(), balance=()):
    """(score, done): what was chosen, and whatever the recording proves wrong, before and after that. A change after
    which the hands could not play is taken back."""
    issues = find(score, recording)
    wanted = [c for c in issues if c['certain'] or (chosen is not None and c['id'] in chosen)]
    playable = len(check(score))
    out, done = apply(score, wanted, pedal, balance)
    if len(check(out)) > playable:
        out, done = apply(score, [c for c in wanted if c['kind'] != 'scatter'], pedal, balance)
    left = [c for c in find(out, recording) if c['certain'] and c['kind'] == 'gap']
    if left:
        out, more = apply(out, left)
        done['gap'] = done.get('gap', 0)+more.get('gap', 0)
    return out, done


def settled(score, report, recording=None):
    """((score, report), how many tears were mended) of a finished level. Its own stops are no tears."""
    stops = [(s['step'], s['step']+s['steps']) for s in (score.get('expression') or {}).get('stops', ())]
    torn = [c for c in find(score, recording) if c['kind'] == 'gap' and c['certain']
            and not any(a < c['until'] and b > c['step'] for a, b in stops)]
    if not torn:
        return (score, report), 0
    out, done = apply(score, torn)
    return (out, dict(report, **report_for(out, check(out)))), done['gap']
