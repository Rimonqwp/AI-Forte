"""MuScriptor in its own process, so a cancelled or failed run frees the model memory.

Usage: python -m workbench.transcribe_runner WEIGHTS AUDIO OUTPUT_DIR
Prints one JSON object per line: {"stage": "loaded"} then {"completed": n, "total": m}. With the vocal pass
(workbench/vocals.py; on when Demucs is installed, MUSCRIPTOR_VOCAL_PASS=0 turns it off) the total counts
both passes, with {"stage": "separating"} in between.
"""
import importlib.metadata
import json
import os
import sys
import time
from pathlib import Path

try:
    from . import vocals
except ImportError:  # A worker copy without vocals.py.
    vocals = None


def main(weights, audio, output):
    from muscriptor import NoteEndEvent, NoteStartEvent, TranscriptionModel
    from muscriptor.events import ProgressEvent

    output = Path(output)
    started = time.time()
    model = TranscriptionModel.load_model(weights)
    print(json.dumps({'stage': 'loaded', 'seconds': round(time.time()-started, 1)}), flush=True)
    started = time.time()
    cfg = float(os.environ.get('MUSCRIPTOR_CFG', '1'))
    vocal = os.environ.get('MUSCRIPTOR_VOCAL_PASS', '1') != '0' and vocals is not None and vocals.available()
    passes = 2 if vocal else 1

    def run(source, offset=0, **options):
        events = []
        for event in model.transcribe(source, cfg_coef=cfg, **options):
            events.append(event)
            if isinstance(event, ProgressEvent):
                total = offset+event.total if offset else event.total*passes  # Both passes cover the same audio.
                print(json.dumps({'completed': offset+event.completed, 'total': total}), flush=True)
        return events

    def notes_of(events):
        return [{'start': e.start_event.start_time, 'end': e.end_time, 'pitch': e.start_event.pitch,
                 'instrument': e.start_event.instrument} for e in events if isinstance(e, NoteEndEvent)]

    events = run(audio)
    notes = notes_of(events)
    body = {'model': 'muscriptor-large', 'version': importlib.metadata.version('muscriptor')}
    if vocal:
        print(json.dumps({'stage': 'separating'}), flush=True)
        began = time.time()
        segments = max([e.total for e in events if isinstance(e, ProgressEvent)] or [0])
        wav, rate = vocals.separate(audio, model._device)
        separated = time.time()-began
        sung_events = run((wav, rate), offset=segments, instruments=['voice'])
        sung = notes_of(sung_events)
        dropped = vocals.duplicates(notes, sung)
        ends = [e for e in events if isinstance(e, NoteEndEvent)]  # Same order as notes.
        gone = {ends[i].start_event_index for i in dropped}
        kept = [e for e in events if not (isinstance(e, NoteStartEvent) and e.index in gone)
                and not (isinstance(e, NoteEndEvent) and e.start_event_index in gone)]
        body['vocal_pass'] = {**vocals.summary(notes, sung, dropped), 'separate_seconds': round(separated, 1),
                              'seconds': round(time.time()-began, 1)}
        notes = [n for i, n in enumerate(notes) if i not in dropped]+sung
        notes.sort(key=lambda n: (n['start'], n['pitch']))
        events = kept+sung_events  # The mix pass has closed all its notes, so the indexes cannot collide.
    elif vocals is None or not vocals.available():
        body['vocal_pass'] = {'skipped': '没有安装 Demucs'}
    body.update(elapsed_seconds=round(time.time()-started, 1), notes=notes)
    partial = output/'notes.json.part'
    partial.write_text(json.dumps(body), encoding='utf-8')
    (output/'muscriptor.mid').write_bytes(model.events_to_midi_bytes(iter(events)))
    os.replace(partial, output/'notes.json')
    print(json.dumps({'stage': 'done', 'notes': len(notes)}), flush=True)


if __name__ == '__main__':
    main(*sys.argv[1:4])
