"""Melody, chords and beats by SheetSage2-Refined, on the workbench's Cloud Run GPU job (never on this Mac).

The model's melody head says for every 40 ms which note of the tune sounds, whether one starts and whether it is sung;
the tune itself is chosen from that later (piano_tune.py). Its decoder writes the chords, and its beat head follows
the beats and bars through free time too, where nothing but a piano plays. Code (MIT) and weights
(CC BY-NC 4.0: non-commercial use only) by anime-song, both pinned; they are fetched once and kept in the bucket.

Uploaded and run by piano_runner.py as a process of its own, so that a fault of the GPU cannot take the job with it.
Standalone on purpose: the image has no copy of it.

Usage: piano_sheetsage.py SONG MODEL_FOLDER OUT_FOLDER [tune,beats]. Writes for tune: tune.npz (pitch [frames, 1+88]: a rest or a key from MIDI 21; on, vocal, offset [frames], at 25 frames a
second) and harmony.json ([[seconds, chord]] in Harte's notation); for beats: beats.json (the seconds of the beats
and of the first beat of each bar). One that fails does not keep the other from being written.
"""
import hashlib
import io
import json
import sys
import traceback
import types
import urllib.request
import zipfile
from pathlib import Path

COMMIT = 'edb9e7562be134aac92d1eadf5bfe868453d9386'
SOURCE = f'https://codeload.github.com/anime-song/SheetSage2-Refined/zip/{COMMIT}'
SOURCE_SHA = '6548e20881347b6e0fb31109661f84dc9d364eef720b13d6cedb44d9ab8548ac'  # Of the package's files, not of the archive.
REVISION = '5e9c494941b8c0bb322d9f17f365a6f886d5e562'
WEIGHTS = f'https://huggingface.co/anime-song/SheetSage2-Refined/resolve/{REVISION}/'
STORED = f'models/sheetsage2/{REVISION}/'
FILES = {
    'config.json': '4673b3055583e03d400a62247bddf31d550ebfc6816da548b7269d95cf12a082',
    'bar_features.safetensors': '4a6fc26842fc72a69c70aee7d382ef05a820213df4081b757052ba13529d0fa0',
    'decoder.safetensors': 'ac7c563bc84e59c5a4fdeae45767464085e1fd46ed5b1ba78fc333c32953594a',
    'heads/bar-v5-f0.safetensors': '6da8544dc568c11af985ff60e2f5f323de69a858706fa2ba2592464d316376d8',
    'heads/bar-v5-f1.safetensors': '680b50a92897e61a1e0e18d683e47977c0041120147d73dfa10865f4fe2f8bd0',
    'heads/beat-v7u.safetensors': '52e60b821924a3100ffd523c12d5851dd445f1f92356da4ed6c969daf5f3ab07',
    'heads/chord-detail-c3.safetensors': '301048eaedcafa65d871cc822dedbaa29efddd9d7fae59c35349b0b91934c60a',
    'heads/chord-v1.safetensors': 'a7a7003789b7f8e56bde74018f511fd1701565190536ef9a40bcac59458ed5a1',
    'heads/melody-m4.safetensors': '0e5ddc07e8322a23667db266d35527a86ff28210d553503fe8cbcc71a9fa65ef',
    'heads/multi-v2.safetensors': 'c454334bcb6d9d338e0f19c007224e01c645e298ed6dae995f86ac0390de1d8a',
    'sheetsage2/model.safetensors': '68ea331558421117c5cdffe7f26c80ed1296fca3780508b7262810915e90ff26',
}
PACKAGE = 'sheetsage2_refined'


def digest(path):
    made = hashlib.sha256()
    with open(path, 'rb') as handle:
        while block := handle.read(1 << 22):
            made.update(block)
    return made.hexdigest()


def fetch(bucket, folder):
    """The model's files from the bucket, or once from where they are published."""
    from google.cloud.storage import transfer_manager
    for name, wanted in FILES.items():
        local, blob = folder/name, bucket.blob(STORED+name)
        local.parent.mkdir(parents=True, exist_ok=True)
        stored = blob.exists()
        if stored:
            blob.reload()
            transfer_manager.download_chunks_concurrently(blob, str(local), chunk_size=32 << 20, max_workers=16,
                                                          worker_type=transfer_manager.THREAD)
        else:
            with urllib.request.urlopen(WEIGHTS+name, timeout=120) as answer, local.open('wb') as handle:
                while block := answer.read(1 << 22):
                    handle.write(block)
        if digest(local) != wanted:
            local.unlink()
            raise RuntimeError(f'unexpected contents: {name}')
        if not stored:
            blob.upload_from_filename(str(local), timeout=600)
    blob = bucket.blob(f'models/sheetsage2/source-{COMMIT}.zip')
    if blob.exists():
        data, stored = blob.download_as_bytes(), True
    else:
        with urllib.request.urlopen(SOURCE, timeout=120) as answer:
            data, stored = answer.read(), False
    files = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            parts = name.split('/')
            if len(parts) == 3 and parts[1] == PACKAGE and parts[2].endswith('.py'):
                files[parts[2]] = archive.read(name)
    made = hashlib.sha256()
    for name in sorted(files):
        made.update(name.encode()+b'\0'+files[name]+b'\0')
    if made.hexdigest() != SOURCE_SHA:
        raise RuntimeError('unexpected contents: SheetSage2-Refined')
    if not stored:
        blob.upload_from_string(data, content_type='application/zip')
    (folder/PACKAGE).mkdir(exist_ok=True)
    for name, body in files.items():
        (folder/PACKAGE/name).write_bytes(body)


def beats(song, folder, out):
    import numba  # noqa: F401  Without it the tracker would take an hour.
    from sheetsage2_refined.beats import HeadBeats
    found = HeadBeats.load(folder, device='cuda').track(song)
    (out/'beats.json').write_text(json.dumps({'model': 'SheetSage2-Refined', 'revision': REVISION,
                                              'beats': found['beats'], 'downbeats': found['downbeats']}), encoding='utf-8')


def tune(song, folder, out):
    import numpy as np
    import torch
    from sheetsage2_refined import SheetSage2Refined
    from sheetsage2_refined.heads import load_head
    from sheetsage2_refined.melody import HeadMelody
    from sheetsage2_refined.transcribe import load_waveform
    device = torch.device('cuda')
    model = SheetSage2Refined.load(folder, 'cuda')
    wave = load_waveform(song)
    head = HeadMelody(model.model.encoder, load_head(folder/'heads/melody-m4.safetensors', device), device, line=True)
    heard = head.probabilities(wave)
    np.savez_compressed(out/'tune.npz', **{short: heard[name].astype('float16') for short, name in (
        ('pitch', 'melody_pitch'), ('on', 'melody_on'), ('vocal', 'melody_vocal'), ('offset', 'melody_offset'))})
    events = model.transcribe([wave])[0]
    chords = [[round(float(e['time']), 3), str(e['values']['chord'])] for e in events if 'chord' in e['values']]
    (out/'harmony.json').write_text(json.dumps({'model': 'SheetSage2-Refined', 'revision': REVISION, 'chords': chords}), encoding='utf-8')


def transcribe(song, folder, out, parts=('tune', 'beats')):
    try:
        import numba  # noqa: F401
    except ImportError:
        # Only the beat tracker runs any of it; the others merely import it.
        stub = types.ModuleType('numba')
        stub.njit = lambda *args, **kwargs: args[0] if args and callable(args[0]) else (lambda function: function)
        sys.modules['numba'] = stub
    sys.path.insert(0, str(folder))
    out.mkdir(parents=True, exist_ok=True)
    failed = []
    for part, make in (('tune', tune), ('beats', beats)):
        if part not in parts:
            continue
        try:
            make(song, folder, out)
        except Exception:
            traceback.print_exc()
            failed.append(part)
    return failed


if __name__ == '__main__':
    raise SystemExit(1 if transcribe(*(Path(a) for a in sys.argv[1:4]), *(a.split(',') for a in sys.argv[4:5])) else 0)
