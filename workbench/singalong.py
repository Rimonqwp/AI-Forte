"""A guitar part for a singer, derived from a finished tab and its own transcription."""
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import groupby
import re

from cloud.harmony import PITCH_NAMES, TUNING, chord_frets, parse_chord, voice_tones
from .analysis import FLAT_KEYS, MAJOR_PROFILE, MAJOR_SCALE, SHARP_NAMES
from .arrange import Grid, low_root
from .playability import LEGATO


def sung_phrases(spans, instrumental):
    """Join breaths of up to two beats. An isolated blip or doubled short note isn't a verse."""
    phrases = []
    group = []
    end = 0
    for start, stop in sorted(set(spans)):
        if group and (start - end > 4 or any(s in instrumental for s in range(end, start))):
            phrases.append(group)
            group = []
        group.append((start, stop))
        end = max(end, stop)
    if group:
        phrases.append(group)

    result = []
    for group in phrases:
        covered = 0
        last = group[0][0]
        for start, stop in group:
            covered += max(0, stop - max(last, start))
            last = max(last, stop)
        if covered >= 4 or (covered >= 3 and len({s for s, _ in group}) >= 2):
            first = group[0][0]
            if result and first - result[-1][1] <= 8 and not any(s in instrumental for s in range(result[-1][1], first)):
                result[-1] = (result[-1][0], last)
            else:
                result.append((first, last))
    return result


def backing_evidence(tab, notes):
    """Duration-weighted pitch classes per half bar, and actual attacks/rests on the tab's beat grid."""
    total = tab['bars'] * 16
    grid = Grid(tab['bpm'], tab['t0'], {}, '', tuple(tab.get('beats') or ()))
    voices, sounding, attacks = [], set(), set()
    chroma = defaultdict(Counter)
    bass = defaultdict(Counter)
    beat_chroma, beat_bass = defaultdict(Counter), defaultdict(Counter)
    downbeats = {}
    drums, bass_beats, guitar_attacks = defaultdict(set), defaultdict(set), defaultdict(Counter)
    for note in notes or ():
        a = max(0., grid.position(note['start']))
        b = min(total, grid.position(note['end']))
        if b - a < .25:
            continue
        start = min(total - 1, round(a))
        end = min(total, max(start + 1, round(b)))
        bar = start // 16
        if note['instrument'] == 'drums':
            if note['pitch'] in (35, 36, 37, 38, 39, 40):
                drums[bar].add(start // 4)
            continue
        if note['instrument'] == 'voice':
            voices.append((start, end))
            continue
        sounding.update(range(start, end))
        attacks.add(start)
        if 'bass' in note['instrument']:
            bass_beats[bar].add(start // 4)
        if 'guitar' in note['instrument']:
            guitar_attacks[bar][start] += 1
        pitch = note['pitch'] % 12
        # The lowest newly struck note on beats one and three distinguishes a chord bass
        # from its arpeggiated fifth. Accept small timing errors on either side of the beat.
        boundary = round(a / 4)
        low = low_root(note)
        if low and abs(a - boundary * 4) <= .65 and boundary < total // 4:
            downbeats[boundary] = min(note['pitch'], downbeats.get(boundary, note['pitch']))
        for beat in range(int(a) // 4, min(total // 4, int(b) // 4 + 1)):
            length = min(b, beat * 4 + 4) - max(a, beat * 4)
            if length <= 0:
                continue
            half = beat // 2
            chroma[half][pitch] += length
            beat_chroma[beat][pitch] += length
            if low:
                weight = length * (2 if 'bass' in note['instrument'] else 1)
                bass[half][pitch] += weight
                beat_bass[beat][pitch] += weight
    for beat, pitch in downbeats.items():
        beat_bass[beat][pitch % 12] += 3
        if beat % 2 == 0:
            bass[beat // 2][pitch % 12] += 5
    if notes is None:
        voices = [(e['step'], min(total, e['step'] + e['steps'])) for e in tab['events']
                  if e.get('source') == 'voice' and e['role'] == 'melody']
    instrumental = {e['step'] for e in tab['events'] if e['role'] == 'melody' and e.get('source') not in (None, 'voice')}
    # A band entrance lasts multiple bars. Piano arpeggios or a single drum fill don't establish it.
    band = [len(bass_beats[b]) >= 2 and (len(drums[b]) >= 2 or sum(n >= 3 for n in guitar_attacks[b].values()) >= 2)
            for b in range(tab['bars'])]
    return sung_phrases(voices, instrumental), chroma, bass, sounding, attacks, band, beat_chroma, beat_bass


TRIADS = [(root, (root + third) % 12, (root + 7) % 12) for root in range(12) for third in (4, 3)]
SCALES = [frozenset((root + degree) % 12 for degree in MAJOR_SCALE) for root in range(12)]
F_SHARP_NAMES = ('C', 'C#', 'D', 'D#', 'E', 'E#', 'F#', 'G', 'G#', 'A', 'A#', 'B')


def note_names(key):
    if key == 6:
        return F_SHARP_NAMES
    return PITCH_NAMES if key in FLAT_KEYS else SHARP_NAMES


def local_key(chroma, half):
    """Use neighbouring bars to resolve a missing third. Allow the key to move with the recording."""
    context = Counter()
    for h in range(max(0, half - 6), half + 8):
        weights = chroma.get(h, {})
        total = max(4, sum(weights.values()))
        context.update({p: w / total for p, w in weights.items()})
    def fit(tonic):
        inside = sum(context[(tonic + degree) % 12] for degree in MAJOR_SCALE)
        profile = sum(context[(tonic + degree) % 12] * w for degree, w in enumerate(MAJOR_PROFILE))
        return inside + .02 * profile
    return max(range(12), key=fit)


def triad_scores(weights, bass, scale, saved):
    """The chord bass and third carry information that a loud doubled fifth does not."""
    total = sum(weights.values()) or 1
    low = max(3, sum(bass.values()))
    scores = {}
    for triad in TRIADS:
        root, third, fifth = triad
        coverage = sum(weights[p] for p in triad) / total
        third_share = min(1, weights[third] / (.16 * total))
        root_share = min(1, weights[root] / (.18 * total))
        bass_fit = (.55 * bass[root] + .17 * bass[third] + .09 * bass[fifth]) / low
        prior = .035 if saved and saved['root'] == root and saved['tones'].issuperset(triad) else 0
        scores[triad] = coverage + .13 * third_share + .10 * root_share + bass_fit + prior
        if scale.issuperset(triad):
            scores[triad] += .10
    return scores


def clear_bass(weights, share=.60):
    if weights:
        pitch, strength = weights.most_common(1)[0]
        if strength >= max(1.5, share * sum(weights.values())):
            return pitch
    return None


def chord_chart(chroma, bass, saved):
    """Prefer one chord per bar. Split when both halves provide evidence for a real change."""
    triads = [None] * len(saved)
    keys = [local_key(chroma, h) for h in range(0, len(saved), 2)]
    for h in range(0, len(saved), 2):
        left, right = chroma[h], chroma[h + 1]
        combined = left + right
        # A lone instrumental pitch cannot establish a chord quality, even with a solo bass.
        if sum(w >= .035 * sum(combined.values()) for w in combined.values()) < 2:
            continue
        scale = SCALES[keys[h // 2]]
        prior = parse_chord(saved[h]) if saved[h] else None
        whole = triad_scores(combined, bass[h] + bass[h+1], scale, prior)
        shared = max(whole, key=whole.get)
        triads[h:h+2] = [shared if left else None, shared if right else None]
        if not left or not right:
            continue
        first = triad_scores(left, bass[h], scale, prior)
        last = triad_scores(right, bass[h+1], scale, parse_chord(saved[h+1]) if saved[h+1] else None)
        a, b = max(first, key=first.get), max(last, key=last.get)
        low_a, low_b = clear_bass(bass[h], .48), clear_bass(bass[h+1], .48)
        bass_moves = low_a is not None and low_b is not None and low_a != low_b
        gain = first[a] - first[shared] + last[b] - last[shared]
        def supports(weights, candidate, anchor):
            count = sum(weights[p] >= .055 * sum(weights.values()) for p in candidate)
            return count == 3 or (count >= 2 and anchor == candidate[0])
        supported = supports(left, a, low_a) and supports(right, b, low_b)
        if a != b and (bass_moves or supported) and gain > (.18 if bass_moves else .22):
            triads[h:h+2] = [a, b]

    labels, estimated = [], []
    for h, triad in enumerate(triads):
        if triad is None:
            labels.append('')
            continue
        w, low = chroma[h], bass[h]
        key = keys[h // 2]
        names = note_names(key)
        # On a descending bass line, recognise the dominant in first inversion between I
        # and vi. The bass alone could otherwise be mistaken for the root of a minor chord.
        left = triads[h-1] if h else None
        right = triads[h+1] if h+1 < len(triads) else None
        lowest = clear_bass(low)
        if left and right and (left[1]-left[0]) % 12 == 4 and right[0] == (left[0]+9) % 12:
            dominant = ((left[0]+7) % 12, (left[0]+11) % 12, (left[0]+2) % 12)
            if lowest == dominant[1] and all(w[p] >= .035 * sum(w.values()) for p in dominant):
                triad = dominant
        if left and right and (left[1]-left[0]) % 12 == 3 and right[0] == (left[0]-4) % 12:
            # The next leg of a stepwise descent, vi–V–IV. A sustained upper voice can
            # suggest an inversion of iii while the recorded bass outlines a rooted V.
            dominant = tuple((left[0] - 2 + i) % 12 for i in (0, 4, 7))
            fourth = (dominant[0] + 5) % 12
            if lowest == dominant[0] and SCALES[key].issuperset(dominant):
                if w[fourth] >= max(.08 * sum(w.values()), 2 * w[dominant[1]]):
                    triad = (lowest, fourth, dominant[2])
                elif max(w[dominant[1]], w[dominant[2]]) >= .04 * sum(w.values()):
                    triad = dominant
        root, third, fifth = triad
        label = names[root] + {3: 'm', 4: '', 5: 'sus4'}[(third-root) % 12]
        pooled = w if triad != triads[h ^ 1] else w + chroma[h ^ 1]
        total = sum(pooled.values())
        # Colour a major chord with a dominant seventh only if it actually resolves a fourth up.
        seventh = (root + 10) % 12
        resolves = right and right[0] == (root + 5) % 12
        if (third-root) % 12 == 4 and resolves and w[seventh] >= max(1.5, .055 * sum(w.values())) and w[third] > 0:
            label += '7'
        if lowest in (third, fifth) and low[lowest] >= 3 and w[lowest] >= .12 * sum(w.values()):
            label += '/' + names[lowest]
        labels.append(label)
        if sum(pooled[p] for p in triad) < .65 * total or min(pooled[root], pooled[third]) < .05 * total:
            estimated.append(h)
    return labels, estimated


def beat_triad(weights):
    """A single beat must contain an unambiguous, sustained triad before it can split the chart."""
    total = sum(weights.values())
    if total < 6:
        return None
    matches = [t for t in TRIADS if min(weights[p] for p in t) >= .10 * total
               and sum(weights[p] for p in t) >= .86 * total]
    return matches[0] if len(matches) == 1 else None


def beat_changes(chords, estimated, chroma, beat_chroma, beat_bass):
    changes = {}
    for h in range(len(chords)):
        beats = (2*h, 2*h+1)
        first, second = (beat_triad(beat_chroma[b]) for b in beats)
        if not first or not second or first == second:
            continue
        # Two chords with a common bass can be just an upper neighbouring tone.
        # Require distinct harmonic roots and a played bass that fits each new voicing.
        if first[0] == second[0]:
            continue
        lows = [clear_bass(beat_bass[b]) for b in beats]
        if any(low is not None and low not in t for low, t in zip(lows, (first, second))):
            continue
        names = note_names(local_key(chroma, h - h % 2))
        labels = []
        for t, low in zip((first, second), lows):
            root, third, fifth = t
            name = names[root] + ('m' if (third-root) % 12 == 3 else '')
            if low in (third, fifth):
                name += '/' + names[low]
            labels.append(name)
        chords[h], changes[h*8 + 4] = labels
        estimated.discard(h)
    return changes


SHAPE_NAMES = ('C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B')


@lru_cache(maxsize=256)
def chord_shape(name, capo):
    chord = parse_chord(name)
    if not chord:
        return '', ()
    root, bass = (chord['root'] - capo) % 12, (chord['bass'] - capo) % 12
    shape_name = SHAPE_NAMES[root] + chord['quality']
    if root != bass:
        # Spell the bass as a member of the shape, e.g. B/D# and F/A.
        scale_names = PITCH_NAMES if root in FLAT_KEYS and root != 6 else SHARP_NAMES
        shape_name += '/' + scale_names[bass]
    tones = tuple(sorted((p - capo) % 12 for p in chord['tones']))
    frets = None
    if root == bass and chord['quality'] in ('', 'm'):
        familiar = chord_frets(root, chord['quality'] == 'm')
        if max(familiar) <= 6:
            frets = familiar
    if frets is None:
        frets = voice_tones(tones, bass)
    # Low E to high e, with only sounding strings. Pitches are in concert key.
    strings = tuple((6 - i, f, TUNING[i] + capo + f) for i, f in enumerate(frets) if f >= 0)
    return shape_name, strings


def section_hints(bars, sections):
    """Read the section descriptions already saved with a reviewed arrangement, when available."""
    hints = [None] * bars
    for section in sections:
        span = section.get('bars', [])
        if len(span) != 2 or not all(isinstance(b, int) for b in span):
            continue
        heading = re.split(r'[，,。；;]', section.get('note', ''), maxsplit=1)[0].lower()
        if re.search(r'预副歌|預副歌|副歌前|导歌|導歌|pre[- ]?chorus|主歌|verse|过渡|過渡|间奏|間奏|尾奏|桥段|橋段|bridge|outro', heading):
            kind = 'quiet'
        elif re.search(r'高潮|climax|final chorus', heading):
            kind = 'peak'
        elif re.search(r'副歌|chorus|refrain', heading):
            kind = 'chorus'
        else:
            continue
        for bar in range(max(0, span[0] - 1), min(bars, span[1])):
            hints[bar] = kind
    return hints


def bar_textures(style, band, hints, first_sung_bar):
    """Prefer picking. Open up only where a sustained band and the song form support it."""
    textures = []
    has_chorus = any(hint in ('chorus', 'peak') for hint in hints)
    quiet_opening = not any(band[first_sung_bar:first_sung_bar + 3])
    for bar, hint in enumerate(hints):
        full = band[bar] and (bar > 0 and band[bar-1] or bar + 1 < len(band) and band[bar+1])
        texture = 'picked'
        if style == 'strum':
            texture = 'brush'
        elif style == 'auto' and full:
            if hint in ('chorus', 'peak'):
                texture = 'lift' if hint == 'peak' else 'brush'
            elif not has_chorus and hint is None and quiet_opening and bar >= first_sung_bar + 4:
                texture = 'brush'
        textures.append(texture)
    return textures


def brush_strings(shape, count, from_bass=False):
    """A light contiguous brush that carries as much of the chord quality as possible."""
    groups = [shape[i:i+count] for i in reversed(range(len(shape) - count + 1))
              if shape[i][0] - shape[i+count-1][0] == count-1]
    return max(groups, key=lambda group: (from_bass and group[0] == shape[0],
                                          len({p % 12 for _, _, p in group})), default=())


def play_chord(start, end, shape, texture, phrase_start, texture_bar, attacks, bpm=80, change=None):
    """A single guitar's metrical pattern. Even hundreds of band attacks cannot add extra sweeps."""
    if len(shape) < 3:
        return []
    events = []
    bass, inner, upper, high = shape[0], shape[-3], shape[-2], shape[-1]
    response = None
    if change and texture == 'picked' and end - start <= 4:
        chord = parse_chord(change)
        interval = {'m': 3, 'sus4': 5, '5': 7}.get(chord['quality'], 4)
        color = chord['root'] if chord['bass'] != chord['root'] else (chord['root'] + interval) % 12
        response = next((note for note in reversed(shape) if note[2] % 12 == color), upper)
    # Thumb then three fingers. At ballad tempo the bass can ring under the rising
    # eighths and the quieter return. A quicker pulse needs fewer subdivisions.
    picking = {0: (bass, .90), 4: (inner, .72), 8: (upper, .70), 12: (high, .62)}
    if bpm <= 100:
        picking = {0: (bass, .90), 2: (inner, .63), 4: (upper, .74), 6: (high, .73),
                   10: (upper, .60), 12: (inner, .68)}
    for step in range(start, end):
        beat = step % 16
        direction = None
        new_chord = change and step == start
        if (step == phrase_start or beat == 0 or (beat == 8 and (step == start or texture != 'picked'))
                or (new_chord and texture == 'picked')):
            strings, gain = (bass,), .90
        elif texture == 'picked':
            # Answer every other rising figure by holding beat two and placing the high
            # string on beat three. Both bars leave the last eighth free for the singer.
            if response and step == start + 2:
                strings, gain = (response,), .65
            elif bpm <= 100 and (step // 16 - texture_bar) % 2 == 0 and beat in (6, 8):
                if beat == 6:
                    continue
                strings, gain = (high,), .76
            elif beat in picking:
                string, gain = picking[beat]
                if start % 16 == 8 and step - start in (2, 4):
                    string, gain = (inner, .63) if step - start == 2 else (upper, .72)
                strings = (string,)
            else:
                continue
        elif texture != 'picked' and beat in (4, 12):
            count = min(4, len(shape)) if texture == 'lift' and beat == 4 else 3
            strings = brush_strings(shape, count, from_bass=new_chord)
            direction, gain = 'down', .83 if beat == 4 else .70
        elif texture == 'lift' and beat == 14 and (step // 16 - texture_bar) % 4 == 3 and step in attacks:
            strings, direction, gain = brush_strings(shape, 3)[::-1], 'up', .55
        else:
            continue
        for order, (string, fret, pitch) in enumerate(strings):
            event = dict(step=step, string=string, fret=fret, pitch=pitch, gain=gain,
                         role='bass' if string == shape[0][0] else 'fill', source='accompaniment')
            if direction:
                event.update(strum=direction, strum_order=order, strum_steps=.09)
            events.append(event)
    next_on_string = {}
    for e in reversed(events):
        e['steps'] = min(end, e['step'] + (16 if texture == 'picked' else 8),
                         next_on_string.get(e['string'], end)) - e['step']
        next_on_string[e['string']] = e['step']
    return events


def make_tab(tab, notes, style, form=()):
    phrases, chroma, bass, sounding, attacks, band, beat_chroma, beat_bass = backing_evidence(tab, notes)
    if not phrases:
        return dict(tab, sections=[], accompaniment_notice='未识别到可靠的演唱段，保留原谱旋律。')

    total = tab['bars'] * 16
    sung = {step for first, last in phrases for step in range(first, last)}
    textures = bar_textures(style, band, section_hints(tab['bars'], form), phrases[0][0] // 16)
    chords = list(tab['chords'])
    changes = {}
    if notes is None:
        estimated = {s // 8 for s in sung if chords[s // 8]}
    else:
        chords, uncertain = chord_chart(chroma, bass, chords)
        estimated = set(uncertain)
        changes = beat_changes(chords, estimated, chroma, beat_chroma, beat_bass)
        # Connect short articulation gaps between notes, never a longer rest or the end of a phrase.
        sounded = sorted(sounding)
        for a, b in zip(sounded, sounded[1:]):
            if 1 < b - a <= 3:
                sounding.update(range(a + 1, b))

    harmony = [changes.get(beat * 4, chords[beat // 2]) for beat in range(tab['bars'] * 4)]
    events = []
    sections = []
    for vocal, group in groupby(range(total), key=sung.__contains__):
        steps = list(group)
        start, end = steps[0], steps[-1] + 1
        if vocal:
            for texture, run in groupby(steps, key=lambda s: textures[s // 16]):
                run = list(run)
                sections.append({'step': run[0], 'kind': 'vocal', 'texture': texture})
                # A real gap in the backing stays silent, even under a sustained sung note.
                for label, segment in groupby(run, key=lambda s: harmony[s // 4] if notes is None or s in sounding else ''):
                    span = list(segment)
                    if label:
                        _, shape = chord_shape(label, tab['capo'])
                        beat, offset = divmod(span[0], 4)
                        changed = not offset and beat > 0 and harmony[beat - 1] != label
                        events.extend(play_chord(span[0], span[-1]+1, shape, texture, start, run[0] // 16,
                                                 attacks, tab['bpm'], label if changed else None))
            continue
        kept = [dict(e, steps=min(e['steps'], end-e['step'])) for e in tab['events'] if start <= e['step'] < end]
        if kept:
            kind = 'intro' if start == 0 else 'outro' if end == total else 'interlude'
            sections.append({'step': start, 'kind': kind})
            # A legato whose predecessor belonged to the replaced vocal part needs a fresh pluck.
            seen = set()
            for e in sorted(kept, key=lambda e: e['step']):
                if start and e['string'] not in seen and e.get('tech') in LEGATO:
                    e['tech'] = None
                seen.add(e['string'])
            events.extend(kept)
    shape_chords = [chord_shape(name, tab['capo'])[0] if name else '' for name in chords]
    passing = [dict(step=step, chord=name, shape=chord_shape(name, tab['capo'])[0]) for step, name in changes.items()]
    return dict(tab, events=sorted(events, key=lambda e: (e['step'], -e['string'])), chords=chords,
                shape_chords=shape_chords, estimated_halves=sorted(estimated), beat_chords=passing, sections=sections)
