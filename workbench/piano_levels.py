"""Easier and harder versions of a finished piano score, with the expression that makes them pleasant to hear.

Pure computation. A plan (from the arranging model, piano_polish.py, or from rule_plan here) says per section how
loud it is and which accompaniment each level uses, where it swells or fades, and which touches to play: grace
notes, runs into a note, rolled chords, sudden stops, held notes and slowing down. Every touch is a candidate found
here by rules, so no plan can add a wrong note. The tune keeps its pitches at every level, and each level passes the
same playability check as the score it comes from.

A level is a piano-score-v1 with two more fields: 'level_id' and 'expression' (all positions in sixteenth steps):
  dynamics  [{step, mark}]                 hairpins [{step, steps, kind: crescendo | diminuendo}]
  graces    [{step, hand, into, pitches, kind: grace | slide}]   rolls [{step, hand}]
  fermatas  [{step, hand}]                 stops [{step, steps}]  texts [{step, text}]
  stretches [{step, steps, seconds}]       extra time, only when the score is played without the recording
"""
import collections
import math

from . import arrange, piano_chords
from .piano_arrange import (HIGHEST, NOTE_FIELDS, VELOCITY, check, difficulty, ease_jumps, fold_into, reduce_attacks, release,
                            report_for)

LEVELS = {'easy': '简单', 'medium': '中等', 'hard': '困难'}
LEFT = {'easy': ('single', 'block'), 'medium': ('original', 'block', 'broken'), 'hard': ('original', 'broken', 'octave', 'arpeggio')}
RIGHT = {'easy': ('melody',), 'medium': ('melody', 'harmony'), 'hard': ('harmony', 'octaves', 'chords')}
MARKS = ('pp', 'p', 'mp', 'mf', 'f', 'ff')
GAIN = (.58, .7, .84, .98, 1.13, 1.28)
# kind -> (levels that may use it, most candidates offered, fewest bars between two that are played)
TOUCHES = {'grace': (('medium', 'hard'), 40, 1), 'slide': (('medium', 'hard'), 30, 2), 'roll': (('medium', 'hard'), 30, 1),
           'stop': (('easy', 'medium', 'hard'), 24, 3), 'fermata': (('easy', 'medium', 'hard'), 12, 4),
           'ritardando': (('easy', 'medium', 'hard'), 12, 4)}
RUN = {'medium': 3, 'hard': 5}  # Most notes of a run.
GRACE_SECONDS = {'grace': .08, 'slide': .055}
ROLL_SECONDS = .035
BAR = 16
HALF = piano_chords.HALF
NATURAL = (0, 2, 4, 5, 7, 9, 11)
SPELLED = {written: tones for written, tones in piano_chords.KINDS.values()}


def grid_of(score):
    return arrange.Grid(score['bpm'], score['t0'], {}, '', tuple(score.get('beats', ())))


def scale_of(score):
    return {(score['fifths']*7+i) % 12 for i in NATURAL}


def tones_of(name):
    """The chord's pitch classes, its root first. A name this program did not write counts as its plain triad."""
    head = name.partition('/')[0]
    if not head or head[0] not in piano_chords.LETTERS:
        return ()
    signs = len(head[1:])-len(head[1:].lstrip('#b'))
    root = (piano_chords.LETTERS[head[0]]+head[1:1+signs].count('#')-head[1:1+signs].count('b')) % 12
    kind = head[1+signs:]
    flat = kind.endswith('b5') and kind not in SPELLED
    tones = SPELLED.get(kind[:-2] if flat else kind) or ((0, 3, 7) if kind.startswith('m') and not kind.startswith('maj') else (0, 4, 7))
    return tuple((root+(6 if flat and t == 7 else t)) % 12 for t in tones)


def line_of(score):
    """The tune: the right hand's top melody note per step."""
    top = {}
    for n in score['notes']:
        if n['role'] == 'melody' and n['hand'] == 'R' and n['pitch'] > top.get(n['step'], {'pitch': 0})['pitch']:
            top[n['step']] = n
    return [top[step] for step in sorted(top)]


def recorded_bars(score):
    """Bars that keep what the pianist on the recording plays; only the easy level rewrites their left hand."""
    if score['mode'] == 'original':
        return set(range(score['bars']))
    # An arranged bar has a bass of its own; in what is kept as played no note is called one. A silent bar stays silent.
    return set(range(score['bars']))-{n['step']//BAR for n in score['notes'] if n['role'] in ('bass', 'inner')}


def phrases(line):
    """[(index of the first note, index after the last)]: the tune breathes where it rests or holds a note for half a bar."""
    out, first = [], 0
    for i, n in enumerate(line):
        after = line[i+1]['step'] if i+1 < len(line) else None
        if after is None or after-(n['step']+n['steps']) >= 3 or (n['steps'] >= HALF and after-n['step'] >= HALF):
            out.append((first, i+1))
            first = i+1
    return out


def loudness(path, score):
    """How loud the recording is per bar, in decibels under its loudest bar, or [] when it cannot be read."""
    import numpy as np
    import soundfile as sf
    g = grid_of(score)
    with sf.SoundFile(str(path)) as audio:
        rate, total = audio.samplerate, len(audio)
        power = []
        for bar in range(score['bars']):
            a, b = (int(min(total, max(0., g.time_of(step))*rate)) for step in (bar*BAR, (bar+1)*BAR))
            audio.seek(a)
            part = audio.read(max(0, b-a), dtype='float32', always_2d=True)
            power.append(float(np.mean(part**2)) if len(part) else 0.)
    top = max(power, default=0.)
    return [round(max(-40., 10*math.log10(max(p, 1e-12)/top))) for p in power] if top > 0 else []


# ---- Candidates.

def even(found, most):
    """At most so many of them, the strongest of each stretch of the song."""
    if len(found) <= most:
        return found
    last = max(c['step'] for c in found)+1
    best = {}
    for c in found:
        at = c['step']*most//last
        if at not in best or c['weight'] > best[at]['weight']:
            best[at] = c
    return list(best.values())


def between(low, high, scale):
    return [p for p in range(low+1, high) if p % 12 in scale]


def candidates(score, stops=None):
    """Where the score could be played with more expression: [{id, kind, step, levels, ...}] in the order of the song.

    stops: whether the recording falls silent between two times; without it every rest may become a stop."""
    g, scale, line, total = grid_of(score), scale_of(score), line_of(score), score['bars']*BAR
    found = collections.defaultdict(list)
    def seconds(a, b):
        return g.time_of(b)-g.time_of(a)
    for before, n in zip([None]+line, line):
        step, pitch = n['step'], n['pitch']
        gap = step-before['step'] if before else BAR
        if n['steps'] >= 2 and before and gap >= 3 and 4 <= abs(pitch-before['pitch']) <= 14 and seconds(before['step'], step) > .45:
            inside = between(*sorted((pitch, before['pitch'])), scale)
            run = inside if pitch > before['pitch'] else inside[::-1]
            if len(run) >= 2:
                found['slide'].append({'step': step, 'into': pitch, 'pitches': run, 'weight': n['steps']+gap,
                                       'detail': f"从{'低' if pitch > before['pitch'] else '高'}处滑入"})
        if step and step % 4 == 0 and n['steps'] >= 3 and gap >= 2:
            below = max((p for p in (pitch-1, pitch-2) if p % 12 in scale), default=None)
            if below and not (before and before['pitch'] == below):
                found['grace'].append({'step': step, 'into': pitch, 'pitches': [below], 'weight': n['steps']+4*(step % BAR == 0),
                                       'detail': '下方倚音'})
    spans = phrases(line)
    starts = [line[a]['step'] for a, _ in spans]
    struck = collections.defaultdict(set)
    for n in score['notes']:
        struck[n['step']].add(n['hand'])
    for step in sorted({s for s in struck if s % HALF == 0}):
        near = min((abs(step-s) for s in starts), default=BAR)
        if step % BAR == 0 or near <= 2:
            found['roll'].append({'step': step, 'weight': (near <= 2)*8+(step % BAR == 0)*4, 'detail': '和弦琶音奏出'})
    for (_, end), (first, _) in zip(spans, spans[1:]):
        last, after = line[end-1], line[first]['step']
        gap = after-last['step']-last['steps']
        cut = max(last['step']+last['steps'], after-4) if gap >= 2 else after-2 if last['steps'] >= 6 else None
        if cut is not None and after-cut >= 2:
            found['stop'].append({'step': cut, 'steps': after-cut, 'weight': gap+8*(after % BAR == 0)+4*(after % BAR >= 12),
                                  'detail': '乐句之间所有声音突然停住'})
    for i, (_, end) in enumerate(spans):
        n = line[end-1]
        final = i == len(spans)-1
        after = line[end]['step'] if end < len(line) else total
        beat = -(-n['step']//4)*4
        if (n['steps'] >= 6 or final) and beat+4 <= total and after-n['step'] >= 6:
            found['fermata'].append({'step': n['step'], 'beat': beat, 'weight': n['steps']+(100 if final else 0), 'detail': '全曲最后一个旋律音延长' if final else '乐句尾音延长'})
        bar = n['step']//BAR
        if bar and (final or after//BAR > bar):
            found['ritardando'].append({'step': bar*BAR, 'weight': (100 if final else 0)+min(BAR, after-n['step']),
                                        'detail': '结尾渐慢' if final else '乐句收尾渐慢，下一句回原速'})
    # What is kept as played has the pianist's own timing already, and nobody stopped where the recording rings on.
    kept = recorded_bars(score) if score['mode'] != 'original' else set()

    def holds(kind, c):
        if kind == 'stop' and stops and not stops(g.time_of(c['step']), g.time_of(c['step']+c['steps'])):
            return False
        if kind == 'stop' and score['mode'] == 'original':
            return not any(p['step'] < c['step']+c['steps'] and p['step']+p['steps'] > c['step'] for p in score['pedals'])
        return kind not in ('stop', 'fermata', 'ritardando') or c['weight'] >= 100 or c['step']//BAR not in kept
    out = []
    for kind, items in found.items():
        items = [c for c in items if holds(kind, c)]
        levels, most, _ = TOUCHES[kind]
        unique = {c['step']: c for c in items}
        out += [dict(c, kind=kind, levels=list(levels)) for c in even(sorted(unique.values(), key=lambda c: c['step']), most)]
    out.sort(key=lambda c: (c['step'], c['kind']))
    return [dict(c, id=i) for i, c in enumerate(out)]


# ---- The plan when no model makes one.

def rule_sections(score):
    """[(first bar, last bar)]: eight bars at a time, cut where singing begins or ends."""
    line = line_of(score)
    sung = {n['step']//BAR for n in line if n['source'] == 'voice'}
    bars, edges = score['bars'], [0]
    for bar in range(1, bars):
        begins = (bar in sung) != (bar-1 in sung) and bar+1 < bars and ((bar+1 in sung) == (bar in sung))
        if (begins and bar-edges[-1] >= 3) or bar-edges[-1] >= 8:
            edges.append(bar)
    if bars-edges[-1] < 3 and len(edges) > 1:
        edges.pop()
    return [(a, b-1) for a, b in zip(edges, edges[1:]+[bars])]


def rule_plan(score, found, loud=()):
    """A plan from how loud, high and busy each section is."""
    spans = rule_sections(score)
    line = line_of(score)
    def force(a, b):
        if loud:
            return sum(loud[a:b+1])/(b-a+1)
        here = [n for n in line if a <= n['step']//BAR <= b]
        return .3*sum(n['pitch'] for n in here)/max(1, len(here))+2*len(here)/(b-a+1)
    forces = [force(a, b) for a, b in spans]
    low, high = min(forces), max(forces)
    sections = []
    for (a, b), f in zip(spans, forces):
        mark = ('p', 'mp', 'mf', 'f')[min(3, int(4*(f-low)/(high-low)))] if high > low else 'mf'
        strong, soft = mark == 'f', mark in ('p', 'mp')
        sections.append({'bars': [a+1, b+1], 'name': '', 'dynamic': mark, 'note': '',
                         'left': {'easy': 'single' if soft else 'block', 'medium': 'broken' if soft else 'original', 'hard': 'octave' if strong else 'arpeggio'},
                         'right': {'medium': 'melody' if soft else 'harmony', 'hard': 'octaves' if strong else 'harmony'}})
    hairpins = []
    for one, two in zip(sections, sections[1:]):
        change = MARKS.index(two['dynamic'])-MARKS.index(one['dynamic'])
        if change:
            last = one['bars'][1]
            hairpins.append({'bars': [max(one['bars'][0], last-1), last], 'kind': 'crescendo' if change > 0 else 'diminuendo'})
    tail = sections[-1]['bars']
    hairpins.append({'bars': [max(tail[0], tail[1]-2), tail[1]], 'kind': 'diminuendo'})
    edges = [s['bars'][0]-1 for s in sections]
    touches = {level: [] for level in LEVELS}
    for c in found:
        bar = c['step']//BAR
        edge = min(abs(bar-e) for e in edges)
        near = {'stop': c['weight'] >= 8 and any(0 <= e*BAR-c['step'] <= 8 for e in edges[1:]), 'fermata': c['weight'] >= 100, 'ritardando': c['weight'] >= 100,
                'roll': edge == 0 and c['step'] % BAR == 0, 'slide': edge <= 1, 'grace': c['step'] % (4*BAR) == 0}[c['kind']]
        if near:
            for level in c['levels']:
                touches[level].append(c['id'])
    return {'sections': sections, 'hairpins': hairpins, 'touches': touches, 'summary': ''}


# ---- Notes of one level.

def left_pattern(texture, bass, tones, ceiling, quick):
    """One half bar of left hand: [(offset, steps, pitch, role)] under the right hand. quick: sixteenths are too fast."""
    base = fold_into(36+bass, 36, 47)
    above = [p for p in range(base+3, base+20) if p % 12 in tones and p <= ceiling]
    close = [p for p in above if p <= base+12]
    chord = close[-2:] if len(close) > 2 else close
    out = [(0, HALF, base, 'bass')]
    if texture == 'block':
        out += [(0, HALF, p, 'accompaniment') for p in chord]
    elif texture == 'broken' and close:
        steps = [close[len(close)//2], close[-1], close[len(close)//2]]
        out = [(0, 2, base, 'bass')]+[(2+2*i, 2, p, 'accompaniment') for i, p in enumerate(steps)]
    elif texture == 'octave':
        low = base-12 if base-12 >= 24 else base
        out = [(0, 4, low, 'bass')]+([(0, 4, base, 'bass')] if base != low else [])
        out += [(4, 4, p, 'accompaniment') for p in (close[-3:] if len(close) >= 2 else close)]
    elif texture == 'arpeggio' and len(above) >= 2:
        fifth = [p for p in above if p <= base+9][-1:]
        climb = sorted(set(fifth+[p for p in above if p > base+9][:3])) or above[:3]
        wave = ([base]+climb+climb[-2::-1])
        if quick:
            wave = [base, climb[0], climb[-1], climb[len(climb)//2]]
            out = [(2*i, 2, p, 'accompaniment' if i else 'bass') for i, p in enumerate(wave)]
        else:
            wave = (wave+climb*2)[:8]
            out = [(i, 1, p, 'accompaniment' if i else 'bass') for i, p in enumerate(wave)]
    return out


def easy_tune(line):
    """Sung notes stay; an instrument's quick notes between the eighths are left out, so it can be played slowly."""
    kept = []
    for i, n in enumerate(line):
        quick = n['step'] % 2 and n['source'] != 'voice' and kept and n['step']-kept[-1]['step'] < 2
        if not quick:
            kept.append(dict(n))
    for a, b in zip(kept, kept[1:]):
        if b['step']-a['step']-a['steps'] in (1, 2):
            a['steps'] = b['step']-a['step']
    return kept


def right_hand(score, level, texture_at, line, kept_bars):
    """The right hand: the tune, with as much under it as the level and the section ask for."""
    if level == 'easy':
        return [dict(n, hand='R') for n in easy_tune(line)]
    tune, attacks = {n['step']: n for n in line}, sorted(n['step'] for n in line)
    out = [dict(n) for n in line]
    others = collections.defaultdict(list)
    for n in score['notes']:
        if n['hand'] == 'R' and tune.get(n['step']) is not n:
            others[n['step']].append(n)
    for step, notes in others.items():
        kept = step//BAR in kept_bars
        if level == 'hard':
            out += [dict(n) for n in notes] if kept or texture_at(step) == 'harmony' else []
        elif step in tune and (kept or texture_at(step) == 'harmony'):
            near = [n for n in notes if tune[step]['pitch']-n['pitch'] <= 12]
            out += [dict(max(near, key=lambda n: n['pitch']))] if near else []
        elif kept and step % 4 == 0:
            out.append(dict(max(notes, key=lambda n: n['pitch'])))
    if level == 'hard':
        following = dict(zip(attacks, attacks[1:]+[score['bars']*BAR]))
        for n in line:
            step, texture = n['step'], texture_at(n['step'])
            # Fuller only where the hand has an eighth to get there, and where the recorded piano leaves it room.
            if texture == 'harmony' or step % 2 or following[step]-step < 2 or n['steps'] < 2 or (step//BAR in kept_bars and len(others[step]) > 1):
                continue
            low = n['pitch']-12
            tones = tones_of(score['chords'][min(len(score['chords'])-1, step//HALF)])
            inner = [p for p in range(n['pitch']-3, low, -1) if p % 12 in tones and p >= 55]
            added = ([low] if low >= 52 else [])
            if texture == 'chords' and (step % 4 == 0 or n['steps'] >= 4):
                added = inner[:2]+added if step % HALF == 0 else inner[:1]+added
            elif not added:
                added = inner[:1]
            elif step % HALF == 0:
                added = inner[:1]+added
            out += [dict(n, pitch=p, role='inner', source='harmony', velocity=None) for p in added]
    return out


def left_hand(score, level, texture_at, right, kept_bars, rolled=frozenset()):
    """(notes, half bars with a new left hand). rolled: steps at which a chord is rolled, so it is written as one."""
    g, own = grid_of(score), collections.defaultdict(list)
    for n in score['notes']:
        if n['hand'] == 'L':
            own[n['step']//HALF].append(n)
    floor = {}
    for n in right:
        for half in range(n['step']//HALF, (n['step']+n['steps']-1)//HALF+1):
            floor[half] = min(floor.get(half, 127), n['pitch'])
    out, rewritten = [], set()
    for half in range(score['bars']*2):
        texture, bar = texture_at(half*HALF), half//2
        sounding = own[half] or half in floor
        if not sounding or bar in kept_bars and not (own[bar*2] or own[bar*2+1]):
            continue  # Where the pianist's left hand rests it has nothing to simplify.
        if half*HALF in rolled and bar not in kept_bars:
            texture = 'block'
        if level != 'easy' and (bar in kept_bars or texture == 'original'):
            notes = own[half]
            if level == 'medium':
                # One bass note and one above it at a time, on the eighths.
                by_step = collections.defaultdict(list)
                for n in notes:
                    if n['step'] % 2 == 0 or not any(m['step'] == n['step']-1 for m in notes):
                        by_step[n['step']].append(n)
                notes = []
                for group in by_step.values():
                    group = sorted(group, key=lambda n: n['pitch'])
                    notes += [group[0]]+[n for n in group[1:] if n['pitch']-group[0]['pitch'] <= 12][-1:]
            out += [dict(n) for n in notes]
            continue
        rewritten.add(half)
        tones = tones_of(score['chords'][half])
        low = [n for n in own[half] if n['step'] % HALF == 0]
        named = piano_chords.bass_of(score['chords'][half])
        bass = min(low, key=lambda n: n['pitch'])['pitch'] % 12 if low else named if named is not None else tones[0] if tones else None
        if bass is None:
            out += [dict(n) for n in own[half]]
            continue
        quick = (g.time_of((half+1)*HALF)-g.time_of(half*HALF))/HALF < .15
        velocity = {'bass': VELOCITY['bass'], 'accompaniment': VELOCITY['accompaniment']}
        for offset, steps, pitch, role in left_pattern(texture, bass, set(tones) or {bass}, min(64, floor.get(half, 76)-3), quick):
            out.append({'step': half*HALF+offset, 'steps': steps, 'pitch': pitch, 'hand': 'L', 'role': role, 'velocity': velocity[role], 'source': 'harmony'})
    return out, rewritten


def pedalling(score, rewritten):
    """The score's own pedalling, and one pedal per harmony where the left hand is new."""
    out = []
    for p in score['pedals']:
        for half in range(p['step']//HALF, (p['step']+p['steps']-1)//HALF+1):
            a, b = max(p['step'], half*HALF), min(p['step']+p['steps'], (half+1)*HALF)
            if half in rewritten or b <= a:
                continue
            if out and out[-1]['step']+out[-1]['steps'] == a and a != p['step']:
                out[-1]['steps'] = b-out[-1]['step']
            else:
                out.append({'step': a, 'steps': b-a})
    for half in sorted(rewritten):
        out.append({'step': half*HALF, 'steps': HALF})
    out.sort(key=lambda p: p['step'])
    joined = []
    for p in out:
        before = joined[-1] if joined else None
        half = p['step']//HALF
        if (before and p['step'] % BAR == HALF and half in rewritten and before['step']+before['steps'] == p['step']
                and half-1 in rewritten and score['chords'][half] == score['chords'][half-1]):
            before['steps'] += p['steps']
        else:
            joined.append(p)
    return joined


def stopped(events, pedals, cut, until):
    """Nothing sounds from `cut` up to `until`."""
    kept = []
    for e in events:
        if cut <= e['step'] < until:
            continue
        if e['step'] < cut < e['step']+e['steps']:
            e['steps'] = cut-e['step']
        kept.append(e)
    spans = []
    for p in pedals:
        a, b = p['step'], p['step']+p['steps']
        for x, y in ((a, min(b, cut)), (max(a, until), b)):
            if y > x:
                spans.append({'step': x, 'steps': y-x})
    return kept, spans


# ---- Expression.

def dynamics_of(score, plan):
    """(marks, hairpins, loudness index at a step): sections hold their mark, hairpins lead to the next one."""
    marks, total = {}, score['bars']*BAR
    for s in plan['sections']:
        marks[(s['bars'][0]-1)*BAR] = MARKS.index(s['dynamic'])
    hairpins, taken = [], 0
    for h in sorted(plan['hairpins'], key=lambda h: h['bars']):
        a, b = (h['bars'][0]-1)*BAR, h['bars'][1]*BAR
        if a < taken:
            continue
        # A mark inside the hairpin would contradict it.
        for step in [s for s in marks if a < s < b]:
            del marks[step]
        level = marks[max((s for s in marks if s <= a), default=0)] if marks else 3
        way = 1 if h['kind'] == 'crescendo' else -1
        target = marks.get(b)
        if target is None or (target-level)*way <= 0:
            target = min(5, level+way)  # Fading from pp goes below it, without a mark of its own.
            if 0 <= target and b < total and b not in marks:
                marks[b] = target
        if level != target:
            hairpins.append({'step': a, 'steps': b-a, 'kind': h['kind'], 'from': level, 'to': target})
            taken = b
    ordered = sorted(marks)
    def index(step):
        for h in hairpins:
            if h['step'] <= step < h['step']+h['steps']:
                return h['from']+(h['to']-h['from'])*(step-h['step'])/h['steps']
        return marks[max((s for s in ordered if s <= step), default=ordered[0])]
    shown, before = [], None
    for step in ordered:
        if marks[step] != before:
            shown.append({'step': step, 'mark': MARKS[marks[step]]})
        before = marks[step]
    return shown, [{k: h[k] for k in ('step', 'steps', 'kind')} for h in hairpins], index


def gain(index):
    if index < 0:
        return GAIN[0]+.12*index
    low = int(min(len(GAIN)-2, math.floor(index)))
    return GAIN[low]+(GAIN[low+1]-GAIN[low])*(min(len(GAIN)-1., index)-low)


def shaped(events, line, index):
    """Velocities: the section's loudness, the phrase's rise and fall, the bar's weight, and the tune above the rest."""
    arch = {}
    for a, b in phrases(line):
        first, last = line[a]['step'], line[b-1]['step']
        for n in line[a:b]:
            at = (n['step']-first)/(last-first) if last > first else .5
            arch[n['step']] = 1+.07*math.sin(math.pi*at)-(.06 if n is line[b-1] and b-a > 2 else 0)
    for e in events:
        own = e.get('velocity') or VELOCITY[e['role']]
        base = .5*own+.5*VELOCITY[e['role']]
        weight = 3 if e['step'] % BAR == 0 else 1 if e['step'] % HALF == 0 else -3 if e['step'] % 2 else 0
        value = (base+weight)*gain(index(e['step']))*(arch.get(e['step'], 1.) if e['role'] == 'melody' else 1.)
        e['velocity'] = int(min(122, max(18, round(value))))
    top = {e['step']: e['velocity'] for e in events if e['role'] == 'melody'}
    for e in events:
        if e['role'] != 'melody' and e['step'] in top:
            e['velocity'] = max(18, min(e['velocity'], top[e['step']]-8))


def spaced(chosen):
    """The chosen touches without those crowding another of their kind, and one run or grace note per note."""
    kept, last, taken = [], {}, set()
    for c in sorted(chosen, key=lambda c: (c['step'], c['kind'] != 'slide')):
        apart = TOUCHES[c['kind']][2]*BAR
        if c['kind'] in last and c['step']-last[c['kind']] < apart and c.get('weight', 0) < 100:
            continue
        if c['kind'] in ('grace', 'slide'):
            if c['step'] in taken:
                continue
            taken.add(c['step'])
        last[c['kind']] = c['step']
        kept.append(c)
    return kept


def make_level(score, level, plan, found):
    """(score, report) of one level. Deterministic, and playable for any valid plan."""
    g, line, kept_bars, total = grid_of(score), line_of(score), recorded_bars(score), score['bars']*BAR
    chosen = spaced([c for c in found if c['id'] in set(plan['touches'].get(level, ())) and level in c['levels']])
    starts = [(s['bars'][0]-1)*BAR for s in plan['sections']]
    def texture(hand):
        options = (LEFT if hand == 'left' else RIGHT)[level]
        def at(step):
            section = plan['sections'][max((i for i, s in enumerate(starts) if s <= step), default=0)]
            value = (section.get(hand) or {}).get(level)
            return value if value in options else options[0]
        return at
    right = right_hand(score, level, texture('right'), line, kept_bars)
    left, rewritten = left_hand(score, level, texture('left'), right, kept_bars, {c['step'] for c in chosen if c['kind'] == 'roll'})
    pedals = pedalling(score, rewritten)
    events, _, removed = reduce_attacks([e for e in right+left if e['pitch'] <= HIGHEST])
    events, jumps = ease_jumps(events, g)
    events = [dict(e) for e in events]
    stops = [c for c in chosen if c['kind'] == 'stop']
    for c in stops:
        events, pedals = stopped(events, pedals, c['step'], c['step']+c['steps'])
    events = release(events)
    marks, hairpins, index = dynamics_of(score, plan)
    shaped(events, line, index)
    expression = {'dynamics': marks, 'hairpins': hairpins, 'graces': [], 'rolls': [], 'fermatas': [], 'texts': [],
                  'stops': [{'step': c['step'], 'steps': c['steps']} for c in stops], 'stretches': []}
    by_hand = collections.defaultdict(list)
    for e in events:
        by_hand[e['step'], e['hand']].append(e['pitch'])
    def beat(step):
        return g.time_of(step+4)-g.time_of(step)
    played = collections.Counter()
    for c in chosen:
        step, kind = c['step'], c['kind']
        if kind in ('grace', 'slide'):
            if max(by_hand[step, 'R'], default=None) != c['into']:
                continue
            pitches = c['pitches'][-RUN[level]:] if kind == 'slide' else c['pitches']
            expression['graces'].append({'step': step, 'hand': 'R', 'into': c['into'], 'pitches': pitches, 'kind': kind})
        elif kind == 'roll':
            hands = [h for h in 'LR' if len(by_hand[step, h]) >= 3]
            if not hands:
                continue
            expression['rolls'] += [{'step': step, 'hand': h} for h in hands]
        elif kind == 'fermata':
            if not by_hand[step, 'R']:
                continue
            expression['fermatas'].append({'step': step, 'hand': 'R'})
            expression['stretches'].append({'step': c['beat'], 'steps': 4, 'seconds': round((1. if c['weight'] >= 100 else .7)*beat(c['beat']), 3)})
        elif kind == 'ritardando':
            expression['texts'].append({'step': step, 'text': 'rit.'})
            expression['stretches'] += [{'step': step+4*i, 'steps': 4, 'seconds': round(share*beat(step+4*i), 3)} for i, share in enumerate((.04, .08, .13, .2))]
            if step+BAR < total:
                expression['texts'].append({'step': step+BAR, 'text': 'a tempo'})
        elif kind == 'stop':
            # The silence lasts a little longer than written, which is what makes it sudden.
            at = (step+c['steps']-1)//4*4
            expression['stretches'].append({'step': at, 'steps': 4, 'seconds': round(.3*beat(at), 3)})
        played[kind] += 1
    out = {**{k: v for k, v in score.items() if k not in ('notes', 'pedals', 'level')}, 'level_id': level, 'expression': expression, 'pedals': pedals,
           'notes': [{k: e.get(k) for k in NOTE_FIELDS} for e in sorted(events, key=lambda e: (e['step'], e['hand'], e['pitch']))]}
    base = score.get('level') or difficulty(score)
    out['level'] = {'easy': max(1, base-1), 'medium': max(2, base), 'hard': min(5, max(2, base, difficulty(out))+1)}[level]
    return out, report_for(out, check(out), {'moved': 0, 'removed': removed+jumps, 'source': {}, 'touches': dict(played),
                                             'dynamics': len(marks), 'hairpins': len(hairpins)})


# ---- Playing it: where the extra time goes, and the small notes.

def stretch_at(score, step):
    """Extra seconds before a step."""
    extra = 0.
    for s in (score.get('expression') or {}).get('stretches', ()):
        extra += s['seconds']*min(1., max(0., (step-s['step'])/s['steps']))
    return extra


def ornaments(score):
    """(small notes before their note: [{step, hand, pitch, velocity, before, seconds}], {note id: delay of a rolled chord})."""
    expression = score.get('expression') or {}
    at = collections.defaultdict(list)
    for n in score['notes']:
        at[n['step'], n['hand']].append(n)
    small, delays = [], {}
    for grace in expression.get('graces', ()):
        main = next((n for n in at[grace['step'], grace['hand']] if n['pitch'] == grace['into']), None)
        if main is None:
            continue
        unit, count = GRACE_SECONDS[grace['kind']], len(grace['pitches'])
        small += [{'step': grace['step'], 'hand': grace['hand'], 'pitch': p, 'velocity': max(18, round(main['velocity']*(.62+.2*i/count))),
                   'before': (count-i)*unit, 'seconds': unit} for i, p in enumerate(grace['pitches'])]
    for roll in expression.get('rolls', ()):
        for i, n in enumerate(sorted(at[roll['step'], roll['hand']], key=lambda n: n['pitch'])):
            delays[id(n)] = i*ROLL_SECONDS
    return small, delays
