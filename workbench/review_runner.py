"""Append a traceable seam review without changing the original transcription.

python -m workbench.review_runner WEIGHTS AUDIO RAW_NOTES OUTPUT
    [--probe-dir DIRECTORY] [--vocal-audio VOCALS.wav] [--cache-dir DIRECTORY]

External probes are only read when explicitly requested. Their original model settings
are unknown; the report distinguishes this from inference performed by this command.
"""
import argparse
import copy
import gc
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

import numpy as np

from . import seam_review, timing, vocals

VERSION = 1
OFFSETS = (3., 2.)


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _package(name):
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _emit(stage, **details):
    print(json.dumps(dict(stage=stage, **details), ensure_ascii=False), flush=True)


def _device_name(requested=None):
    os.environ.setdefault('PYTORCH_ENABLE_MPS_FALLBACK', '1')
    import torch
    if requested is not None:
        return str(requested)
    return ('mps' if torch.backends.mps.is_available()
            else 'cuda' if torch.cuda.is_available() else 'cpu')


def _load_model(weights, device):
    """Avoid the float32 checkpoint plus MPS copy peak on a 16 GB Mac."""
    os.environ.setdefault('PYTORCH_ENABLE_MPS_FALLBACK', '1')
    import torch
    from muscriptor import TranscriptionModel
    if str(device) != 'mps':
        return TranscriptionModel.load_model(str(weights), device=str(device))
    model = TranscriptionModel.load_model(str(weights), device='cpu', dtype='float16')
    model._model.to('mps')
    model._device = torch.device('mps')
    for module in model._model.modules():
        if hasattr(module, 'device'):
            module.device = torch.device('mps')
    return model


def _read_vocals(path):
    import soundfile as sf
    import torch
    wave, rate = sf.read(str(path), dtype='float32', always_2d=True)
    if not np.isfinite(wave).all():
        raise ValueError('Vocal audio contains non-finite samples.')
    return torch.from_numpy(wave.T.copy()), rate


def _load_vocals(audio, device, cache_dir, audio_sha, vocal_audio=None):
    if vocal_audio is not None:
        path = Path(vocal_audio).resolve()
        wave, rate = _read_vocals(path)
        return wave, rate, {'source': 'explicit_vocal_audio', 'path': str(path),
                            'sha256': _sha256(path), 'source_match': 'caller_supplied'}

    signature = {'audio_sha256': audio_sha, 'separator': 'htdemucs',
                 'demucs_version': _package('demucs'), 'device': str(device),
                 'separation_code_sha256': _sha256(vocals.__file__)}
    folder = None
    if cache_dir is not None:
        key = hashlib.sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest()[:16]
        folder = Path(cache_dir)/f'{audio_sha[:24]}-{key}'
        manifest_path, cached = folder/'manifest.json', folder/'vocals.wav'
        if manifest_path.is_file() and cached.is_file():
            try:
                manifest = json.loads(manifest_path.read_text())
                if manifest.get('signature') == signature and manifest.get('vocals_sha256') == _sha256(cached):
                    wave, rate = _read_vocals(cached)
                    return wave, rate, {'source': 'verified_cache', 'path': str(cached.resolve()),
                                        'sha256': manifest['vocals_sha256'], 'signature': signature}
            except (ValueError, OSError):
                pass

    _emit('separating', device=str(device))
    wave, rate = vocals.separate(str(audio), device)
    provenance = {'source': 'separated_this_run', 'signature': signature}
    if folder is not None:
        import soundfile as sf
        folder.mkdir(parents=True, exist_ok=True)
        cached, partial = folder/'vocals.wav', folder/'vocals.part'
        sf.write(str(partial), wave.cpu().numpy().T, rate, format='WAV', subtype='FLOAT')
        partial.replace(cached)
        checksum = _sha256(cached)
        temporary = folder/'manifest.part'
        temporary.write_text(json.dumps({'signature': signature, 'vocals_sha256': checksum}, indent=2))
        temporary.replace(folder/'manifest.json')
        provenance.update(path=str(cached.resolve()), sha256=checksum)
    return wave, rate, provenance


def _features(audio, vocal_source, requested):
    import soundfile as sf
    result = {}
    stems = {stem for stem, _ in requested}
    if 'accompaniment' in stems:
        wave, rate = sf.read(str(audio), dtype='float32', always_2d=True)
        result['accompaniment'] = timing.audio_features(wave, rate)
    if 'vocals' in stems and vocal_source is not None:
        wave, rate = vocal_source
        result['vocals'] = timing.audio_features(wave.cpu().numpy().T, rate)
    return result


def _valid_note(note):
    return (isinstance(note, dict) and isinstance(note.get('instrument'), str)
            and isinstance(note.get('pitch'), int) and 0 <= note['pitch'] <= 127
            and all(isinstance(note.get(k), (int, float)) and math.isfinite(note[k]) for k in ('start', 'end'))
            and 0 <= note['start'] < note['end'])


def _external_probes(folder, requested):
    """All-or-nothing: never mix partial external results with fresh inference."""
    probes, windows, files, errors = {}, [], [], []
    for stem, boundary in requested:
        predictions = []
        for offset in OFFSETS:
            start = boundary-offset
            path = Path(folder)/f'{stem}-{start:.1f}.json'
            try:
                data = json.loads(path.read_text())
                notes = data.get('notes') if isinstance(data, dict) else data
                if not isinstance(notes, list) or not all(_valid_note(n) for n in notes):
                    raise ValueError('Expected absolute-time note objects.')
                if any(n['start'] < start-.1 or n['end'] > start+5.1 for n in notes):
                    raise ValueError('Probe times are outside the requested absolute window.')
            except (OSError, ValueError, TypeError) as exc:
                errors.append({'path': str(path), 'error': str(exc)})
                continue
            predictions.append(notes)
            windows.append({'source': stem, 'start': start, 'end': start+5, 'notes': notes})
            files.append({'path': str(path.resolve()), 'sha256': _sha256(path)})
        probes[(stem, boundary)] = predictions
    return (probes, windows, files, errors) if not errors else (None, [], [], errors)


def _window_probes(windows, requested):
    return {(stem, boundary): [w['notes'] for offset in OFFSETS for w in windows
                               if w.get('source') == stem and abs(w.get('start', -100)-(boundary-offset)) < 1e-5]
            for stem, boundary in requested}


def _reviewable(notes, candidates, probes, evidence):
    checked = 0
    for candidate in candidates:
        n = notes[candidate['index']]
        stem = 'vocals' if n['instrument'] == 'voice' else 'accompaniment'
        pair = probes.get((stem, candidate['boundary']), [])
        if len(pair) != 2 or not all(any(p['instrument'] == n['instrument']
                and p['start'] <= n['end']+.03 and p['end'] >= n['start']-.03 for p in prediction) for prediction in pair):
            continue
        data = evidence.get(stem)
        if data is None:
            continue
        times = np.asarray(data['times'])
        mask = (times >= n['start']) & (times <= n['end'])
        if mask.sum() < 2:
            continue
        energy = np.asarray(data['salience'])[:, mask]
        if energy.size and np.isfinite(energy).all() and float(energy.max()) > 1e-6:
            checked += 1
    return checked


def _pipeline_provenance():
    folder = Path(__file__).resolve().parent
    sources = {name: _sha256(folder/name) for name in ('review_runner.py', 'seam_review.py', 'timing.py', 'vocals.py')}
    try:
        revision = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=folder, capture_output=True,
                                  text=True, timeout=3, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        revision = None
    return {'runner_version': VERSION, 'seam_review_version': seam_review.VERSION,
            'audio_features_version': timing.VERSION, 'git_revision': revision, 'source_sha256': sources}


def run_review(weights, audio, raw_notes, output, *, probe_dir=None, cache_dir=None,
               vocal_audio=None, cfg=1., device=None):
    started = time.perf_counter()
    audio, raw_notes, output = Path(audio), Path(raw_notes), Path(output)
    destinations = [output/'reviewed_notes.json', output/'model_review.json']
    if any(path.resolve() in {raw_notes.resolve(), audio.resolve()} or path.exists() for path in destinations):
        raise FileExistsError('Review output must be new; original files and existing results are never overwritten.')
    if not math.isfinite(cfg) or cfg <= 0:
        raise ValueError('cfg must be a finite positive number.')
    body = json.loads(raw_notes.read_text())
    if not isinstance(body, dict) or not isinstance(body.get('notes'), list) or not all(_valid_note(n) for n in body['notes']):
        raise ValueError('RAW_NOTES must contain a notes list with valid absolute-time notes.')
    notes = body['notes']
    candidates = seam_review.boundary_candidates(notes)
    audio_sha = _sha256(audio)
    weights_path = Path(weights).expanduser()
    provenance = {'audio': str(audio.resolve()), 'audio_sha256': audio_sha,
                  'raw_notes': str(raw_notes.resolve()), 'raw_notes_sha256': _sha256(raw_notes),
                  'raw_model': {k: body.get(k) for k in ('model', 'version')},
                  'model': {'requested_weights': str(weights), 'installed_version': _package('muscriptor'), 'loaded': False},
                  'config': {'cfg_coef': cfg, 'use_sampling': False, 'prelude_forcing': True,
                             'window_seconds': 5., 'offsets': list(OFFSETS)},
                  'pipeline': _pipeline_provenance()}
    if weights_path.is_file():
        provenance['model'].update(path=str(weights_path.resolve()), sha256=_sha256(weights_path))
    requested = sorted({('vocals' if notes[c['index']]['instrument'] == 'voice' else 'accompaniment', c['boundary'])
                        for c in candidates})
    report = {'version': seam_review.VERSION, 'method': 'two-shifted-contexts-and-audio',
              'candidate_notes': len(candidates), 'changed_notes': 0, 'removed_notes': 0,
              'changes': [], 'uncertain': [], 'windows': [], 'reviewed_candidates': 0,
              'requested_windows': 2*len(requested), 'completed_windows': 0}
    reviewed = copy.deepcopy(notes)
    if not candidates:
        provenance['mode'] = 'not_needed'
        provenance['config']['scope'] = 'not_used'
        report['status'] = 'not_needed'
    else:
        probes, windows, probe_files, probe_errors = (None, [], [], [])
        if probe_dir is not None:
            probes, windows, probe_files, probe_errors = _external_probes(probe_dir, requested)
            provenance['external_probe_directory'] = str(Path(probe_dir).resolve())
            if probe_errors:
                provenance['external_probe_errors'] = probe_errors
                _emit('external_probes_incomplete', missing_or_invalid=len(probe_errors))
        chosen = _device_name(device)
        source = None
        if any(stem == 'vocals' for stem, _ in requested):
            wave, rate, source_info = _load_vocals(audio, chosen, cache_dir, audio_sha, vocal_audio=vocal_audio)
            source = (wave, rate)
            provenance['vocal_audio'] = source_info
        evidence = _features(audio, source, requested)
        if probes is not None:
            provenance.update(mode='external_probes', external_probes=probe_files)
            provenance['config']['scope'] = 'requested_only_external_settings_unverified'
            provenance['model']['external_probe_model_settings'] = 'not_verified'
            _emit('external_probes', windows=len(windows))
            reviewed, report = seam_review.review_seams(notes, probes, evidence)
            report['windows'] = windows
        else:
            provenance['mode'] = 'model_inference'
            provenance['config']['scope'] = 'applied_this_run'
            provenance['config']['device'] = chosen
            gc.collect()
            if chosen == 'mps':
                import torch
                torch.mps.empty_cache()
            _emit('loading_model', device=chosen)
            model = _load_model(weights, chosen)
            provenance['model']['loaded'] = True
            _emit('model_loaded', device=chosen)
            inferred_at = time.perf_counter()
            inferred = seam_review.infer_review(model, notes, audio, source, cfg=cfg)
            reviewed = inferred['notes']
            report = {key: value for key, value in inferred.items() if key != 'notes'}
            windows = report.get('windows', [])
            probes = _window_probes(windows, requested)
            provenance['model']['inference_seconds'] = round(time.perf_counter()-inferred_at, 3)
            del model
        checked = _reviewable(notes, candidates, probes, evidence)
        report.update(reviewed_candidates=checked, requested_windows=2*len(requested),
                      completed_windows=len(windows), status='applied' if checked else 'unavailable')
        if not checked:
            reviewed = copy.deepcopy(notes)
            report.update(changed_notes=0, removed_notes=0, changes=[],
                          reason='没有同时具备双窗口预测和非静音音频证据的候选音，保留原转录。')
    report['provenance'] = provenance
    report['elapsed_seconds'] = round(time.perf_counter()-started, 3)
    updated = copy.deepcopy(body)
    updated['notes'] = reviewed
    output.mkdir(parents=True, exist_ok=True)
    for path, data in zip(destinations, (updated, report)):
        # Exclusive creation protects existing versions even if a second runner races us.
        with path.open('x', encoding='utf-8') as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write('\n')
    _emit('done', status=report['status'], removed_notes=report['removed_notes'], output=str(output))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('weights', 'audio', 'raw_notes', 'output'):
        parser.add_argument(name)
    parser.add_argument('--probe-dir', help='Explicit external absolute-time probe JSON directory; all requested windows must be present.')
    parser.add_argument('--vocal-audio', help='Explicit already-separated vocals WAV; caller supplies the source association.')
    parser.add_argument('--cache-dir', default=os.environ.get('WORKBENCH_REVIEW_CACHE'),
                        help='Verified vocal cache root (or WORKBENCH_REVIEW_CACHE).')
    parser.add_argument('--cfg', type=float, default=float(os.environ.get('MUSCRIPTOR_CFG', '1')))
    parser.add_argument('--device', choices=('cpu', 'mps', 'cuda'))
    args = parser.parse_args(argv)
    try:
        run_review(**vars(args))
    except Exception as exc:
        print(json.dumps({'stage': 'failed', 'error': str(exc)}, ensure_ascii=False), file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
