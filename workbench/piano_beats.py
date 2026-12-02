"""The score's beats where the song does not keep one tempo. Pure computation.

The tracker in analysis.py holds one tempo for the whole song and listens mostly to the drums and the band. That is
exact while they play, and wrong in a piano introduction played freely: its beats run on at the tempo of the verse, the
notes land beside them and the introduction gets more bars than were played. SheetSage2-Refined's beat head hears those
passages. Its beats replace the grid's only where the two part company; everywhere else the grid, which is aligned to
the onsets, stays as it is. The bars of the song keep the beat they start on unless the model is nearly sure of another.
"""
import numpy as np

NEAR = .12          # Of a beat: the grid and the model mean the same beat.
LOOSE = .2          # Of a beat: not worth a replacement when neither beat is missing.
STEADY = 8          # Beats in a row that agree: not a coincidence.
PACE = (.7, 1.45)   # Of the song's beat: how slow or fast a free passage may be before it counts as misheard.
SURE = .8           # Share of the model's bars that must agree before the song's bar line moves.
BARS = 3            # On each side of a passage, to tell whether its number of beats fits the bars.


def scaled(beats, bars, period):
    """The model's beats at the grid's speed (it may count in halves or doubles), or None when neither fits."""
    ratio = float(np.median(np.diff(beats)))/period
    factor = min((.5, 1., 2.), key=lambda f: abs(np.log(ratio/f)))
    if abs(ratio/factor-1) > .08:
        return None
    if factor == 2.:
        return np.sort(np.r_[beats, (beats[1:]+beats[:-1])/2])
    if factor == .5:
        downs = np.abs(beats[None]-bars[:, None]).argmin(1) % 2
        return beats[int(np.bincount(downs, minlength=2).argmax())::2]
    return beats


def agreeing(grid, beats, near):
    """Runs [(first grid beat, first model beat, length)] of beats both have, one after the other in both."""
    nearest = np.abs(beats[None]-grid[:, None]).argmin(1)
    runs = []
    for i, k in enumerate(nearest):
        if abs(beats[k]-grid[i]) > near:
            continue
        if runs and runs[-1][0]+runs[-1][2] == i and runs[-1][1]+runs[-1][2] == k:
            runs[-1][2] += 1
        else:
            runs.append([i, int(k), 1])
    return [tuple(run) for run in runs if run[2] >= STEADY]


def attacked(beats, onsets, reach):
    """The beats where the notes near them start: the model hears to a few hundredths of a second."""
    out = []
    for t in beats:
        near = onsets[np.searchsorted(onsets, t-reach):np.searchsorted(onsets, t+reach)]
        out.append(float(np.median(near)) if len(near) else float(t))
    return np.array(out)


def follow(analysis, heard, notes):
    """What changes in the analysis, or {}. heard: {'beats', 'downbeats'} in seconds, of beats.json."""
    sounding = [n for n in notes if n['end'] > n['start']]
    if not sounding:
        return {}
    first_note, last_note = min(n['start'] for n in sounding), max(n['end'] for n in sounding)
    grid = np.asarray(analysis.get('beats', ()), dtype=float)
    beats, bars = (np.unique(np.asarray(heard.get(name, ()), dtype=float)) for name in ('beats', 'downbeats'))
    if len(grid) < 2*STEADY or len(beats) < 2*STEADY or len(bars) < 4 or not all(np.isfinite(x).all() for x in (grid, beats, bars)):
        return {}
    period = float(np.median(np.diff(grid)))
    beats = scaled(beats, bars, period)
    if beats is None:
        return {}
    runs = agreeing(grid, beats, NEAR*period)
    if not runs:
        return {}
    onsets = np.sort([n['start'] for n in sounding])
    placed = attacked(beats, onsets, NEAR*period)
    # Where in the model's beats each of its bars begins.
    starts = [int(np.abs(beats-t).argmin()) for t in bars]

    def phase(first, last):
        votes = [k % 4 for k in starts if first <= k < last]
        return max(set(votes), key=votes.count) if len(votes) and max(map(votes.count, votes)) == len(votes) else None

    def believable(a, b):
        """A free passage, between the model's beats a and b, rather than one it counted in halves or doubles."""
        return b > a and PACE[0] < float(np.median(np.diff(beats[a:b+1])))/period < PACE[1]

    def alike(i, j, a, b):
        """The same number of beats, all nearly in the same places."""
        return j-i == b-a and (j == i or float(np.abs(grid[i:j]-beats[a:b]).max()) < LOOSE*period)

    merged, passages = [], []  # merged: (time, its beat of the grid or None)
    i, k, size = runs[0]
    # Before the first beat the model heard, or the grid has, the beats go on as they do there.
    if not alike(max(0, i-k), i, max(0, k-i), k) and believable(0, k):
        merged += [(t, None) for t in placed[:k]]
        passages.append((float(beats[0]), float(grid[i])))
    else:
        merged += [(t, n) for n, t in enumerate(grid[:i])]
    for n, (i, k, size) in enumerate(runs):
        merged += [(grid[j], j) for j in range(i, i+size)]
        j, b = i+size, k+size
        if n+1 < len(runs):
            i2, k2, _ = runs[n+1]
            same = (i2-j) == (k2-b)
            fits = same or phase(b-4*BARS, b) is not None and phase(b-4*BARS, b) == phase(k2, k2+4*BARS)
            if i2 >= j and k2 >= b and not alike(j, i2, b, k2) and fits and (k2 == b or believable(b-1, k2)):
                merged += [(t, None) for t in placed[b:k2]]
                passages.append((float(grid[j-1]), float(grid[i2])))
            else:
                merged += [(grid[m], m) for m in range(j, i2)]
            continue
        rest = min(len(grid)-j, len(beats)-b)
        if not alike(j, j+rest, b, b+rest) and believable(b-1, len(beats)-1):
            merged += [(t, None) for t in placed[b:]]
            passages.append((float(grid[j-1]), float(beats[-1])))
        else:
            merged += [(grid[m], m) for m in range(j, len(grid))]
    times = np.array([t for t, _ in merged])
    if np.any(np.diff(times) < .35*period):
        return {}
    # The bar line: the song's own, unless the model hears another nearly throughout.
    body = max(runs, key=lambda run: run[2])[0]
    old = (next(n for n, (_, j) in enumerate(merged) if j == body)-body) % 4
    at = [int(np.abs(times-t).argmin()) for t in bars]
    votes = np.bincount([n % 4 for n, t in zip(at, bars) if abs(times[n]-t) < 2*NEAR*period], minlength=4)
    new = int(votes.argmax()) if votes.sum() >= 8 and votes.max() >= SURE*votes.sum() else old
    if not passages and new == old:
        return {}
    moved, times = new != old, list(map(float, times))
    # From the last bar line at or before the first note, which may come a moment ahead of it.
    opening = first_note+period/8
    while times[new] > opening:
        times[:0] = [times[0]-n*(times[1]-times[0]) for n in (4, 3, 2, 1)]
    times = times[new:]
    while len(times) > 8 and times[4] <= opening:
        times = times[4:]
    while times[-1] < last_note+4*period:
        times.append(times[-1]+(times[-1]-times[-2]))
    return {'beats': [round(t, 4) for t in times], 't0': round(times[0], 4),
            'beat_model': {'model': heard.get('model', 'SheetSage2-Refined'), 'bar_moved': moved,
                           'passages': [[round(a, 2), round(b, 2)] for a, b in passages]}}
