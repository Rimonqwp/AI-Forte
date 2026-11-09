"""MuScriptor in its own process, so a cancelled or failed run frees the model memory.

Usage: python -m workbench.transcribe_runner WEIGHTS AUDIO OUTPUT_DIR
Prints one JSON object per line: {"stage": "loaded"} then {"completed": n, "total": m}.
"""
import importlib.metadata
import json
import os
import sys
import time
from pathlib import Path


def main(weights, audio, output):
    from muscriptor import NoteEndEvent, TranscriptionModel
    from muscriptor.events import ProgressEvent

    output = Path(output)
    started = time.time()
    model = TranscriptionModel.load_model(weights)
    print(json.dumps({'stage': 'loaded', 'seconds': round(time.time()-started, 1)}), flush=True)
    started = time.time()
    events = []
    for event in model.transcribe(audio, cfg_coef=float(os.environ.get('MUSCRIPTOR_CFG', '1'))):
        events.append(event)
        if isinstance(event, ProgressEvent):
            print(json.dumps({'completed': event.completed, 'total': event.total}), flush=True)
    notes = [{'start': e.start_event.start_time, 'end': e.end_time, 'pitch': e.start_event.pitch,
              'instrument': e.start_event.instrument} for e in events if isinstance(e, NoteEndEvent)]
    body = {'model': 'muscriptor-large', 'version': importlib.metadata.version('muscriptor'),
            'elapsed_seconds': round(time.time()-started, 1), 'notes': notes}
    partial = output/'notes.json.part'
    partial.write_text(json.dumps(body), encoding='utf-8')
    (output/'muscriptor.mid').write_bytes(model.events_to_midi_bytes(iter(events)))
    os.replace(partial, output/'notes.json')
    print(json.dumps({'stage': 'done', 'notes': len(notes)}), flush=True)


if __name__ == '__main__':
    main(*sys.argv[1:4])
