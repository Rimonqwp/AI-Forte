"""The song's chords per half bar, from the chords SheetSage2-Refined wrote. Pure computation."""
import bisect
import re

from .analysis import FLAT_NAMES, SHARP_NAMES

HALF = 8  # Steps.
# Harte's shorthand: (how it is written here, semitones over the root).
KINDS = {'maj': ('', (0, 4, 7)), 'min': ('m', (0, 3, 7)), '7': ('7', (0, 4, 7, 10)), 'maj7': ('maj7', (0, 4, 7, 11)),
         'min7': ('m7', (0, 3, 7, 10)), 'minmaj7': ('mM7', (0, 3, 7, 11)), 'maj6': ('6', (0, 4, 7, 9)), 'min6': ('m6', (0, 3, 7, 9)),
         'dim': ('dim', (0, 3, 6)), 'dim7': ('dim7', (0, 3, 6, 9)), 'hdim7': ('m7b5', (0, 3, 6, 10)), 'aug': ('aug', (0, 4, 8)),
         'sus2': ('sus2', (0, 2, 7)), 'sus4': ('sus4', (0, 5, 7)), '5': ('5', (0, 7, 0))}
LETTERS = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}
DEGREES = {'1': 0, '2': 2, '3': 4, '4': 5, '5': 7, '6': 9, '7': 11, '9': 2, '11': 5, '13': 9}
LABEL = re.compile(r'^([A-G])([#b]*)(?::([a-z0-9]*))?(?:\(([^)]*)\))?(?:/([#b]*)(\d+))?$')


def parse(label):
    """(root, how the kind is written, tones from the root, bass) as pitch classes, or None for no chord."""
    found = LABEL.match(label)
    if not found:
        return None
    letter, signs, kind, extra, altered, degree = found.groups()
    root = (LETTERS[letter]+signs.count('#')-signs.count('b')) % 12
    extras = (extra or '').split(',')
    if kind == 'sus4' and 'b7' in extras:
        written, tones = '7sus4', (0, 5, 7, 10)
    else:
        written, tones = KINDS.get(kind or 'maj', (None, None))
        if tones is None:
            return None
    if '*5' in extras and 'b5' in extras:
        written, tones = written+'b5', tuple(6 if t == 7 else t for t in tones)
    bass = root
    if degree:
        if degree not in DEGREES:
            return None
        bass = (root+DEGREES[degree]+altered.count('#')-altered.count('b')) % 12
    return root, written, tuple((root+t) % 12 for t in tones), bass


def harmony(chords, bars, g, key, fallback):
    """(names per half bar, {name: tones}). chords: [[seconds, label]]; fallback: names where the model heard none."""
    names = FLAT_NAMES if key['spelling'] == 'flat' else SHARP_NAMES
    spans = [(t, parse(label)) for t, label in sorted((float(t), str(label)) for t, label in chords)]
    times = [t for t, _ in spans]
    out, tones = [], {}
    for half in range(bars*2):
        a, b = g.time_of(half*HALF), g.time_of((half+1)*HALF)
        share = {}
        for i in range(max(0, bisect.bisect_right(times, a)-1), bisect.bisect_left(times, b)):
            end = times[i+1] if i+1 < len(times) else b
            share[spans[i][1]] = share.get(spans[i][1], 0.)+max(0., min(b, end)-max(a, times[i]))
        best = max(share, key=share.get, default=None)
        if best is None or share[best] <= 0:
            out.append(fallback[half])
            continue
        root, written, sounding, bass = best
        name = names[root]+written
        tones[name] = sounding
        out.append(name+(f'/{names[bass]}' if bass != root else ''))
    return out, tones


def bass_of(name):
    """The pitch class a chord's name puts in the bass, or None."""
    _, _, low = name.partition('/')
    return (LETTERS[low[0]]+low.count('#')-low.count('b')) % 12 if low else None
