import threading
import time
from unittest.mock import Mock

from workbench import jobs


def create_job(store, model, video='shared-song'):
    return jobs.new_job(store, {'video_id': video, 'thumbnail': ''}, {'transcriber': model})['id']


def wait_until_finished(store, ids):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        states = [store.get(job_id)['state'] for job_id in ids]
        if all(state not in ('running', 'queued') for state in states):
            return states
        time.sleep(.01)
    raise AssertionError(f'Jobs still active: {states}')


def test_models_transcribe_in_parallel_with_fifo_and_isolated_cancellation(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, 'STEPS', [('transcribe', 'Transcribe')])
    store = jobs.Store(tmp_path)
    first, second, third = [create_job(store, 'muscriptor-large') for _ in range(3)]
    peer = create_job(store, 'dettato')
    started = {job_id: threading.Event() for job_id in (first, peer)}
    release = threading.Event()
    calls, processes = [], {}

    def transcribe(pipeline, job):
        job_id = job['id']
        calls.append(job_id)
        if job_id in started:
            process = Mock(job_id=job_id)
            process.poll.return_value = None
            pipeline.runner.process = processes[job_id] = process
            started[job_id].set()
            assert release.wait(10)
            pipeline.runner.process = None
        pipeline.step('transcribe', 'done', 1)

    monkeypatch.setattr(jobs.Pipeline, 'do_transcribe', transcribe)
    runner = jobs.Runner(store)
    try:
        for job_id in (first, second, third, peer):
            runner.submit(job_id)
        assert started[first].wait(5) and started[peer].wait(5)
        assert [store.get(job_id)['state'] for job_id in (second, third)] == ['queued', 'queued']
        runner.cancel(first)
        processes[first].kill.assert_called_once_with()
        processes[peer].kill.assert_not_called()
    finally:
        release.set()
        states = wait_until_finished(store, (first, second, third, peer))
    assert states == ['cancelled', 'done', 'done', 'done']
    assert [job_id for job_id in calls if job_id != peer] == [first, second, third]


def test_simultaneous_models_share_one_complete_audio_download(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, 'STEPS', [('download', 'Download'), ('transcribe', 'Transcribe')])
    store = jobs.Store(tmp_path)
    first, peer = (create_job(store, model) for model in ('muscriptor-large', 'dettato'))
    downloading, peer_started = threading.Event(), threading.Event()
    duplicate, release = threading.Event(), threading.Event()
    downloads, audio = [], {}
    wav = b'RIFF' + bytes(range(256))

    def download(vid, folder, progress):
        downloads.append(vid)
        if len(downloads) > 1:
            duplicate.set()
        partial = folder/'song.part.wav'
        partial.write_bytes(wav[:4])
        downloading.set()
        assert release.wait(10)
        partial.write_bytes(wav)
        partial.replace(folder/'song.wav')

    prepare = jobs.Pipeline.do_download

    def prepare_audio(pipeline, job):
        if pipeline.id == peer:
            peer_started.set()
        prepare(pipeline, job)

    def transcribe(pipeline, job):
        audio[job['id']] = (pipeline.folder/'source'/'song.wav').read_bytes()

    monkeypatch.setattr(jobs.media, 'download_audio', download)
    monkeypatch.setattr(jobs.media, 'save_thumbnail', lambda url, dest: dest.write_bytes(b'cover'))
    monkeypatch.setattr(jobs.Pipeline, 'do_download', prepare_audio)
    monkeypatch.setattr(jobs.Pipeline, 'do_transcribe', transcribe)
    runner = jobs.Runner(store)
    runner.submit(first)
    try:
        assert downloading.wait(5)
        runner.submit(peer)
        assert peer_started.wait(5)
        assert not duplicate.wait(.15)
    finally:
        release.set()
    assert wait_until_finished(store, (first, peer)) == ['done', 'done']
    assert downloads == ['shared-song']
    assert audio == {first: wav, peer: wav}
