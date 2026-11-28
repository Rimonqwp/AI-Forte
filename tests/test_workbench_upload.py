"""Uploaded song files (mp3 / flac ...) become a workbench source just like a YouTube video."""
import subprocess
import wave

import imageio_ffmpeg
import pytest

from workbench import media


def make_song(path, seconds=3, title='晴天', artist='周杰伦', cover=True):
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    args = [ffmpeg, '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', f'sine=frequency=440:duration={seconds}']
    if cover:
        picture = path.with_name('cover-in.jpg')
        subprocess.run([ffmpeg, '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=c=red:s=64x64', '-frames:v', '1', str(picture)], check=True)
        args += ['-i', str(picture), '-map', '0:a', '-map', '1:v', '-c:v', 'copy', '-disposition:v', 'attached_pic', '-id3v2_version', '3']
    args += ['-metadata', f'title={title}', '-metadata', f'artist={artist}', '-metadata', 'composer=周杰伦', str(path)]
    subprocess.run(args, check=True)
    return path


@pytest.fixture
def client(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from workbench import jobs, main, remote

    monkeypatch.setattr(jobs, 'RUNTIME', tmp_path/'jobs')
    monkeypatch.setattr(media, 'UPLOADS', tmp_path/'uploads')
    monkeypatch.setattr(remote, 'config', lambda target='gpu': None)
    remote.forget()
    monkeypatch.setattr(jobs.Store.__init__, '__defaults__', (tmp_path/'jobs',))
    submitted = []
    monkeypatch.setattr(jobs.Runner, 'submit', lambda self, job_id, key=None: submitted.append(job_id))
    with TestClient(main.app) as test_client:
        test_client.submitted = submitted
        yield test_client


def test_upload_decodes_tags_cover_and_starts_a_job(client, tmp_path):
    song = make_song(tmp_path/'周杰伦 - 晴天.mp3')
    response = client.post('/api/workbench/uploads', params={'filename': song.name}, content=song.read_bytes())
    assert response.status_code == 201, response.text
    info = response.json()
    assert info['source'] == 'upload' and info['allowed'] and info['format'] == 'MP3'
    assert info['suggestion'] == {'title': '晴天', 'artist': '周杰伦', 'composer': '周杰伦'}
    assert 2.5 < info['duration'] < 3.5 and info['has_cover']
    folder = media.UPLOADS/info['upload_id']
    with wave.open(str(folder/'song.wav')) as wav:
        assert wav.getframerate() == 44100 and wav.getnchannels() == 2
    assert client.get(f"/api/workbench/uploads/{info['upload_id']}/cover").headers['content-type'] == 'image/jpeg'
    assert client.get(f"/api/workbench/uploads/{info['upload_id']}").json()['title'] == '晴天'

    again = client.post('/api/workbench/uploads', params={'filename': 'copy.mp3'}, content=song.read_bytes())
    assert again.json()['upload_id'] == info['upload_id']

    created = client.post('/api/workbench/jobs', json={'upload_id': info['upload_id'], 'transcriber': 'muscriptor-large'})
    assert created.status_code == 201, created.text
    job = created.json()
    assert job['video']['source'] == 'upload' and client.submitted == [job['id']]

    from workbench import jobs
    from workbench import main
    pipeline = jobs.Pipeline(main.app.state.runner, job['id'])
    pipeline.do_download(main.app.state.store.get(job['id']))
    source = pipeline.folder/'source'
    assert (source/'song.wav').read_bytes() == (folder/'song.wav').read_bytes()
    assert (source/'thumbnail.jpg').is_file()
    step = next(s for s in main.app.state.store.get(job['id'])['steps'] if s['id'] == 'download')
    assert step['state'] == 'done' and 'MP3' in step['detail']


def test_upload_names_from_filename_when_untagged(tmp_path, monkeypatch):
    monkeypatch.setattr(media, 'UPLOADS', tmp_path/'uploads')
    song = make_song(tmp_path/'raw.flac', title='', artist='', cover=False)
    partial = tmp_path/'incoming.part'
    partial.write_bytes(song.read_bytes())
    info = media.save_upload(partial, '陈奕迅 - 十年 [无损].flac', 'ab'*32, song.stat().st_size)
    assert info['suggestion']['title'] == '十年' and info['suggestion']['artist'] == '陈奕迅'
    assert not info['has_cover'] and info['thumbnail'] == ''


def test_encrypted_and_unknown_files_are_refused(client):
    refused = client.post('/api/workbench/uploads', params={'filename': '晴天.kgma'}, content=b'x'*100)
    assert refused.status_code == 422 and '酷狗' in refused.json()['detail']
    disguised = client.post('/api/workbench/uploads', params={'filename': 'song.mp3'},
                            content=b'CTENFDAM'+b'\0'*4000)
    assert disguised.status_code == 422 and '网易云' in disguised.json()['detail']
    assert client.post('/api/workbench/uploads', params={'filename': 'notes.txt'}, content=b'hi').status_code == 415
    assert client.post('/api/workbench/uploads', params={'filename': 'junk.mp3'}, content=b'\0'*4000).status_code == 422
    assert client.post('/api/workbench/jobs', json={}).status_code == 422
    assert client.get('/api/workbench/uploads/../../etc').status_code == 404
    assert client.get('/api/workbench/uploads/upzzzz').status_code == 404


def kugou_container(audio, version=3, vpr=False, slot=1, offset=1024):
    """Generate a local test container, independently applying the encryption direction."""
    import hashlib
    import struct
    from workbench import kugou
    header = bytearray(offset)
    header[:16] = kugou.VPR_MAGIC if vpr else kugou.KGM_MAGIC
    struct.pack_into('<III', header, 16, offset, version, slot)
    header[28:44] = bytes(range(16))
    header[44:60] = bytes(range(16, 32))
    def md5_key(data):
        digest = hashlib.md5(data).digest()
        return b''.join(digest[i:i+2] for i in range(14, -1, -2))
    key = md5_key(header[44:60]) + b'\x6b' if version == 3 else header[28:44] + b'\0'
    slot_key = md5_key(bytes.fromhex('6c2c2f27'))
    encrypted = bytearray()
    for i, byte in enumerate(audio):
        if version == 3:
            byte ^= slot_key[i % 16] ^ ((i ^ (i >> 8) ^ (i >> 16) ^ (i >> 24)) & 255)
            byte ^= (byte & 15) << 4
            byte ^= key[i % 17]
        else:
            if vpr: byte ^= kugou.vprKey[i % 17]
            byte ^= (byte & 15) << 4
            pos, mask = i >> 4, 0
            while pos >= 17:
                mask ^= kugou.table1[pos % 272]
                pos >>= 4
                mask ^= kugou.table2[pos % 272]
                pos >>= 4
            byte ^= key[i % 17] ^ kugou.tableV2[i % 272] ^ mask
        encrypted.append(byte)
    return bytes(header + encrypted)


@pytest.mark.parametrize('extension,version', [('kgm', 2), ('vpr', 2), ('kgma', 3), ('kge', 3)])
def test_kugou_upload_preserves_audio_metadata_and_cover(client, tmp_path, extension, version):
    song = make_song(tmp_path/'song.mp3')
    encrypted = kugou_container(song.read_bytes(), version, extension == 'vpr')
    response = client.post('/api/workbench/uploads', params={'filename': f'晴天.{extension}'}, content=encrypted)
    assert response.status_code == 201, response.text
    info = response.json()
    assert info['format'] == 'MP3' and info['container_format'] == extension.upper()
    assert info['suggestion']['title'] == '晴天' and info['has_cover']
    folder = media.UPLOADS/info['upload_id']
    assert (folder/'original.mp3').read_bytes() == song.read_bytes()
    assert not list(media.UPLOADS.glob('incoming-*'))
    assert client.post('/api/workbench/jobs', json={'upload_id': info['upload_id']}).status_code == 201


def test_kugou_versions_corruption_and_disguised_extension(client, tmp_path):
    song = make_song(tmp_path/'song.flac', cover=False)
    encrypted = kugou_container(song.read_bytes())
    disguised = client.post('/api/workbench/uploads', params={'filename': 'renamed.mp3'}, content=encrypted)
    assert disguised.status_code == 201 and disguised.json()['format'] == 'FLAC'
    for name, data, hint in [
        ('new.kgm', kugou_container(b'fLaC1234', version=5), '密钥'),
        ('new.kgg', b'whatever', '密钥'),
        ('bad.kgm', kugou_container(b'not audio'), '无法识别'),
        ('slot.kgm', kugou_container(b'fLaC1234', slot=2), '槽位'),
        ('short.vpr', b'x', '文件头'),
    ]:
        response = client.post('/api/workbench/uploads', params={'filename': name}, content=data)
        assert response.status_code in (415, 422) and hint in response.json()['detail']
    assert not list(media.UPLOADS.glob('incoming-*'))
