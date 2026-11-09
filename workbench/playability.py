"""Independent playability check: reads only the tab data and the printed tab, never the generator's state.

Thresholds are heuristics for an intermediate player, not a measurement of a real hand.
"""
import itertools
import re

OPEN = {1: 64, 2: 59, 3: 55, 4: 50, 5: 45, 6: 40}
HARMONIC_INTERVAL = {12: 12, 7: 19, 5: 24}
LEGATO = ('hammer', 'pull', 'slide')
MAX_PLUCKS = 4        # p + i m a
MAX_LEGATO_FRETS = 4
MIN_SLIDE_SECONDS = .2
MIN_SAME_FINGER = .10 # seconds between two plucks of one right-hand finger
# (frets moved, seconds needed): a shift of more than `frets` needs at least `seconds`.
SHIFT_LIMITS = ((2, .20), (4, .34), (7, .45), (10, .90))
MARK = {'hammer': 'h', 'pull': 'p', 'harmonic': '*'}


def max_spread(lowest_absolute_fret):
    # Frets narrow up the neck; a 1-4 span is standard, 1-5 only from fifth position.
    return 4 if lowest_absolute_fret >= 5 else 3


def hand_shapes(active, capo):
    """Every legal left-hand fingering of active [(string, fret)]; frets are capo-relative."""
    fretted = sorted(n for n in active if n[1] > 0)
    open_strings = {s for s, f in active if f == 0}
    if not fretted:
        return [{}]
    if len({s for s, _ in active}) != len(active):
        return []
    frets = [f for _, f in fretted]
    if max(frets)-min(frets) > max_spread(min(frets)+capo):
        return []
    shapes = []
    for fingers in itertools.product((1, 2, 3, 4), repeat=len(fretted)):
        ok = True
        for (a, fa), (b, fb), x, y in ((p[0], q[0], p[1], q[1]) for p, q in itertools.combinations(zip(fretted, fingers), 2)):
            if fa == fb:
                if x == y:
                    # One finger on two strings is a barre: nothing between may ring open or sit lower.
                    lo, hi = sorted((a, b))
                    between = {s: f for s, f in fretted if lo < s < hi}
                    if any(lo < s < hi for s in open_strings) or any(f < fa for f in between.values()):
                        ok = False
            else:
                low, high = (x, y) if fa < fb else (y, x)
                gap = abs(fa-fb)
                if high <= low or gap > (high-low)+1:
                    ok = False
            if not ok:
                break
        if ok:
            shapes.append(dict(zip(fretted, fingers)))
    return shapes


def position(shape):
    return min((n[1]-finger+1 for n, finger in shape.items()), default=None)


def shift_needs(frets):
    need = 0.
    for limit, seconds in SHIFT_LIMITS:
        if frets > limit:
            need = seconds
    return need


def needs_hand(e, step):
    # A natural harmonic keeps ringing after the touching finger lifts.
    return e.get('tech') != 'harmonic' or e['step'] == step


def check_left_hand(events, capo, step_seconds):
    """Dynamic programme over attacks: held notes keep their finger, shifts must fit the time available."""
    problems = []
    moments = sorted({e['step'] for e in events})
    states = {(): (0., None, None)}  # shape key -> (cost, position, back pointer)
    history = []
    last_step = None
    for step in moments:
        active = [e for e in events if e['step'] <= step < e['step']+e['steps'] and needs_hand(e, step)]
        notes = [(e['string'], e['fret']) for e in active]
        held = {(e['string'], e['fret']) for e in active if e['step'] < step}
        shapes = hand_shapes(notes, capo)
        if not shapes:
            problems.append(('left_hand_shape', step, f'无法按出 {sorted(notes)}'))
            continue
        dt = (step-last_step)*step_seconds if last_step is not None else 9.
        layer = {}
        for shape in shapes:
            key = tuple(sorted(shape.items()))
            for previous, (cost, pos, _) in states.items():
                before = dict(previous)
                if any(n in before and before[n] != shape[n] for n in held if n in shape):
                    continue
                new_pos = position(shape)
                moved = abs(new_pos-pos) if new_pos is not None and pos is not None else 0
                if dt < shift_needs(moved):
                    continue
                total = cost+moved+.01*sum(n in before for n in shape)
                carried = new_pos if new_pos is not None else pos
                if key not in layer or total < layer[key][0]:
                    layer[key] = (total, carried, previous)
        if not layer:
            problems.append(('left_hand_transition', step, f'来不及换把或换指 {sorted(notes)}'))
            layer = {tuple(sorted(s.items())): (next(iter(states.values()))[0]+50, position(s), None) for s in shapes}
        states = layer
        history.append((step, layer))
        last_step = step
    # Recover the cheapest fingering for the report.
    fingering = {}
    if history:
        key = min(history[-1][1], key=lambda k: history[-1][1][k][0])
        for step, layer in reversed(history):
            if key is None or key not in layer:
                key = min(layer, key=lambda k: layer[k][0])
            fingering[step] = dict(key)
            key = layer[key][2]
    return problems, fingering


def right_hand_options(strings):
    """Every p-i-m-a assignment for strings plucked together (given low string first).

    No crossing; the thumb plays strings 3-6, the fingers strings 1-4.
    """
    options = []
    for fingers in itertools.permutations('pima', len(strings)):
        order = [{'p': 0, 'i': 1, 'm': 2, 'a': 3}[f] for f in fingers]
        if order != sorted(order):
            continue
        if any(f == 'p' and string < 3 for f, string in zip(fingers, strings)):
            continue
        if any(f != 'p' and string > 4 for f, string in zip(fingers, strings)):
            continue
        options.append(tuple(zip(fingers, strings)))
    return options


def check_right_hand(events, step_seconds):
    """Legato targets sound without a pluck, so only plucked notes load the right hand."""
    problems = []
    by_step = {}
    for e in events:
        if e.get('tech') not in LEGATO:
            by_step.setdefault(e['step'], []).append(e)
    states = {(): (0., None)}
    last = None
    for step in sorted(by_step):
        group = sorted(by_step[step], key=lambda e: -e['string'])  # Low string first.
        if len(group) > MAX_PLUCKS:
            problems.append(('too_many_plucks', step, f'同时拨 {len(group)} 个音'))
            continue
        options = right_hand_options([e['string'] for e in group])
        if not options:
            problems.append(('right_hand_assignment', step, f"分配不了 {[e['string'] for e in group]}"))
            continue
        dt = (step-last)*step_seconds if last is not None else 9.
        layer = {}
        for option in options:
            for previous, (cost, _) in states.items():
                repeats = {f for f, _ in option} & {f for f, _ in previous}
                if dt < MIN_SAME_FINGER and repeats:
                    continue
                total = cost+.5*len(repeats-{'p'})*(dt < .25)
                if option not in layer or total < layer[option][0]:
                    layer[option] = (total, previous)
        if not layer:
            problems.append(('right_hand_speed', step, '同一手指来不及重复'))
            layer = {o: (50., None) for o in options}
        states = layer
        last = step
    return problems


def check_techniques(events, capo, step_seconds):
    problems = []
    by_string = {}
    for e in sorted(events, key=lambda x: x['step']):
        by_string.setdefault(e['string'], []).append(e)
    for notes in by_string.values():
        for before, e in zip([None]+notes, notes):
            tech = e.get('tech')
            step = e['step']
            if e.get('vibrato') and e['fret'] == 0:
                problems.append(('technique_vibrato', step, '空弦不能揉弦'))
            if tech == 'harmonic' and e['fret'] not in HARMONIC_INTERVAL:
                problems.append(('technique_harmonic', step, f"{e['fret']} 品没有清晰的自然泛音"))
            if tech == 'harmonic':
                others = [x for x in events if x is not e and x['step'] <= step < x['step']+x['steps']
                          and x['fret'] > 0 and x.get('tech') != 'harmonic']
                if others:
                    problems.append(('technique_harmonic', step, '泛音时左手还按着别的音'))
            if tech not in LEGATO:
                continue
            if before is None or before['step']+before['steps'] != step or before.get('tech') == 'harmonic':
                problems.append(('technique_legato', step, f'{tech} 前面没有连着的同弦音'))
                continue
            delta = e['fret']-before['fret']
            legal = {'hammer': 0 < delta <= MAX_LEGATO_FRETS,
                     'pull': -MAX_LEGATO_FRETS <= delta < 0 and before['fret'] > 0,
                     'slide': 0 < abs(delta) <= MAX_LEGATO_FRETS and before['fret'] > 0 and e['fret'] > 0}[tech]
            if not legal:
                problems.append(('technique_legato', step, f"{tech} 从 {before['fret']} 品到 {e['fret']} 品不成立"))
            if tech == 'slide':
                if (step-before['step'])*step_seconds < MIN_SLIDE_SECONDS:
                    problems.append(('technique_slide', step, '滑弦时间太短'))
                if any(x is not e and x is not before and x['step'] <= step < x['step']+x['steps'] and x['fret'] > 0
                       and x.get('tech') != 'harmonic' for x in events):
                    problems.append(('technique_slide', step, '滑弦时左手还按着别的音'))
    return problems


def parse_printed_tab(text):
    """Attacks as printed in the text tab, to prove the page matches the checked data."""
    attacks = set()
    bars = None
    marks = {'h': 'hammer', 'p': 'pull', '/': 'slide', '\\': 'slide', '*': 'harmonic', '': None}
    for line in text.splitlines():
        header = re.match(r'^小节 (\d+)', line)
        if header:
            bars = [int(x) for x in re.findall(r'小节 (\d+)', line)]
        row = re.match(r'^([eBGDAE])\|', line)
        if row and bars:
            string = 'eBGDAE'.index(row[1])+1
            for segment, bar in zip(line[2:].rstrip('|').split('|'), bars):
                for i in range(16):
                    cell = segment[i*3:i*3+3].strip('-')
                    if cell:
                        token = re.fullmatch(r'([hp/\\*]?)(\d+)(~?)', cell)
                        attacks.add(((bar-1)*16+i, string, int(token[2]), marks[token[1]], bool(token[3])))
    return attacks


def sounding_pitch(e, capo):
    if e.get('tech') == 'harmonic':
        return OPEN[e['string']]+capo+HARMONIC_INTERVAL.get(e['fret'], 0)
    return OPEN[e['string']]+capo+e['fret']


def check(data, printed_text):
    capo, events, step_seconds = data['capo'], data['events'], data['step_seconds']
    problems = []
    for e in events:
        if not 0 <= e['fret'] <= 15:
            problems.append(('fret_range', e['step'], f"{e['fret']} 品"))
        if sounding_pitch(e, capo) != e['pitch']:
            problems.append(('pitch_mismatch', e['step'], f"{e['string']} 弦 {e['fret']} 品不是 {e['pitch']}"))
    by_string = {}
    for e in events:
        by_string.setdefault(e['string'], []).append(e)
    for notes in by_string.values():
        notes.sort(key=lambda e: e['step'])
        for a, b in zip(notes, notes[1:]):
            if b['step'] < a['step']+a['steps']:
                problems.append(('string_overlap', b['step'], f"{a['string']} 弦同时响两个音"))
    left, fingering = check_left_hand(events, capo, step_seconds)
    problems += left+check_right_hand(events, step_seconds)+check_techniques(events, capo, step_seconds)
    printed = parse_printed_tab(printed_text)
    expected = {(e['step'], e['string'], e['fret'], e.get('tech'), bool(e.get('vibrato'))) for e in events}
    if printed != expected:
        problems.append(('printed_tab_mismatch', 0, f'谱面与数据差 {len(printed ^ expected)} 处'))
    return problems, fingering


def difficulty(data, fingering):
    """Rough per-bar load: note rate, shifts, simultaneous fretted fingers, techniques."""
    bars = {}
    previous = None
    blank = lambda: {'notes': 0, 'shift': 0, 'max_fingers': 0, 'min_gap': 9., 'techniques': 0}
    for step in sorted(fingering):
        shape = fingering[step]
        info = bars.setdefault(step//16+1, blank())
        info['max_fingers'] = max(info['max_fingers'], len(set(shape.values())))
        pos = min((n[1]-f+1 for n, f in shape.items()), default=None)
        if pos is not None and previous is not None:
            info['shift'] += abs(pos-previous)
        previous = pos if pos is not None else previous
    steps = sorted({e['step'] for e in data['events']})
    for a, b in zip(steps, steps[1:]):
        info = bars.setdefault(b//16+1, blank())
        info['min_gap'] = min(info['min_gap'], (b-a)*data['step_seconds'])
    for e in data['events']:
        info = bars.setdefault(e['step']//16+1, blank())
        info['notes'] += 1
        info['techniques'] += bool(e.get('tech'))
    for bar, info in bars.items():
        info['score'] = info['notes']*.5+info['shift']*1.5+info['max_fingers']+info['techniques']
    return bars


def summary(data, problems, fingering):
    bars = difficulty(data, fingering)
    plucks = {}
    for e in data['events']:
        if e.get('tech') not in LEGATO:
            plucks[e['step']] = plucks.get(e['step'], 0)+1
    fretted = [e['fret'] for e in data['events'] if e.get('tech') != 'harmonic']
    return {'problems': [list(p) for p in problems], 'events': len(data['events']), 'capo': data['capo'],
            'hardest': [[bar, {k: round(v, 2) for k, v in info.items()}] for bar, info in sorted(bars.items(), key=lambda x: -x[1]['score'])[:8]],
            'max_plucks': max(plucks.values(), default=0), 'max_fret': max(fretted, default=0),
            'max_harmonic_fret': max((e['fret'] for e in data['events'] if e.get('tech') == 'harmonic'), default=None)}
