"""The stable identity of one publishable score, shared by the workbench and the catalogue.

Two scores are the same version exactly when they put the same notes on the page. What only changes how a
score is heard or shown (audio offset, beat times, note provenance, lyrics) stays out of the identity.
Standard library only: both services import this file.
"""
import json
from hashlib import sha256

GUITAR_FIELDS = ('capo', 'bars', 'bpm', 'chords')
GUITAR_EVENT = ('step', 'string', 'fret', 'pitch', 'steps', 'role', 'tech', 'vibrato', 'strum', 'strum_order', 'strum_steps')
PIANO_FIELDS = ('mode', 'level_id', 'bars', 'bpm', 'fifths', 'chords')
PIANO_NOTE = ('step', 'steps', 'pitch', 'hand', 'role', 'velocity')
PIANO_PEDAL = ('step', 'steps')
VERSION_ID = r'^(?:guitar|piano)-[0-9a-f]{32}$'


def _clean(value):
    """One spelling per value: 128 and 128.0 agree, absent and default agree, order of keys does not matter."""
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value or None
    if isinstance(value, (int, float)):
        number = round(float(value), 4)
        return int(number) if number.is_integer() else number
    if isinstance(value, dict):
        items = {key: _clean(item) for key, item in value.items()}
        return {key: item for key, item in items.items() if item is not None} or None
    return [_clean(item) for item in value] or None


def _rows(items, fields):
    rows = [[_clean(item.get(field)) for field in fields] for item in items or []]
    return sorted(rows, key=lambda row: json.dumps(row))


def version_id(score):
    """'guitar-…' or 'piano-…' for a stored tab, a request body or a published score."""
    if score.get('format') == 'piano-score-v1':
        kind, fields = 'piano', PIANO_FIELDS
        content = {'notes': _rows(score.get('notes'), PIANO_NOTE), 'pedals': _rows(score.get('pedals'), PIANO_PEDAL),
                   'expression': _clean(score.get('expression'))}
    else:
        kind, fields = 'guitar', GUITAR_FIELDS
        content = {'events': _rows(score.get('events'), GUITAR_EVENT)}
    content.update({field: _clean(score.get(field)) for field in fields})
    text = json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return f'{kind}-{sha256(text.encode()).hexdigest()[:32]}'
