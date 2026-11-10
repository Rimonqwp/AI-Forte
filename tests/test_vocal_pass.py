"""The vocal pass in workbench/transcribe_runner.py, with stand-ins for MuScriptor and Demucs."""
import json
import sys
import types
from dataclasses import dataclass

import pytest

from workbench import transcribe_runner, vocals


@dataclass
class Start:
    index: int
    start_time: float
    pitch: int
    instrument: str


@dataclass
class End:
    start_event: Start
    start_event_index: int
    end_time: float


@dataclass
class Progress:
    completed: int
    total: int


def stream(notes):
    """Start/end events like MuScriptor's, with progress after each note."""
    events = []
    for i, (start, pitch, instrument) in enumerate(notes):
        s = Start(i, start, pitch, instrument)
        events += [s, End(s, i, start+.4), Progress(i+1, len(notes))]
    return events


MIX = [(1.0, 67, 'acoustic_piano'), (1.0, 48, 'acoustic_piano'), (2.0, 69, 'flutes'), (2.5, 36, 'drums'), (3.0, 72, 'voice')]
SUNG = [(1.03, 67, 'voice'), (2.0, 69, 'voice'), (3.5, 71, 'voice')]


@pytest.fixture
def fake(monkeypatch):
    calls = []

    class Model:
        _device = 'cpu'

        def transcribe(self, source, cfg_coef=1., instruments=None):
            calls.append((source, instruments))
            return iter(stream(SUNG if instruments == ['voice'] else MIX))

        def events_to_midi_bytes(self, events):
            notes = {}
            for e in events:
                if isinstance(e, Start):
                    assert e.index not in notes  # Every note is closed before an index is reused.
                    notes[e.index] = e
                elif isinstance(e, End):
                    s = notes.pop(e.start_event_index)
                    calls.append(('midi', s.pitch, s.instrument))
            return b'MThd'

    module = types.ModuleType('muscriptor')
    module.NoteStartEvent, module.NoteEndEvent = Start, End
    module.TranscriptionModel = types.SimpleNamespace(load_model=lambda weights: Model())
    events = types.ModuleType('muscriptor.events')
    events.ProgressEvent = Progress
    monkeypatch.setitem(sys.modules, 'muscriptor', module)
    monkeypatch.setitem(sys.modules, 'muscriptor.events', events)
    monkeypatch.setattr(transcribe_runner.importlib.metadata, 'version', lambda name: '0.4.0')
    monkeypatch.setattr(vocals, 'available', lambda: True)
    monkeypatch.setattr(vocals, 'separate', lambda audio, device: ('vocal-waveform', 44100))
    return calls


def test_sung_notes_replace_the_mislabelled_singing(tmp_path, fake, capsys):
    transcribe_runner.main('w', 'song.wav', tmp_path)
    body = json.loads((tmp_path/'notes.json').read_text())
    notes = [(n['start'], n['pitch'], n['instrument']) for n in body['notes']]
    # The piano and flute copies of sung notes and the mix pass's own voice note are gone; the low piano
    # note and the drums stay.
    assert notes == [(1.0, 48, 'acoustic_piano'), (1.03, 67, 'voice'), (2.0, 69, 'voice'), (2.5, 36, 'drums'), (3.5, 71, 'voice')]
    assert body['vocal_pass']['relabelled'] == {'acoustic_piano': 1, 'flutes': 1} and body['vocal_pass']['sung_notes'] == 3
    assert fake[1] == (('vocal-waveform', 44100), ['voice'])
    assert sorted(c[1:] for c in fake if c[0] == 'midi') == sorted((p, i) for _, p, i in notes)
    lines = [json.loads(l) for l in capsys.readouterr().out.splitlines()]
    progress = [(l['completed'], l['total']) for l in lines if 'total' in l]
    assert progress[0] == (1, 10) and progress[-1] == (8, 8) and {'stage': 'separating'} in lines


def test_without_demucs_the_mix_pass_is_kept(tmp_path, fake, monkeypatch):
    monkeypatch.setattr(vocals, 'available', lambda: False)
    transcribe_runner.main('w', 'song.wav', tmp_path)
    body = json.loads((tmp_path/'notes.json').read_text())
    assert len(body['notes']) == len(MIX) and body['vocal_pass'] == {'skipped': '没有安装 Demucs'}


def test_transcriptions_from_before_the_vocal_pass_are_made_again(tmp_path):
    from workbench import jobs
    store = jobs.Store(tmp_path)
    runner = type('R', (), {'store': store, 'cancelled': set(), 'keys': {}, 'relay_keys': dict, 'process': None})()
    video = {'video_id': 'abc', 'title': 't', 'thumbnail': '', 'suggestion': {'title': 't', 'artist': 'a'}}
    old = jobs.new_job(store, video, {'instrument': 'guitar', 'arranger': 'rules'})
    out = store.folder(old['id'])/'transcription'
    out.mkdir(parents=True)
    (out/'muscriptor.mid').write_bytes(b'MThd')
    (out/'notes.json').write_text(json.dumps({'notes': []}))
    paths = ['transcription/notes.json', 'transcription/muscriptor.mid']
    new = jobs.new_job(store, video, {'instrument': 'guitar', 'arranger': 'rules'})
    assert jobs.Pipeline(runner, new['id']).reuse('abc', paths, jobs.with_vocal_pass) is None
    (out/'notes.json').write_text(json.dumps({'notes': [], 'vocal_pass': {'sung_notes': 3}}))
    assert jobs.Pipeline(runner, new['id']).reuse('abc', paths, jobs.with_vocal_pass) == old['id']
