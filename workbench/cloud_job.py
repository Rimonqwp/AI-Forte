"""Cloud Run job: transcribe one song with MuScriptor on the job's GPU, then exit so billing stops.

The workbench uploads gs://$BUCKET/jobs/$JOB_ID/song.wav and runs the job with JOB_ID set. While working,
this keeps jobs/$JOB_ID/status.json up to date (same fields as gpu_worker's /jobs/<id>), and at the end
writes log.txt, muscriptor.mid and notes.json beside it. The weights stay in the bucket
(models/muscriptor-large-fp16.safetensors, $WEIGHTS_OBJECT); each run copies them to the in-memory /tmp
before loading.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from google.cloud import storage
from google.cloud.storage import transfer_manager

WORK = Path(os.environ.get('JOB_WORK', '/tmp/work'))
FILES = ('log.txt', 'muscriptor.mid', 'notes.json')  # notes.json last: its presence means complete.


def main():
    bucket = storage.Client().bucket(os.environ['BUCKET'])
    prefix = f"jobs/{os.environ['JOB_ID']}/"
    status = {'state': 'running', 'stage': 'loading', 'completed': 0, 'total': 0, 'load_seconds': None,
              'detail': 'GPU 已启动，正在下载模型权重'}
    sent = [0.]

    def put(force=False, **changes):
        status.update(changes)
        if force or time.time()-sent[0] >= 3:
            bucket.blob(prefix+'status.json').upload_from_string(json.dumps(status), content_type='application/json')
            sent[0] = time.time()

    started = time.time()
    put(True)
    WORK.mkdir(parents=True, exist_ok=True)
    log = (WORK/'log.txt').open('w', encoding='utf-8')
    try:
        weights = WORK/'model.safetensors'
        blob = bucket.blob(os.environ.get('WEIGHTS_OBJECT', 'models/muscriptor-large-fp16.safetensors'))
        blob.reload()
        # Cloud Run's network caps this at ~50 MB/s whatever the method; threads were the quickest in a test.
        transfer_manager.download_chunks_concurrently(blob, str(weights), chunk_size=32 << 20, max_workers=32,
                                                      worker_type=transfer_manager.THREAD)
        fetched = time.time()-started
        bucket.blob(prefix+'song.wav').download_to_filename(str(WORK/'song.wav'))
        print(f'weights {blob.size >> 20} MB in {fetched:.1f} s', file=log, flush=True)
        put(True, detail=f'权重已下载（{fetched:.0f} 秒），正在载入模型')
        process = subprocess.Popen([sys.executable, '-m', 'workbench.transcribe_runner', str(weights), str(WORK/'song.wav'), str(WORK)],
                                   stdout=subprocess.PIPE, stderr=log, text=True, cwd=Path(__file__).resolve().parents[1])
        for line in process.stdout:
            log.write(line)
            log.flush()
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get('stage') == 'loaded':
                put(True, stage='transcribing', load_seconds=round(fetched+event['seconds'], 1), detail=None)
            elif 'total' in event:
                put(completed=event['completed'], total=event['total'])
        process.wait()
        log.close()
        if process.returncode or not (WORK/'notes.json').exists():
            tail = (WORK/'log.txt').read_text(encoding='utf-8', errors='replace').strip().splitlines()[-3:]
            raise RuntimeError(' / '.join(tail)[-300:] or f'exit code {process.returncode}')
        for name in FILES:
            bucket.blob(prefix+name).upload_from_filename(str(WORK/name))
        put(True, state='done', detail=None, seconds=round(time.time()-started, 1))
    except Exception as exc:
        log.close()
        try:
            bucket.blob(prefix+'log.txt').upload_from_filename(str(WORK/'log.txt'))
        finally:
            put(True, state='failed', error=f'{type(exc).__name__}: {exc}'[:500])
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
