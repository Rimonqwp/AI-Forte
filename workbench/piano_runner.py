"""Piano transcription on the workbench's existing Cloud Run GPU job (never on this Mac).

workbench/piano_cloud.py uploads this file beside the song and starts one execution of the MuScriptor job
whose arguments run it in the unchanged image. One GPU start makes everything a piano score needs:

  notes.json, muscriptor.mid   MuScriptor over the whole mix with its vocal pass (RUN_MUSCRIPTOR=1)
  piano.json                   Transkun over the htdemucs_6s piano stem and over the mix: notes with
                               velocity, sustain pedal, and how much of the sound each stem carries
  piano-stem.mid, piano-mix.mid

Transkun, its few dependencies and the htdemucs_6s weights are fetched once and kept in the bucket under
models/piano/; later runs read them from there. Standalone on purpose: the image has no copy of it.
"""
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

VERSION = '2.0.1'
# Pinned, and installed without their own dependencies: the image already has torch, numpy and mido.
WHEELS = {'transkun': VERSION, 'moduleconf': '0.1.4', 'pretty_midi': '0.2.11.post0', 'six': '1.17.0',
          'importlib_resources': '7.1.0'}
MODEL_PREFIX = 'models/piano/'
DEMUCS_NAME, DEMUCS_FILE = 'htdemucs_6s', '5c90dfd2-34c22ccb.th'
WORK = Path(os.environ.get('JOB_WORK', '/tmp/work'))
SUSTAIN = 64


def install(bucket, log):
    """Install the pinned wheels from the bucket, after fetching any it lacks."""
    wheels = WORK/'wheels'
    wheels.mkdir(parents=True, exist_ok=True)
    stored = f'{MODEL_PREFIX}wheels-{VERSION}/'
    names = {blob.name.rsplit('/', 1)[-1]: blob for blob in bucket.list_blobs(prefix=stored)}
    missing = []
    for package, version in WHEELS.items():
        name = next((n for n in names if n.startswith(f'{package}-{version}-') and n.endswith('.whl')), None)
        if name:
            names[name].download_to_filename(str(wheels/name))
        else:
            missing.append(f'{package}=={version}')
    if missing:
        fetched = WORK/'fetched'
        subprocess.run([sys.executable, '-m', 'pip', 'download', '--no-deps', '--only-binary', ':all:',
                        '--disable-pip-version-check', '-d', str(fetched), *missing], check=True, stdout=log, stderr=log)
        for wheel in fetched.glob('*.whl'):
            bucket.blob(stored+wheel.name).upload_from_filename(str(wheel))
            wheel.rename(wheels/wheel.name)
    subprocess.run([sys.executable, '-m', 'pip', 'install', '--no-deps', '--no-index', '--disable-pip-version-check',
                    '--root-user-action=ignore', *map(str, sorted(wheels.glob('*.whl')))], check=True, stdout=log, stderr=log)


def separate(bucket, wav):
    """{stem: CPU tensor [channels, samples]} and the sample rate, by htdemucs_6s."""
    import torch
    cache = Path(torch.hub.get_dir())/'checkpoints'
    cache.mkdir(parents=True, exist_ok=True)
    blob = bucket.blob(MODEL_PREFIX+DEMUCS_FILE)
    local = cache/DEMUCS_FILE
    stored = blob.exists()
    if stored and not local.exists():
        blob.download_to_filename(str(local))
    from demucs.api import Separator
    separator = Separator(DEMUCS_NAME, device='cuda', shifts=0)
    _, stems = separator.separate_audio_file(str(wav))
    if not stored and local.exists():
        blob.upload_from_filename(str(local))
    return {name: wave.cpu() for name, wave in stems.items()}, separator.samplerate


def load_transkun():
    import types
    # Only Transkun's training metrics use mir_eval (and through it scipy, which the image does not have).
    sys.modules.setdefault('mir_eval', types.ModuleType('mir_eval'))
    import moduleconf
    import torch
    import transkun
    folder = Path(transkun.__file__).parent/'pretrained'
    manager = moduleconf.parseFromFile(str(folder/'2.0.conf'))
    model = manager['Model'].module.TransKun(conf=manager['Model'].config).to('cuda')
    # Tensors only: a checkpoint is data, not code to run.
    checkpoint = torch.load(folder/'2.0.pt', map_location='cuda', weights_only=True)
    model.load_state_dict(checkpoint.get('best_state_dict') or checkpoint['state_dict'], strict=False)
    return model.eval()


def transcribe(model, wave, rate, midi_path):
    """Notes (and sustain pedal spans) in seconds, also written as MIDI."""
    import soxr
    import torch
    from transkun.Data import writeMidi
    samples = wave.numpy().T.astype('float32')
    if samples.shape[1] == 1:
        samples = samples.repeat(2, axis=1)
    if rate != model.fs:
        samples = soxr.resample(samples, rate, model.fs)
    with torch.no_grad():
        found = model.transcribe(torch.from_numpy(samples.copy()).to('cuda'), discardSecondHalf=False)
    writeMidi(found).write(str(midi_path))
    notes = [{'start': round(float(n.start), 4), 'end': round(float(n.end), 4), 'pitch': int(n.pitch),
              'velocity': max(1, min(127, int(n.velocity))), 'instrument': 'piano'} for n in found if n.pitch > 0 and n.end > n.start]
    pedals = [{'start': round(float(n.start), 4), 'end': round(float(n.end), 4)}
              for n in found if n.pitch == -SUSTAIN and n.end > n.start]
    return {'notes': sorted(notes, key=lambda n: (n['start'], n['pitch'])), 'pedals': sorted(pedals, key=lambda p: p['start'])}


def stem_share(stems):
    power = {name: float((wave**2).mean()) for name, wave in stems.items()}
    total = sum(power.values()) or 1.
    return {name: round(value/total, 4) for name, value in power.items()}


def muscriptor(weights, put, log):
    process = subprocess.Popen([sys.executable, '-m', 'workbench.transcribe_runner', str(weights), str(WORK/'song.wav'), str(WORK)],
                               stdout=subprocess.PIPE, stderr=log, text=True, cwd='/srv')
    for line in process.stdout:
        log.write(line)
        log.flush()
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get('stage') == 'loaded':
            put(True, detail=None)
        elif 'total' in event:
            put(completed=event['completed'], total=event['total'])
    if process.wait() or not (WORK/'notes.json').exists():
        raise RuntimeError(f'MuScriptor exited with code {process.returncode}')


def main():
    from google.cloud import storage
    from google.cloud.storage import transfer_manager
    bucket = storage.Client().bucket(os.environ['BUCKET'])
    prefix = f"jobs/{os.environ['JOB_ID']}/"
    whole = os.environ.get('RUN_MUSCRIPTOR') == '1'
    status = {'state': 'running', 'stage': 'loading', 'completed': 0, 'total': 0, 'load_seconds': None, 'detail': 'GPU 已启动，正在准备钢琴模型'}
    sent = [0.]

    def put(force=False, **changes):
        status.update(changes)
        if force or time.time()-sent[0] >= 3:
            bucket.blob(prefix+'status.json').upload_from_string(json.dumps(status), content_type='application/json')
            sent[0] = time.time()

    started, timings, failure = time.time(), {}, []
    WORK.mkdir(parents=True, exist_ok=True)
    log = (WORK/'log.txt').open('w', encoding='utf-8')
    try:
        put(True)
        weights = WORK/'model.safetensors'
        download = None
        if whole:
            def fetch():
                try:
                    blob = bucket.blob(os.environ.get('WEIGHTS_OBJECT', 'models/muscriptor-large-fp16.safetensors'))
                    blob.reload()
                    transfer_manager.download_chunks_concurrently(blob, str(weights), chunk_size=32 << 20, max_workers=32,
                                                                  worker_type=transfer_manager.THREAD)
                except Exception as exc:
                    failure.append(exc)
            # About a minute; Transkun works meanwhile.
            download = threading.Thread(target=fetch, daemon=True)
            download.start()
        bucket.blob(prefix+'song.wav').download_to_filename(str(WORK/'song.wav'))
        mark = time.time()
        install(bucket, log)
        timings['install'] = round(time.time()-mark, 1)
        put(True, detail='正在分离钢琴声部')
        mark = time.time()
        stems, rate = separate(bucket, WORK/'song.wav')
        timings['separate'] = round(time.time()-mark, 1)
        put(True, stage='transcribing', load_seconds=round(time.time()-started, 1), detail='钢琴模型正在转录')
        mark = time.time()
        model = load_transkun()
        body = {'model': 'transkun', 'version': VERSION, 'separator': DEMUCS_NAME, 'stem_share': stem_share(stems),
                'stem': transcribe(model, stems['piano'], rate, WORK/'piano-stem.mid'),
                'mix': transcribe(model, sum(stems.values()), rate, WORK/'piano-mix.mid')}
        timings['transkun'] = round(time.time()-mark, 1)
        del model, stems
        import torch
        torch.cuda.empty_cache()
        if whole:
            put(True, detail='正在载入 MuScriptor')
            download.join()
            if failure:
                raise failure[0]
            mark = time.time()
            muscriptor(weights, put, log)
            timings['muscriptor'] = round(time.time()-mark, 1)
        body.update(timings=timings, elapsed_seconds=round(time.time()-started, 1))
        (WORK/'piano.json').write_text(json.dumps(body), encoding='utf-8')
        print(json.dumps({'timings': timings, 'stem': len(body['stem']['notes']), 'mix': len(body['mix']['notes'])}), file=log)
        log.close()
        names = ['log.txt', 'piano-stem.mid', 'piano-mix.mid', *(['muscriptor.mid', 'notes.json'] if whole else []), 'piano.json']
        for name in names:  # piano.json last: its presence means complete.
            bucket.blob(prefix+name).upload_from_filename(str(WORK/name))
        put(True, state='done', detail=None, seconds=round(time.time()-started, 1))
    except BaseException as exc:
        if not log.closed:
            traceback.print_exc(file=log)
            log.close()
        try:
            bucket.blob(prefix+'log.txt').upload_from_filename(str(WORK/'log.txt'))
        finally:
            put(True, state='failed', error=f'{type(exc).__name__}: {exc}'[:500])
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
