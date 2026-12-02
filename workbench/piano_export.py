"""MIDI and MusicXML files of a piano score (piano-score-v1)."""
from xml.sax.saxutils import escape

import mido

from . import piano_arrange

TICKS = 120  # Per sixteenth.
TYPES = {16: ('whole', 0), 12: ('half', 1), 8: ('half', 0), 6: ('quarter', 1), 4: ('quarter', 0), 3: ('eighth', 1), 2: ('eighth', 0), 1: ('16th', 0)}


def write_midi(path, score, hands='RL'):
    """One track per hand. A tempo per beat keeps the recording's timing, so the file lines up with it from t0."""
    midi = mido.MidiFile(ticks_per_beat=TICKS*4)
    conductor = mido.MidiTrack()
    midi.tracks.append(conductor)
    conductor.append(mido.MetaMessage('time_signature', numerator=4, denominator=4))
    beats = score.get('beats') or ()
    if len(beats) > 1:
        for i, (a, b) in enumerate(zip(beats, beats[1:])):
            conductor.append(mido.MetaMessage('set_tempo', tempo=round((b-a)*1e6), time=TICKS*4 if i else 0))
    else:
        conductor.append(mido.MetaMessage('set_tempo', tempo=mido.bpm2tempo(score['bpm'])))
    for hand in hands:
        channel = 0 if hand == 'R' else 1
        points = [(0, 0, mido.Message('program_change', channel=channel, program=0))]
        for n in score['notes']:
            if n['hand'] == hand:
                points.append((n['step']*TICKS, 2, mido.Message('note_on', channel=channel, note=n['pitch'], velocity=n['velocity'])))
                points.append(((n['step']+n['steps'])*TICKS, 0, mido.Message('note_off', channel=channel, note=n['pitch'], velocity=0)))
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
    for bar in range(score['bars']):
        out.append(f'<measure number="{bar+1}">')
        if bar == 0:
            out.append(f'<attributes><divisions>4</divisions><key><fifths>{score["fifths"]}</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time>'
                       '<staves>2</staves><clef number="1"><sign>G</sign><line>2</line></clef><clef number="2"><sign>F</sign><line>4</line></clef></attributes>')
            tempo = round(score['bpm'], 2)
            out.append(f'<direction placement="above"><direction-type><metronome><beat-unit>quarter</beat-unit><per-minute>{tempo}</per-minute></metronome>'
                       f'</direction-type><staff>1</staff><sound tempo="{tempo}"/></direction>')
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
                for i, pitch in enumerate(pitches):
                    letter, alter, octave = spell(pitch)
                    stop = pitch in tied[hand]
                    ties = ('<tie type="stop"/>' if stop else '')+('<tie type="start"/>' if onward else '')
                    marks = ties.replace('<tie ', '<tied ')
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
