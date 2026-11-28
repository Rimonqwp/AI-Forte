"""Workbench audio sources: YouTube (public, non-live videos only) or a song file the user uploads."""
import json
import os
import re
import subprocess
import threading
import wave
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import imageio_ffmpeg
import requests
import yt_dlp

from . import kugou

HOSTS = {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be', 'www.youtu.be'}
VIDEO_ID = re.compile(r'^[A-Za-z0-9_-]{11}$')
MAX_SECONDS = 600
OPTIONS = {'quiet': True, 'no_warnings': True, 'noplaylist': True, 'socket_timeout': 20, 'retries': 2,
           'js_runtimes': {'node': {}}}


class MediaError(Exception):
    pass


def video_id(url):
    """The 11-character id of a single YouTube video, or None for anything else."""
    try:
        p = urlparse(url.strip())
    except ValueError:
        return None
    host = (p.hostname or '').lower()
    if p.scheme not in ('http', 'https') or host not in HOSTS or p.username or p.password or p.port not in (None, 80, 443):
        return None
    if host.endswith('youtu.be'):
        candidate = p.path.strip('/').split('/')[0]
    elif p.path == '/watch':
        candidate = (parse_qs(p.query).get('v') or [''])[0]
    else:
        parts = p.path.strip('/').split('/')
        candidate = parts[1] if len(parts) >= 2 and parts[0] in ('shorts', 'live', 'embed', 'v') else ''
    return candidate if VIDEO_ID.match(candidate or '') else None


def canonical_url(vid):
    return f'https://www.youtube.com/watch?v={vid}'


CREDIT_PATTERNS = {
    'lyricist': r'(?:作詞|作词|填詞|填词|詞|词|lyricists?|lyrics(?: by)?|written by)',
    'composer': r'(?:作曲|曲|composers?|music(?: by)?|composed by)',
}


def credits_from(description):
    """作词 / 作曲 lines exactly as the uploader wrote them; never guessed."""
    found = {}
    for line in (description or '').splitlines()[:80]:
        line = line.strip()
        both = re.match(r'^(?:詞曲|词曲|作詞作曲|作词作曲|詞/曲|词/曲)\s*[:：／/]\s*(.+)$', line, re.I)
        if both:
            for field in ('lyricist', 'composer'):
                found.setdefault(field, both[1].strip()[:80])
            continue
        for field, label in CREDIT_PATTERNS.items():
            match = re.match(rf'^{label}\s*[:：／/｜|]\s*(.+)$', line, re.I)
            if match:
                found.setdefault(field, match[1].strip()[:80])
    return found


NOISE = re.compile(r'\s*[\(（\[]?(official|music video|lyric video|lyrics?|mv|audio|動態歌詞|动态歌词|完整版|高音質|官方)[^\]\)）]*[\]\)）]?', re.I)


LABEL = re.compile(r'^\s*(歌詞|歌词|動態歌詞|动态歌词|lyrics?|lyric video|pinyin|拼音|中英字幕|字幕|官方|official.*|mv|m/v|audio|完整版|高音質|高音质|hd|hq|4k|伴奏|karaoke|ktv)\s*$', re.I)
BRACKET = re.compile(r'[【「《『\[]([^】」》』\]]+)[】」》』\]]')


def suggest_song(info):
    """Title and artist guesses from YouTube's own fields first, then the video title.

    Brackets holding labels (【歌词】, [MV]) or a quoted lyric line are ignored; a remaining short
    bracket is the song title. For "A - B", lyric videos and Chinese uploads usually write
    歌名 - 歌手, English uploads Artist - Title. Either way the user can correct it before publishing.
    """
    title = (info.get('track') or '').strip()
    artist = (info.get('artist') or info.get('creator') or '').strip()
    raw = info.get('title') or ''
    lyric_upload = bool(re.search(r'歌詞|歌词|lyric', raw, re.I))
    # A quoted lyric line has sentence punctuation or runs long; a song name does not.
    names = [m for m in BRACKET.finditer(raw) if not LABEL.match(m[1]) and len(m[1].strip()) <= 30
             and not re.search(r'[，,。！!？?、]', m[1]) and len(re.findall(r'[\u4e00-\u9fff]', m[1])) <= 12]
    plain = NOISE.sub('', BRACKET.sub(' ', raw)).strip(' -｜|')
    if not title and names:
        title = names[0][1].strip()
        if not artist:
            artist = raw[:names[0].start()].strip(' -｜|') or ''
    if not title and ' - ' in plain:
        left, right = (part.strip() for part in plain.split(' - ', 1))
        if lyric_upload or re.search(r'[\u4e00-\u9fff]', left):
            title, artist = left, artist or right
        else:
            title, artist = right, artist or left
    title = NOISE.sub('', title or plain or raw).strip(' -｜|') or raw
    artist = artist or (info.get('channel') or info.get('uploader') or '').removesuffix(' - Topic').strip()
    return {'title': title[:100], 'artist': artist[:100], **credits_from(info.get('description'))}


def cover_url(vid):
    """Largest standard thumbnail that exists; hqdefault always does."""
    best = f'https://i.ytimg.com/vi/{vid}/maxresdefault.jpg'
    try:
        if requests.head(best, timeout=8, allow_redirects=False).status_code == 200:
            return best
    except requests.RequestException:
        pass
    return f'https://i.ytimg.com/vi/{vid}/hqdefault.jpg'


def fetch_info(url):
    vid = video_id(url)
    if not vid:
        raise MediaError('请输入有效的 YouTube 单个视频链接。')
    try:
        with yt_dlp.YoutubeDL(OPTIONS) as downloader:
            info = downloader.extract_info(canonical_url(vid), download=False)
    except yt_dlp.utils.DownloadError as exc:
        raise MediaError('无法读取视频信息，请检查链接是否公开可访问，或稍后重试。') from exc
    live = bool(info.get('is_live') or info.get('live_status') in ('is_live', 'is_upcoming'))
    duration = info.get('duration') or 0
    upload = info.get('upload_date') or ''
    return {
        'video_id': vid, 'url': canonical_url(vid), 'title': info.get('title') or '', 'channel': info.get('channel') or info.get('uploader') or '',
        'channel_url': info.get('channel_url') or info.get('uploader_url') or '', 'duration': duration,
        'upload_date': f'{upload[:4]}-{upload[4:6]}-{upload[6:]}' if len(upload) == 8 else None,
        'view_count': info.get('view_count'), 'thumbnail': cover_url(vid), 'is_live': live,
        'description': (info.get('description') or '')[:2000],
        'allowed': bool(duration and duration <= MAX_SECONDS and not live),
        'reason': '直播或预告视频不能转换。' if live else f'视频超过 {MAX_SECONDS//60} 分钟，暂不支持。' if duration > MAX_SECONDS else '' if duration else '无法确定视频时长。',
        'suggestion': suggest_song(info),
    }


def download_audio(vid, folder, progress=lambda fraction: None):
    """Best audio stream, converted to 44.1 kHz stereo WAV for the model; the original file is kept."""
    folder.mkdir(parents=True, exist_ok=True)

    def hook(status):
        if status.get('status') == 'downloading' and status.get('total_bytes'):
            progress(status['downloaded_bytes']/status['total_bytes'])
    options = dict(OPTIONS, format='bestaudio/best', outtmpl=str(folder/'original.%(ext)s'), progress_hooks=[hook])
    try:
        with yt_dlp.YoutubeDL(options) as downloader:
            info = downloader.extract_info(canonical_url(vid), download=True)
    except yt_dlp.utils.DownloadError as exc:
        raise MediaError('下载音频失败，请稍后重试。') from exc
    original = Path(downloader.prepare_filename(info))
    if not original.exists():
        matches = sorted(folder.glob('original.*'))
        if not matches:
            raise MediaError('下载音频失败：没有找到音频文件。')
        original = matches[0]
    wav = folder/'song.wav'
    partial = folder/'song.part.wav'
    try:
        result = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-loglevel', 'error', '-i', str(original),
                                 '-ac', '2', '-ar', '44100', str(partial)], capture_output=True, text=True)
        if result.returncode or not partial.exists():
            raise MediaError('音频转换失败：'+(result.stderr.strip()[-200:] or '未知错误'))
        partial.replace(wav)
    finally:
        partial.unlink(missing_ok=True)
    return original, wav


def save_thumbnail(url, path):
    try:
        response = requests.get(url, timeout=20)
        if response.ok and response.headers.get('content-type', '').startswith('image/'):
            path.write_bytes(response.content)
            return True
    except requests.RequestException:
        pass
    return False


# ---- Local audio files (mp3 / flac / m4a ... downloaded from music apps) ----

UPLOAD_SUFFIXES = {'.mp3', '.flac', '.m4a', '.aac', '.wav', '.ogg', '.oga', '.opus', '.wma', '.ape', '.aif', '.aiff',
                   '.alac', '.mp4', '.m4b', '.webm', '.mka', '.wv', '.dsf', '.amr'}
# Formats that still need a client key or a separate converter.
PROTECTED = {'.kgg': '酷狗', '.ncm': '网易云音乐', '.uc': '网易云音乐',
             '.qmc0': 'QQ 音乐', '.qmc2': 'QQ 音乐', '.qmc3': 'QQ 音乐', '.qmcflac': 'QQ 音乐', '.qmcogg': 'QQ 音乐',
             '.mflac': 'QQ 音乐', '.mflac0': 'QQ 音乐', '.mgg': 'QQ 音乐', '.mgg1': 'QQ 音乐', '.tkm': 'QQ 音乐',
             '.kwm': '酷我音乐', '.xm': '喜马拉雅', '.x2m': '喜马拉雅', '.x3m': '喜马拉雅'}
PROTECTED_MAGIC = {b'\x7c\xd5\x32\xeb\x86\x02\x7f\x4b': '酷狗', b'\x05\x28\xbc\x96\xe9\xe4\x5a\x43': '酷狗',
                   b'CTENFDAM': '网易云音乐', b'yeelion-': '酷我音乐'}
MAX_UPLOAD_BYTES = 300*1024*1024
UPLOAD_ID = re.compile(r'^up[0-9a-f]{18}$')
UPLOADS = Path(os.environ.get('WORKBENCH_UPLOADS', Path(__file__).resolve().parents[1]/'.runtime'/'workbench-uploads'))
_upload_locks = {}
_upload_guard = threading.Lock()


def protected_reason(app):
    return (f'这是{app}的加密会员格式，工作台不能直接读取。请在{app}里把歌曲另存或下载为 MP3 / FLAC 等普通格式'
            '（部分客户端在“工具 → 格式转换”里可以转换），再上传。')


def check_upload_name(filename):
    """The file's lower-case suffix, or MediaError for encrypted or unknown formats."""
    suffix = Path(filename or '').suffix.lower()
    if suffix == '.kgg':
        raise MediaError(kugou.KEY_REQUIRED)
    if suffix in kugou.SUFFIXES:
        return suffix
    if suffix in PROTECTED:
        raise MediaError(protected_reason(PROTECTED[suffix]))
    if suffix not in UPLOAD_SUFFIXES:
        raise MediaError('不支持这种文件。请上传 MP3、FLAC、M4A、WAV、OGG、APE 等音频文件。')
    return suffix


def _fix_text(text):
    """ID3v1/v2.3 tags from Chinese apps are often GBK that ffmpeg read as Latin-1."""
    text = (text or '').strip()
    if text and all(ord(c) < 256 for c in text) and any(ord(c) > 127 for c in text):
        for codec in ('gbk', 'big5', 'shift_jis'):
            try:
                fixed = text.encode('latin-1').decode(codec)
            except UnicodeError:
                continue
            if re.search(r'[぀-ヿ一-鿿가-힯]', fixed):
                return fixed
    return text


def probe_audio(path):
    """(duration seconds, {tag: value}, has_cover) from ffmpeg's own report; tags keep their first value."""
    result = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-hide_banner', '-i', str(path)],
                            capture_output=True, text=True, encoding='utf-8', errors='replace')
    report = result.stderr
    match = re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)', report)
    duration = int(match[1])*3600+int(match[2])*60+float(match[3]) if match else 0.
    tags = {}
    for line in report.splitlines():
        tag = re.match(r'^\s{4,}([A-Za-z0-9_\- ]+?)\s*:\s?(.*)$', line)
        if tag and not line.strip().startswith(('Stream #', 'Duration:')):
            tags.setdefault(tag[1].strip().lower(), _fix_text(tag[2]))
    audio = re.search(r'Stream #\S+.*?: Audio:', report) is not None
    cover = re.search(r'Stream #\S+.*?: Video:', report) is not None
    return duration if audio else 0., tags, cover


def suggest_from_file(filename, tags):
    """Title and artist from the file's tags, else from the usual "歌手 - 歌名" download name."""
    stem = re.sub(r'\s*[\(（\[【](?:[^)）\]】]*?(?:无损|高品|320k|flac|hi-?res|sq|hq)[^)）\]】]*)[\)）\]】]', '', Path(filename).stem, flags=re.I).strip()
    title, artist = tags.get('title', '').strip(), (tags.get('artist') or tags.get('album_artist') or '').strip()
    if not title:
        left, sep, right = stem.partition(' - ')
        title, artist = (right.strip(), artist or left.strip()) if sep else (stem, artist)
    found = {'title': (title or stem)[:100], 'artist': artist[:100]}
    for field, keys in (('lyricist', ('lyricist', 'lyrics_by', 'text')), ('composer', ('composer',))):
        value = next((tags[k] for k in keys if tags.get(k)), '')
        if value:
            found[field] = value.strip()[:80]
    return found


def upload_folder(upload_id):
    if not UPLOAD_ID.match(upload_id or ''):
        raise MediaError('上传的文件不存在，请重新上传。')
    return UPLOADS/upload_id


def upload_info(upload_id):
    """The stored description of an earlier upload, in the same shape as fetch_info()."""
    try:
        return json.loads((upload_folder(upload_id)/'info.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise MediaError('上传的文件已不存在，请重新上传。') from None


def save_upload(partial, filename, digest, size):
    """Unwrap supported KuGou containers before the existing audio validation pipeline."""
    suffix = check_upload_name(filename)
    with partial.open('rb') as handle:
        head = handle.read(16)
    if suffix not in kugou.SUFFIXES and head not in (kugou.KGM_MAGIC, kugou.VPR_MAGIC):
        return _save_upload(partial, filename, digest, size)
    decoded = partial.with_name(partial.name + '.decoded')
    try:
        audio_suffix = kugou.decode(partial, decoded)
        return _save_upload(decoded, filename, digest, size, audio_suffix=audio_suffix)
    except kugou.KugouError as exc:
        raise MediaError(str(exc)) from None
    finally:
        decoded.unlink(missing_ok=True)
        partial.unlink(missing_ok=True)


def _save_upload(partial, filename, digest, size, audio_suffix=None):
    """Keep an uploaded file (already written to `partial`) under its content hash, decode it to
    song.wav and pull the embedded cover; the same file uploaded again reuses the earlier work."""
    suffix = audio_suffix or check_upload_name(filename)
    upload_id = 'up'+digest[:18]
    folder = UPLOADS/upload_id
    with _upload_guard:
        lock = _upload_locks.setdefault(upload_id, threading.Lock())
    with lock:
        if (folder/'info.json').is_file() and (folder/'song.wav').is_file():
            partial.unlink(missing_ok=True)
            return upload_info(upload_id)
        with partial.open('rb') as handle:
            head = handle.read(16)
        for magic, app in PROTECTED_MAGIC.items():
            if head.startswith(magic):
                partial.unlink(missing_ok=True)
                raise MediaError(protected_reason(app))
        duration, tags, has_cover = probe_audio(partial)
        if not duration:
            partial.unlink(missing_ok=True)
            raise MediaError('读不出这个文件里的音频，可能已损坏或经过加密。请换一个 MP3 / FLAC 文件。')
        if duration > MAX_SECONDS:
            partial.unlink(missing_ok=True)
            raise MediaError(f'音频超过 {MAX_SECONDS//60} 分钟，暂不支持。')
        folder.mkdir(parents=True, exist_ok=True)
        original = folder/('original'+suffix)
        partial.replace(original)
        wav, part = folder/'song.wav', folder/'song.part.wav'
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        try:
            result = subprocess.run([ffmpeg, '-y', '-loglevel', 'error', '-i', str(original), '-map', '0:a:0',
                                     '-ac', '2', '-ar', '44100', str(part)], capture_output=True, text=True, errors='replace')
            if result.returncode or not part.exists():
                raise MediaError('音频转换失败：'+(result.stderr.strip()[-200:] or '未知错误'))
            with wave.open(str(part)) as decoded:
                duration = decoded.getnframes()/decoded.getframerate()
            part.replace(wav)
        finally:
            part.unlink(missing_ok=True)
        cover = folder/'cover.jpg'
        if has_cover:
            subprocess.run([ffmpeg, '-y', '-loglevel', 'error', '-i', str(original), '-map', '0:v:0', '-frames:v', '1',
                            '-vf', "scale='min(800,iw)':-2", str(cover)], capture_output=True)
        suggestion = suggest_from_file(filename, tags)
        lyrics_text = next((tags[k] for k in ('lyrics', 'unsyncedlyrics', 'lyrics-eng', 'uslt') if tags.get(k)), '')
        info = {
            'source': 'upload', 'upload_id': upload_id, 'video_id': upload_id, 'url': '', 'file_name': Path(filename).name[:200],
            'format': suffix.lstrip('.').upper(), 'container_format': Path(filename).suffix.lstrip('.').upper(), 'size': size, 'title': tags.get('title') or suggestion['title'],
            'channel': tags.get('artist') or tags.get('album_artist') or suggestion['artist'], 'channel_url': '', 'album': tags.get('album', ''),
            'duration': round(duration, 2), 'upload_date': None, 'view_count': None, 'is_live': False,
            'thumbnail': f'uploads/{upload_id}/cover' if cover.is_file() else '', 'has_cover': cover.is_file(),
            'description': lyrics_text[:2000], 'allowed': True, 'reason': '',
            'suggestion': suggestion,
        }
        (folder/'info.json').write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding='utf-8')
        return info
