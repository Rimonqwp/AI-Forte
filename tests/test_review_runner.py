"""The optional review command must preserve raw results and describe work honestly."""
import copy
import hashlib
import json
import subprocess
import sys
import wave
from pathlib import Path
from types import ModuleType, SimpleNamespace

import numpy as np
import pytest

from workbench import review_runner as runner
from workbench import seam_review
from workbench import vocals


def note(pitch, start, end, instrument='voice', **extra):
    return dict(pitch=pitch, start=start, end=end, instrument=instrument, **extra)


def write_wave(path, frequency=220.):
    rate = 8000
    samples = (np.sin(np.arange(rate*8)*2*np.pi*frequency/rate)*2000).astype('<i2')
    with wave.open(str(path), 'wb') as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(samples.tobytes())
    return path


def evidence(silent=False):
    times = np.arange(400, 601)/100
    salience = np.zeros((128, len(times)))
    if not silent:
        salience[60, :] = 1.
    return {'vocals': {'times': times, 'salience': salience, 'onsets': np.zeros_like(salience)}}


def probe_pair():
    return [[note(60, 4.56, 5.41)], [note(60, 4.59, 5.40)]]


@pytest.fixture
def source(tmp_path):
    body = {'model': 'muscriptor-large', 'version': 'test-source',
            'source_metadata': {'title': '原始转录', 'passes': ['mix', 'voice']},
            'notes': [note(60, 4.58, 4.97, id='before'),
                      note(62, 4.97, 5.01, id='glitch'), note(60, 5.01, 5.39, id='after')]}
    raw = tmp_path/'notes.json'
    raw.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding='utf-8')
    weights = tmp_path/'weights.safetensors'
    weights.write_bytes(b'test model identifier; no weights are loaded')
    audio = write_wave(tmp_path/'song.wav')
    return SimpleNamespace(body=body, raw=raw, weights=weights, audio=audio,
                           output=tmp_path/'reviewed', cache=tmp_path/'cache')


@pytest.fixture
def probes(tmp_path):
    folder = tmp_path/'external-probes'
    folder.mkdir()
    for start, notes in zip((2., 3.), probe_pair()):
        (folder/f'vocals-{start:.1f}.json').write_text(json.dumps(notes), encoding='utf-8')
    return folder


def patch_evidence(monkeypatch, data=None):
    vocal = object()
    monkeypatch.setattr(runner, '_load_vocals', lambda *args, **kwargs:
                        (vocal, 8000, {'source': 'test fixture'}))
    monkeypatch.setattr(runner, '_features', lambda *args, **kwargs:
                        evidence() if data is None else data)
    return vocal


def disallow_model(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail('A complete explicit probe set must not load the model.')
    monkeypatch.setattr(runner, '_load_model', fail)
    monkeypatch.setattr(seam_review, 'infer_review', fail)


def fresh_inference(monkeypatch, calls):
    model = object()

    def load(weights, device):
        calls.append(('load', weights, device))
        return model

    def infer(received, notes, audio, vocal_source=None, cfg=1.):
        assert received is model
        calls.append(('infer', copy.deepcopy(notes), vocal_source, cfg))
        reviewed, report = seam_review.review_seams(notes, {('vocals', 5.): probe_pair()}, evidence())
        windows = [dict(source='vocals', start=start, end=start+5, notes=prediction)
                   for start, prediction in zip((2., 3.), probe_pair())]
        return dict(report, status='applied', notes=reviewed, windows=windows)

    monkeypatch.setattr(runner, '_load_model', load)
    monkeypatch.setattr(seam_review, 'infer_review', infer)


def test_complete_explicit_probes_preserve_raw_bytes_and_metadata_without_model_loading(source, probes, monkeypatch):
    before = source.raw.read_bytes()
    patch_evidence(monkeypatch)
    disallow_model(monkeypatch)

    report = runner.run_review(source.weights, source.audio, source.raw, source.output,
                               probe_dir=probes, cache_dir=source.cache)

    derived = json.loads((source.output/'reviewed_notes.json').read_text())
    saved_report = json.loads((source.output/'model_review.json').read_text())
    assert source.raw.read_bytes() == before
    assert derived['notes'] == [source.body['notes'][0], source.body['notes'][2]]
    for key in ('model', 'version', 'source_metadata'):
        assert derived[key] == source.body[key]
    assert derived['notes'][0]['end'] == 4.97 and derived['notes'][1]['start'] == 5.01
    assert report['status'] == 'applied'
    assert report['removed_notes'] == report['changed_notes'] == 1
    assert 'notes' not in saved_report
    assert saved_report['provenance']['mode'] == 'external_probes'
    assert saved_report['provenance']['audio_sha256'] == hashlib.sha256(source.audio.read_bytes()).hexdigest()
    assert saved_report['provenance']['raw_notes_sha256'] == hashlib.sha256(before).hexdigest()
    assert saved_report['provenance']['pipeline']
    encoded = json.dumps(saved_report)
    for path in probes.glob('*.json'):
        assert path.name in encoded and hashlib.sha256(path.read_bytes()).hexdigest() in encoded


def test_no_candidates_writes_an_unchanged_derived_result_without_loading_or_separating(source, monkeypatch):
    source.body['notes'] = [note(60, 1., 2.)]
    source.raw.write_text(json.dumps(source.body))
    before = source.raw.read_bytes()

    def fail(*args, **kwargs):
        pytest.fail('No candidate needs model, separation, or audio features.')
    for name in ('_load_model', '_load_vocals', '_features'):
        monkeypatch.setattr(runner, name, fail)

    report = runner.run_review(source.weights, source.audio, source.raw, source.output)

    assert report['status'] == 'not_needed'
    assert report['changed_notes'] == report['removed_notes'] == 0
    assert source.raw.read_bytes() == before
    assert json.loads((source.output/'reviewed_notes.json').read_text())['notes'] == source.body['notes']


@pytest.mark.parametrize('mode', ['missing', 'invalid_json', 'invalid_notes'])
def test_an_incomplete_or_invalid_external_probe_set_runs_fresh_inference_instead(source, probes, monkeypatch, mode):
    target = probes/'vocals-3.0.json'
    if mode == 'missing':
        target.unlink()
    elif mode == 'invalid_json':
        target.write_text('{broken')
    else:
        target.write_text(json.dumps([{'pitch': 60}]))
    vocal = patch_evidence(monkeypatch)
    calls = []
    fresh_inference(monkeypatch, calls)

    report = runner.run_review(source.weights, source.audio, source.raw, source.output,
                               probe_dir=probes, cfg=.7, device='cpu')

    assert [entry[0] for entry in calls] == ['load', 'infer']
    assert calls[1][1] == source.body['notes']
    assert calls[1][2] == (vocal, 8000) and calls[1][3] == .7
    assert report['provenance']['mode'] == 'model_inference'
    assert report['status'] == 'applied' and report['removed_notes'] == 1


@pytest.mark.parametrize('data', [{}, evidence(silent=True)])
def test_probe_predictions_without_usable_audio_are_unavailable_and_leave_raw_notes(source, probes, monkeypatch, data):
    patch_evidence(monkeypatch, data)
    disallow_model(monkeypatch)

    report = runner.run_review(source.weights, source.audio, source.raw, source.output, probe_dir=probes)

    assert report['status'] == 'unavailable'
    assert report['changed_notes'] == report['removed_notes'] == 0
    assert json.loads((source.output/'reviewed_notes.json').read_text())['notes'] == source.body['notes']


def test_empty_external_predictions_do_not_count_as_completed_review(source, probes, monkeypatch):
    for path in probes.glob('*.json'):
        path.write_text('[]')
    patch_evidence(monkeypatch)
    disallow_model(monkeypatch)

    report = runner.run_review(source.weights, source.audio, source.raw, source.output, probe_dir=probes)

    assert report['status'] == 'unavailable' and report['reviewed_candidates'] == 0
    assert report['changed_notes'] == 0
    assert json.loads((source.output/'reviewed_notes.json').read_text())['notes'] == source.body['notes']


def test_an_inference_report_without_its_probe_windows_cannot_claim_applied_changes(source, monkeypatch):
    patch_evidence(monkeypatch)
    monkeypatch.setattr(runner, '_load_model', lambda *args: object())
    monkeypatch.setattr(seam_review, 'infer_review', lambda *args, **kwargs: {
        'status': 'applied', 'notes': [source.body['notes'][0], source.body['notes'][2]],
        'changed_notes': 1, 'removed_notes': 1, 'changes': [{'index': 1}], 'windows': [],
    })

    report = runner.run_review(source.weights, source.audio, source.raw, source.output, device='cpu')

    assert report['status'] == 'unavailable'
    assert report['changed_notes'] == report['removed_notes'] == 0
    assert not report['changes']
    assert json.loads((source.output/'reviewed_notes.json').read_text())['notes'] == source.body['notes']


def test_a_failed_fresh_inference_is_not_relabelled_as_successful_external_review(source, probes, monkeypatch):
    (probes/'vocals-3.0.json').unlink()
    patch_evidence(monkeypatch)
    monkeypatch.setattr(runner, '_load_model', lambda *args: object())

    def fail(*args, **kwargs):
        raise RuntimeError('model inference failed')
    monkeypatch.setattr(seam_review, 'infer_review', fail)
    before = source.raw.read_bytes()

    try:
        report = runner.run_review(source.weights, source.audio, source.raw, source.output, probe_dir=probes)
    except RuntimeError as exc:
        assert 'model inference failed' in str(exc)
    else:
        assert report['status'] == 'unavailable' and report['changed_notes'] == 0
        assert report.get('error') or report.get('errors')
        assert json.loads((source.output/'reviewed_notes.json').read_text())['notes'] == source.body['notes']
    assert source.raw.read_bytes() == before


@pytest.mark.parametrize('filename', ['reviewed_notes.json', 'model_review.json'])
def test_existing_derived_files_are_not_overwritten(source, monkeypatch, filename):
    source.output.mkdir()
    path = source.output/filename
    path.write_bytes(b'previous approved version')
    disallow_model(monkeypatch)

    with pytest.raises((FileExistsError, ValueError)):
        runner.run_review(source.weights, source.audio, source.raw, source.output)

    assert path.read_bytes() == b'previous approved version'
    assert list(source.output.iterdir()) == [path]


def test_input_named_like_the_derived_output_is_never_overwritten(source, monkeypatch):
    raw = source.raw.with_name('reviewed_notes.json')
    source.raw.rename(raw)
    original = raw.read_bytes()
    disallow_model(monkeypatch)

    with pytest.raises((FileExistsError, ValueError)):
        runner.run_review(source.weights, source.audio, raw, raw.parent)

    assert raw.read_bytes() == original


def test_mps_model_loading_uses_cpu_float16_before_moving_modules(monkeypatch):
    calls = []
    with_device = SimpleNamespace(device='cpu')
    without_device = SimpleNamespace()

    class Network:
        def to(self, device):
            calls.append(('move', str(device)))
            return self

        def modules(self):
            return [with_device, without_device]

    model = SimpleNamespace(_model=Network(), _device='cpu')

    class TranscriptionModel:
        @staticmethod
        def load_model(weights, **kwargs):
            calls.append(('load', weights, kwargs))
            assert str(kwargs.get('device')) == 'cpu'
            assert str(kwargs.get('dtype')) in ('float16', 'torch.float16')
            return model

    torch = ModuleType('torch')
    torch.device = lambda value: value
    torch.float16 = 'float16'
    torch.backends = SimpleNamespace(mps=SimpleNamespace(is_available=lambda: True))
    torch.cuda = SimpleNamespace(is_available=lambda: False)
    torch.mps = SimpleNamespace(empty_cache=lambda: None)
    muscriptor = ModuleType('muscriptor')
    muscriptor.TranscriptionModel = TranscriptionModel
    monkeypatch.setitem(sys.modules, 'torch', torch)
    monkeypatch.setitem(sys.modules, 'muscriptor', muscriptor)

    result = runner._load_model('test-weights', 'mps')

    assert result is model
    assert calls[0][0] == 'load' and calls[1] == ('move', 'mps')
    assert str(model._device) == str(with_device.device) == 'mps'
    assert not hasattr(without_device, 'device')


def fake_tensor_module(monkeypatch):
    class Tensor:
        def __init__(self, value):
            self.value = np.asarray(value, dtype=np.float32)

        def cpu(self):
            return self

        def numpy(self):
            return self.value

        def detach(self):
            return self

    torch = ModuleType('torch')
    torch.from_numpy = Tensor
    torch.device = lambda value: value
    monkeypatch.setitem(sys.modules, 'torch', torch)
    return Tensor


def test_vocal_cache_requires_a_known_signature_and_is_not_reused_for_another_song(source, monkeypatch):
    Tensor = fake_tensor_module(monkeypatch)
    calls = []

    def separate(audio, device):
        calls.append((str(audio), str(device)))
        return Tensor(np.full((1, 8000*8), .1*len(calls))), 8000
    monkeypatch.setattr(vocals, 'separate', separate)
    source.cache.mkdir()
    write_wave(source.cache/'vocals.wav', frequency=660.)  # Unknown source, no signature.
    digest = hashlib.sha256(source.audio.read_bytes()).hexdigest()

    first, first_rate, _ = runner._load_vocals(source.audio, 'cpu', source.cache, digest)
    second, second_rate, _ = runner._load_vocals(source.audio, 'cpu', source.cache, digest)

    assert len(calls) == 1 and first_rate == second_rate == 8000
    assert np.allclose(first.cpu().numpy(), second.cpu().numpy(), atol=1e-4)
    another_song = write_wave(source.audio.with_name('another-song.wav'), frequency=330.)
    other_digest = hashlib.sha256(another_song.read_bytes()).hexdigest()
    third, _, _ = runner._load_vocals(another_song, 'cpu', source.cache, other_digest)
    assert len(calls) == 2
    assert not np.allclose(first.cpu().numpy(), third.cpu().numpy())


def test_an_explicit_vocal_audio_file_is_read_without_separation_and_its_hash_is_recorded(source, monkeypatch):
    fake_tensor_module(monkeypatch)
    vocal_audio = write_wave(source.audio.with_name('known-vocals.wav'), frequency=330.)

    def fail(*args, **kwargs):
        pytest.fail('An explicit known vocal audio file should not be separated again.')
    monkeypatch.setattr(vocals, 'separate', fail)
    digest = hashlib.sha256(source.audio.read_bytes()).hexdigest()

    waveform, rate, provenance = runner._load_vocals(source.audio, 'cpu', source.cache, digest,
                                                    vocal_audio=vocal_audio)

    assert rate == 8000 and waveform.cpu().numpy().shape == (1, 64000)
    encoded = json.dumps(provenance)
    assert vocal_audio.name in encoded
    assert hashlib.sha256(vocal_audio.read_bytes()).hexdigest() in encoded


def test_cli_accepts_paths_and_optional_arguments_without_loading_weights_when_no_candidates_exist(source):
    source.body['notes'] = [note(60, 1., 2.)]
    source.raw.write_text(json.dumps(source.body))
    before = source.raw.read_bytes()
    command = [sys.executable, '-m', 'workbench.review_runner', str(source.weights), str(source.audio),
               str(source.raw), str(source.output), '--probe-dir', str(source.output/'unused-probes'),
               '--vocal-audio', str(source.audio), '--cache-dir', str(source.cache), '--cfg', '.8', '--device', 'cpu']

    completed = subprocess.run(command, cwd=Path(__file__).resolve().parents[1], capture_output=True,
                               text=True, timeout=30)

    assert completed.returncode == 0, completed.stderr
    report = json.loads((source.output/'model_review.json').read_text())
    assert report['status'] == 'not_needed' and report['removed_notes'] == 0
    assert report['provenance']['model']['loaded'] is False
    assert report['provenance']['config']['cfg_coef'] == .8
    assert source.raw.read_bytes() == before
