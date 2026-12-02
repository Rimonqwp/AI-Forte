"""MIDI and MusicXML files of a piano score (piano-score-v1)."""
from xml.sax.saxutils import escape

import mido

from . import piano_arrange, piano_levels

TICKS = 120  # Per sixteenth.
TYPES = {16: ('whole', 0), 12: ('half', 1), 8: ('half', 0), 6: ('quarter', 1), 4: ('quarter', 0), 3: ('eighth', 1), 2: ('eighth', 0), 1: ('16th', 0)}


def write_midi(path, score, hands='RL'):
    """One track per hand. A tempo per beat keeps the recording's timing, so the file lines up with it from t0."""
    midi = mido.MidiFile(ticks_per_beat=TICKS*4)
    conductor = mido.MidiTrack()
    midi.tracks.append(conductor)
    conductor.append(mido.MetaMessage('time_signature', numerator=4, denominator=4))
    g = piano_levels.grid_of(score)
    def time_of(step):  # With the pauses and slowing down of a level.
        return g.time_of(step)+piano_levels.stretch_at(score, step)
    def ticks_of(seconds, step):
        at = max(0, step//4*4)
        return round(seconds/(time_of(at+4)-time_of(at))*TICKS*4)
    beats = max(0, len(score.get('beats') or ())-1)
    if (score.get('expression') or {}).get('stretches'):
        beats = score['bars']*4
    if beats:
        for i in range(beats):
            conductor.append(mido.MetaMessage('set_tempo', tempo=round((time_of(i*4+4)-time_of(i*4))*1e6), time=TICKS*4 if i else 0))
    else:
        conductor.append(mido.MetaMessage('set_tempo', tempo=mido.bpm2tempo(score['bpm'])))
    small, delays = piano_levels.ornaments(score)
    for hand in hands:
        channel = 0 if hand == 'R' else 1
        points = [(0, 0, mido.Message('program_change', channel=channel, program=0))]
        for n in score['notes']:
            if n['hand'] == hand:
                late = min(n['steps']*TICKS//2, ticks_of(delays[id(n)], n['step'])) if id(n) in delays else 0
                points.append((n['step']*TICKS+late, 2, mido.Message('note_on', channel=channel, note=n['pitch'], velocity=n['velocity'])))
                points.append(((n['step']+n['steps'])*TICKS, 0, mido.Message('note_off', channel=channel, note=n['pitch'], velocity=0)))
        for n in small:
            if n['hand'] == hand:
                start = n['step']*TICKS-ticks_of(n['before'], n['step']-1)
                if start >= 0:
                    points.append((start, 2, mido.Message('note_on', channel=channel, note=n['pitch'], velocity=n['velocity'])))
                    points.append((start+ticks_of(n['seconds'], n['step']-1), 0, mido.Message('note_off', channel=channel, note=n['pitch'], velocity=0)))
        for p in score.get('pedals', ()):
            # Lifted before the new harmony and down again just after its attack.
            points.append((p['step']*TICKS+20, 3, mido.Message('control_change', channel=channel, control=64, value=127)))
            points.append(((p['step']+p['steps'])*TICKS, 1, mido.Message('control_change', channel=channel, control=64, value=0)))
        track = mido.MidiTrack()
        midi.tracks.append(track)
        track.append(mido.MetaMessage('track_name', name='Right hand' if hand == 'R' else 'Left hand'))
        now = 0
        for tick, _, message in sorted(points, key=lambda p: (p[0], p[1])):
            track.append(message.copy(time=tick-now))
            now = tick
    midi.save(path)


def directions(score, bar):
    """Dynamics, hairpins and tempo words that begin or end in a bar, as MusicXML."""
    expression, out = score.get('expression') or {}, []
    def add(kind, step, place='below'):
        offset = step-bar*16
        out.append(f'<direction placement="{place}"><direction-type>{kind}</direction-type>'+(f'<offset>{offset}</offset>' if offset else '')+'<staff>1</staff></direction>')
    for d in expression.get('dynamics', ()):
        if d['step']//16 == bar:
            add(f'<dynamics><{d["mark"]}/></dynamics>', d['step'])
    for h in expression.get('hairpins', ()):
        if h['step']//16 == bar:
            add(f'<wedge type="{h["kind"]}"/>', h['step'])
        if (h['step']+h['steps']-1)//16 == bar:
            add('<wedge type="stop"/>', h['step']+h['steps']-1)
    for t in expression.get('texts', ()):
        if t['step']//16 == bar:
            add(f'<words font-style="italic">{escape(t["text"])}</words>', t['step'], 'above')
    return out


def musicxml(score, composer=''):
    spell = piano_arrange.speller(score['fifths'])
    hands = {hand: piano_arrange.measures(score, hand) for hand in 'RL'}
    title = escape(score.get('title') or '')
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">',
           '<score-partwise version="4.0">', f'<work><work-title>{title}</work-title></work>']
    if composer:
        out.append(f'<identification><creator type="composer">{escape(composer)}</creator></identification>')
    out.append('<part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list><part id="P1">')
    tied = {'R': (), 'L': ()}
    previous = None
    expression = score.get('expression') or {}
    graces = {(x['step'], x['hand']): x['pitches'] for x in expression.get('graces', ())}
    rolls, fermatas = ({(x['step'], x['hand']) for x in expression.get(name, ())} for name in ('rolls', 'fermatas'))
    stops = {x['step'] for x in expression.get('stops', ())}
    for bar in range(score['bars']):
        out.append(f'<measure number="{bar+1}">')
        if bar == 0:
            out.append(f'<attributes><divisions>4</divisions><key><fifths>{score["fifths"]}</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time>'
                       '<staves>2</staves><clef number="1"><sign>G</sign><line>2</line></clef><clef number="2"><sign>F</sign><line>4</line></clef></attributes>')
            tempo = round(score['bpm'], 2)
            out.append(f'<direction placement="above"><direction-type><metronome><beat-unit>quarter</beat-unit><per-minute>{tempo}</per-minute></metronome>'
                       f'</direction-type><staff>1</staff><sound tempo="{tempo}"/></direction>')
        out.extend(directions(score, bar))
        for staff, hand in ((1, 'R'), (2, 'L')):
            if staff == 2:
                out.append('<backup><duration>16</duration></backup>')
            for start, length, pitches, onward in hands[hand][bar]:
                for half in range(2) if hand == 'R' else ():
                    if not start <= half*8 < start+length or bar*2+half >= len(score['chords']):
                        continue
                    name = score['chords'][bar*2+half]
                    if name != previous:
                        out.append(harmony(name, half*8-start))
                    previous = name
                kind, dots = TYPES[length]
                tail = f'<voice>{staff}</voice><type>{kind}</type>'+'<dot/>'*dots
                if not pitches:
                    whole = ' measure="yes"' if length == 16 else ''
                    out.append(f'<note><rest{whole}/><duration>{length}</duration>{tail}<staff>{staff}</staff></note>')
                here, begins = (bar*16+start, hand), bool(pitches) and not (start == 0 and tied[hand])
                for pitch in graces.get(here, ()) if begins else ():
                    letter, alter, octave = spell(pitch)
                    out.append(f'<note><grace slash="yes"/><pitch><step>{letter}</step>'+(f'<alter>{alter}</alter>' if alter else '')
                               + f'<octave>{octave}</octave></pitch><voice>{staff}</voice><type>16th</type><staff>{staff}</staff></note>')
                for i, pitch in enumerate(pitches):
                    letter, alter, octave = spell(pitch)
                    stop = pitch in tied[hand]
                    ties = ('<tie type="stop"/>' if stop else '')+('<tie type="start"/>' if onward else '')
                    marks = ties.replace('<tie ', '<tied ')
                    if begins and not i and here in fermatas:
                        marks += '<fermata/>'
                    if begins and here in rolls:
                        marks += '<arpeggiate/>'
                    if not i and not onward and here[0]+length in stops:
                        marks += '<articulations><caesura/></articulations>'
                    out.append('<note>'+('<chord/>' if i else '')+f'<pitch><step>{letter}</step>'+(f'<alter>{alter}</alter>' if alter else '')
                               + f'<octave>{octave}</octave></pitch><duration>{length}</duration>{ties}{tail}<staff>{staff}</staff>'
                               + (f'<notations>{marks}</notations>' if marks else '')+'</note>')
                tied[hand] = pitches if onward else ()
        if bar == score['bars']-1:
            out.append('<barline location="right"><bar-style>light-heavy</bar-style></barline>')
        out.append('</measure>')
    out.append('</part></score-partwise>')
    return '\n'.join(out)+'\n'


KINDS = {'': 'major', 'm': 'minor', '7': 'dominant', 'maj7': 'major-seventh', 'm7': 'minor-seventh', 'mM7': 'major-minor', '6': 'major-sixth',
         'm6': 'minor-sixth', 'dim': 'diminished', 'dim7': 'diminished-seventh', 'm7b5': 'half-diminished', 'aug': 'augmented',
         'sus2': 'suspended-second', 'sus4': 'suspended-fourth', '7sus4': 'suspended-fourth', '5': 'power'}


def harmony(name, offset=0):
    root, _, bass = name.partition('/')
    alter, low = ({'#': 1, 'b': -1}.get(name[1:2], 0) for name in (root, bass))
    kind = KINDS.get(root[1+bool(alter):], 'major')
    return (f'<harmony><root><root-step>{root[0]}</root-step>'+(f'<root-alter>{alter}</root-alter>' if alter else '')
            + f'</root><kind>{kind}</kind>'+(f'<bass><bass-step>{bass[0]}</bass-step>'
                                             + (f'<bass-alter>{low}</bass-alter>' if low else '')+'</bass>' if bass else '')+(f'<offset>{offset}</offset>' if offset else '')+'</harmony>')


def export(folder, score, composer=''):
    folder.mkdir(parents=True, exist_ok=True)
    write_midi(folder/'piano.mid', score)
    write_midi(folder/'right.mid', score, 'R')
    write_midi(folder/'left.mid', score, 'L')
    (folder/'piano.musicxml').write_text(musicxml(score, composer), encoding='utf-8')
