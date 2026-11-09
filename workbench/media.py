"""YouTube metadata, audio download and cover for the workbench (public, non-live videos only)."""
import re
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import imageio_ffmpeg
import requests
import yt_dlp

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


def suggest_song(info):
    """Title and artist guesses from YouTube's own fields first, then the video title."""
    title = (info.get('track') or '').strip()
    artist = (info.get('artist') or info.get('creator') or '').strip()
    raw = info.get('title') or ''
    bracket = re.search(r'[【「《『\[]([^】」》』\]]+)[】」》』\]]', raw)
    if not title and bracket:
        title = bracket[1].strip()
        if not artist:
            artist = raw[:bracket.start()].strip(' -｜|') or ''
    if not title and ' - ' in raw:
        left, right = raw.split(' - ', 1)
        artist = artist or left.strip()
        title = right.strip()
    title = NOISE.sub('', title or raw).strip(' -｜|') or raw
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
    result = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-loglevel', 'error', '-i', str(original),
                             '-ac', '2', '-ar', '44100', str(wav)], capture_output=True, text=True)
    if result.returncode or not wav.exists():
        raise MediaError('音频转换失败：'+(result.stderr.strip()[-200:] or '未知错误'))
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
