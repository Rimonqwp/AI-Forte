"""A guitar part for a singer, derived from a finished tab and its own transcription."""
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import groupby
import re

from cloud.harmony import PITCH_NAMES, TUNING, chord_frets, parse_chord, voice_tones
from .analysis import SHARP_NAMES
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
        for half in range(int(a) // 8, min(total // 8, int(b) // 8 + 1)):
            length = min(b, half * 8 + 8) - max(a, half * 8)
            if length <= 0:
                continue
            chroma[half][pitch] += length
            if low_root(note):
                bass[half][pitch] += length * (2 if 'bass' in note['instrument'] else 1)
    if notes is None:
        voices = [(e['step'], min(total, e['step'] + e['steps'])) for e in tab['events']
                  if e.get('source') == 'voice' and e['role'] == 'melody']
    instrumental = {e['step'] for e in tab['events'] if e['role'] == 'melody' and e.get('source') not in (None, 'voice')}
    # A band entrance lasts multiple bars. Piano arpeggios or a single drum fill don't establish it.
    band = [len(bass_beats[b]) >= 2 and (len(drums[b]) >= 2 or sum(n >= 3 for n in guitar_attacks[b].values()) >= 2)
            for b in range(tab['bars'])]
    return sung_phrases(voices, instrumental), chroma, bass, sounding, attacks, band


def chord_choice(weights, bass, saved, previous, names):
    """Change the saved harmony only when the played notes support root, third and fifth.

    Compare major and minor chords in all keys, including after a modulation. Keep the saved
    spelling or a compatible preceding chord when the accompaniment supplies only partial evidence.
    """
    if not weights:
        return '', False
    total = sum(weights.values())
    strongest = max(weights.values())
    bass_total = sum(bass.values()) or 1
    matches = []
    for root, root_name in enumerate(names):
        for quality, third in (('', 4), ('m', 3)):
            tones = (root, (root + third) % 12, (root + 7) % 12)
            coverage = sum(weights[p] for p in tones) / total
            if coverage < .67 or min(weights[p] for p in tones) < min(1.4, .08 * strongest):
                continue
            name = root_name + quality
            score = coverage + .18 * bass[root] / bass_total + .025 * (name == saved) + .015 * (name == previous)
            matches.append((score, name))
    matches.sort(reverse=True)
    if matches and (len(matches) == 1 or matches[0][0] - matches[1][0] >= .055):
        return matches[0][1], False
    for name in (saved, previous):
        chord = parse_chord(name) if name else None
        if chord and sum(weights[p] for p in chord['tones']) / total >= .65:
            return name, True
    if bass:
        root, strength = bass.most_common(1)[0]
        fifth = (root + 7) % 12
        if strength >= .48 * bass_total and weights[fifth] > .12 * strongest:
            return names[root] + '5', True
    return '', True


SHAPE_NAMES = ('C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B')


@lru_cache(maxsize=256)
def chord_shape(name, capo):
    chord = parse_chord(name)
    if not chord:
        return '', ()
    root, bass = (chord['root'] - capo) % 12, (chord['bass'] - capo) % 12
    shape_name = SHAPE_NAMES[root] + chord['quality']
    if root != bass:
        shape_name += '/' + SHAPE_NAMES[bass]
    tones = tuple(sorted((p - capo) % 12 for p in chord['tones']))
    frets = voice_tones(tones, bass)
    if root == bass and chord['quality'] in ('', 'm'):
        familiar = chord_frets(root, chord['quality'] == 'm')
        if max(familiar) <= 6:
            frets = familiar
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


def brush_strings(shape, count):
    """A light contiguous brush that carries as much of the chord quality as possible."""
    groups = [shape[i:i+count] for i in reversed(range(len(shape) - count + 1))
              if shape[i][0] - shape[i+count-1][0] == count-1]
    return max(groups, key=lambda group: len({p % 12 for _, _, p in group}), default=())


def play_chord(start, end, shape, texture, phrase_start, texture_bar, attacks):
    """A single guitar's metrical pattern. Even hundreds of band attacks cannot add extra sweeps."""
    if len(shape) < 3:
        return []
    events = []
    for step in range(start, end):
        beat = step % 16
        direction = None
        if step == phrase_start or beat == 0 or (beat == 8 and (step == start or texture != 'picked')):
            strings, gain = (shape[0],), .82
        elif texture == 'picked' and beat in (4, 8, 12):
            strings, gain = (shape[{4: -3, 8: -2, 12: -1}[beat]],), .72
        elif texture != 'picked' and beat in (4, 12):
            count = min(4, len(shape)) if texture == 'lift' and beat == 4 else 3
            strings = brush_strings(shape, count)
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
        e['steps'] = min(end, e['step'] + 8, next_on_string.get(e['string'], end)) - e['step']
        next_on_string[e['string']] = e['step']
    return events


def make_tab(tab, notes, style, form=()):
    phrases, chroma, bass, sounding, attacks, band = backing_evidence(tab, notes)
    if not phrases:
        return dict(tab, sections=[], accompaniment_notice='未识别到可靠的演唱段，保留原谱旋律。')

    total = tab['bars'] * 16
    sung = {step for first, last in phrases for step in range(first, last)}
    sung_halves = {s // 8 for s in sung}
    textures = bar_textures(style, band, section_hints(tab['bars'], form), phrases[0][0] // 16)
    chords = list(tab['chords'])
    names = PITCH_NAMES if any('b' in name for name in chords) else SHARP_NAMES
    estimated = []
    for half in sorted(sung_halves):
        if notes is None:
            estimated.append(half)
            continue
        previous = chords[half - 1] if half else ''
        chords[half], uncertain = chord_choice(chroma[half], bass[half], chords[half], previous, names)
        if uncertain and chords[half]:
            estimated.append(half)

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
                for label, segment in groupby(run, key=lambda s: chords[s // 8] if notes is None or s in sounding else ''):
                    span = list(segment)
                    if label:
                        _, shape = chord_shape(label, tab['capo'])
                        events.extend(play_chord(span[0], span[-1]+1, shape, texture, start, run[0] // 16, attacks))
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
    return dict(tab, events=sorted(events, key=lambda e: (e['step'], -e['string'])), chords=chords,
                shape_chords=shape_chords, estimated_halves=estimated, sections=sections)
