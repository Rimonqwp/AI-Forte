"""Piano transcription on the workbench's existing Cloud Run GPU job (never on this Mac).

workbench/piano_cloud.py uploads this file beside the song and starts one execution of the MuScriptor job
whose arguments run it in the unchanged image. One GPU start makes everything a piano score needs; RUN_PARTS
names what is still missing:

  muscriptor   notes.json, muscriptor.mid   MuScriptor over the whole mix with its vocal pass
  piano        piano.json                   Transkun over the htdemucs_6s piano stem and over the mix: notes with
                                            velocity, sustain pedal, and how much of the sound each stem carries
               piano-stem.mid, piano-mix.mid
  lead         lead.wav                     the lead singer without harmonies, mono at 16 kHz (piano_separator.py);
                                            left out when it fails, since scores can be made without it
  tune         tune.npz, harmony.json       SheetSage2-Refined: the tune's note probabilities and the chords
                                            (piano_sheetsage.py); left out when it fails, for the same reason
  beats        beats.json                   SheetSage2-Refined: the beats and the first beat of every bar; likewise

Transkun, the few dependencies, SheetSage2-Refined and the weights of both separators are fetched once and kept in the bucket under
models/; later runs read them from there. Standalone on purpose: the image has no copy of it.
"""
import json
import os
import shutil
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
# What SheetSage2-Refined's beat tracker is compiled with.
BEAT_WHEELS = {'numba': '0.68.1', 'llvmlite': '0.50.0'}
MODEL_PREFIX = 'models/piano/'
DEMUCS_NAME, DEMUCS_FILE = 'htdemucs_6s', '5c90dfd2-34c22ccb.th'
WORK = Path(os.environ.get('JOB_WORK', '/tmp/work'))
SUSTAIN = 64
LEAD_RATE = 16000


def install(bucket, log, wanted=WHEELS, group=VERSION):
    """Install the pinned wheels from the bucket, after fetching any it lacks."""
    wheels = WORK/f'wheels-{group}'
    wheels.mkdir(parents=True, exist_ok=True)
    stored = f'{MODEL_PREFIX}wheels-{group}/'
    names = {blob.name.rsplit('/', 1)[-1]: blob for blob in bucket.list_blobs(prefix=stored)}
    missing = []
    for package, version in wanted.items():
        name = next((n for n in names if n.startswith(f'{package}-{version}-') and n.endswith('.whl')), None)
        if name:
            names[name].download_to_filename(str(wheels/name))
        else:
            missing.append(f'{package}=={version}')
    if missing:
        fetched = WORK/f'fetched-{group}'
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
    return {name: sound.cpu() for name, sound in stems.items()}, separator.samplerate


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


def transcribe(model, sound, rate, midi_path):
    """Notes (and sustain pedal spans) in seconds, also written as MIDI."""
    import soxr
    import torch
    from transkun.Data import writeMidi
    samples = sound.numpy().T.astype('float32')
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
    power = {name: float((sound**2).mean()) for name, sound in stems.items()}
    total = sum(power.values()) or 1.
    return {name: round(value/total, 4) for name, value in power.items()}


def lead_voice(bucket, prefix, wav, out, log):
    """Separate the lead in a process of its own; a second, more careful try when the GPU faults."""
    script = WORK/'separator.py'
    bucket.blob(prefix+'separator.py').download_to_filename(str(script))
    sys.path.insert(0, str(WORK))
    import separator
    weights = WORK/separator.FILE
    separator.fetch(bucket, weights)
    try:
        for extra in ((), ('careful',)):
            log.flush()
            done = subprocess.run([sys.executable, str(script), str(wav), str(weights), str(out), str(LEAD_RATE), *extra],
                                  stdout=log, stderr=log, timeout=900)
            if done.returncode == 0:
                return
            out.unlink(missing_ok=True)
        raise RuntimeError(f'lead separation exited with code {done.returncode}')
    finally:
        weights.unlink(missing_ok=True)


def sheetsage2(bucket, prefix, wav, out, parts, log):
    """SheetSage2-Refined in a process of its own; what it could not make is left out."""
    if 'beats' in parts:
        try:
            install(bucket, log, BEAT_WHEELS, 'beats')
        except Exception:
            traceback.print_exc(file=log)
    script, folder = WORK/'sheetsage.py', WORK/'sheetsage2'
    bucket.blob(prefix+'sheetsage.py').download_to_filename(str(script))
    sys.path.insert(0, str(WORK))
    import sheetsage
    sheetsage.fetch(bucket, folder)
    try:
        log.flush()
        subprocess.run([sys.executable, str(script), str(wav), str(folder), str(out), ','.join(parts)], check=True,
                       stdout=log, stderr=log, timeout=600)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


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
    parts = os.environ['RUN_PARTS'].split(',')
    status = {'state': 'running', 'stage': 'loading', 'completed': 0, 'total': 0, 'load_seconds': None, 'detail': 'GPU 已启动，正在准备钢琴模型'}
    sent = [0.]

    def put(force=False, **changes):
        status.update(changes)
        if force or time.time()-sent[0] >= 3:
            bucket.blob(prefix+'status.json').upload_from_string(json.dumps(status), content_type='application/json')
            sent[0] = time.time()

    started, timings, failure, names = time.time(), {}, [], ['log.txt']
    WORK.mkdir(parents=True, exist_ok=True)
    log = (WORK/'log.txt').open('w', encoding='utf-8')
    try:
        put(True)
        weights = WORK/'model.safetensors'
        download = None
        if 'muscriptor' in parts:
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
        import torch
        body = None
        if 'piano' in parts:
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
            torch.cuda.empty_cache()
        if 'lead' in parts:
            put(True, stage='transcribing', load_seconds=round(time.time()-started, 1), detail='正在分离主唱')
            mark = time.time()
            try:
                lead_voice(bucket, prefix, WORK/'song.wav', WORK/'lead.wav', log)
                names.append('lead.wav')
            except Exception:
                traceback.print_exc(file=log)
            timings['lead'] = round(time.time()-mark, 1)
        heard = [part for part in ('tune', 'beats') if part in parts]
        if heard:
            put(True, stage='transcribing', load_seconds=round(time.time()-started, 1), detail='正在识别主旋律、和弦与拍点')
            mark = time.time()
            try:
                sheetsage2(bucket, prefix, WORK/'song.wav', WORK, heard, log)
            except Exception:
                traceback.print_exc(file=log)
            for made in (('tune.npz', 'harmony.json'), ('beats.json',)):
                names += made if all((WORK/name).is_file() for name in made) else ()
            timings['tune'] = round(time.time()-mark, 1)
        if 'muscriptor' in parts:
            put(True, detail='正在载入 MuScriptor')
            download.join()
            if failure:
                raise failure[0]
            mark = time.time()
            muscriptor(weights, put, log)
            timings['muscriptor'] = round(time.time()-mark, 1)
            names += ['muscriptor.mid', 'notes.json']
        if body:
            body.update(timings=timings, elapsed_seconds=round(time.time()-started, 1))
            (WORK/'piano.json').write_text(json.dumps(body), encoding='utf-8')
            names += ['piano-stem.mid', 'piano-mix.mid', 'piano.json']
        print(json.dumps({'parts': parts, 'timings': timings, 'made': names}), file=log)
        log.close()
        for name in names:
            bucket.blob(prefix+name).upload_from_filename(str(WORK/name))
        put(True, state='done', detail=None, made=names, timings=timings, seconds=round(time.time()-started, 1))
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
