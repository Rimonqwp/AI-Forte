"""Check song facts against the iTunes song catalog.

The Search API (and its lookup) names the track, the artist, the album and the length. It has no lyricist or
composer field, so neither is ever taken from it. The Apple Music API needs a developer token and gives one
combined composerName, which does not say who wrote the words; it is not used.
"""

import re
from functools import lru_cache
from time import monotonic
from unicodedata import normalize

import requests


HAN = re.compile(r'[\u3400-\u9fff]+')
BILINGUAL_TITLE = re.compile(
    r"(?P<local>[\u3400-\u9fff0-9\s·・!?？！、。，-]+?)"
    r"(?:\s+|\s*[(（/／|｜]\s*)[A-Za-z][A-Za-z0-9\s'’&:,.!?-]*[)）]?"
)


def _key(value):
    return ''.join(character for character in normalize('NFKC', value).casefold() if character.isalnum())


def _search(term):
    response = requests.get('https://itunes.apple.com/search', params={
        'term': term, 'country': 'HK', 'media': 'music', 'entity': 'song', 'limit': 12,
    }, timeout=(1.5, 2.5))
    response.raise_for_status()
    data = response.json()
    results = data.get('results') if isinstance(data, dict) else None
    if not isinstance(results, list):
        raise ValueError('Invalid iTunes Search response')
    return [item for item in results
            if isinstance(item, dict) and item.get('kind') == 'song'
            and isinstance(item.get('trackName'), str) and isinstance(item.get('artistName'), str)]


@lru_cache(maxsize=256)
def _store_tracks(term, hour):
    """Use an hourly cache for successful searches, including empty results."""
    return tuple((item['trackName'], item['artistName']) for item in _search(term))


@lru_cache(maxsize=256)
def _store_recordings(term, hour):
    return tuple((item['trackName'], item['artistName'], item.get('trackTimeMillis')) for item in _search(term))


def confirm_title(title, artist):
    """Use the shorter title only if the catalog lists it for the identified artist."""
    match = BILINGUAL_TITLE.fullmatch(title)
    if not match or not artist:
        return title
    local_title = match['local'].strip()
    if not HAN.search(local_title):
        return title

    han_names = HAN.findall(artist)
    artist_aliases = {_key(artist), _key(HAN.sub('', artist))}
    if len(han_names) == 1:
        artist_aliases.add(_key(han_names[0]))
    artist_aliases.discard('')
    query_artist = han_names[0] if len(han_names) == 1 else artist
    try:
        tracks = _store_tracks(f'{local_title} {query_artist}', int(monotonic() // 3600))
    except (requests.RequestException, ValueError):
        return title

    names = [name for name, credit in tracks if _key(credit) in artist_aliases]
    if any(_key(name) == _key(title) for name in names):
        return title
    return next((name for name in names if _key(name) == _key(local_title)), title)


# What makes a recording another one than the studio original.
MARKERS = {
    'live': r'\blive\b|現場|现场|演唱會|演唱会|音樂會|音乐会|concert',
    'cover': r'\bcover(?:ed)?\b|翻唱|致敬|tribute',
    'backing': r'伴奏|karaoke|instrumental|純音樂|纯音乐|backing track|off vocal',
    'remix': r'\b(?:re)?mix\b|混音版|\bdj\b',
    'acoustic': r'acoustic|不插電|不插电|unplugged',
    'piano': r'鋼琴版|钢琴版|piano (?:version|ver)',
    'cantonese': r'粵語版|粤语版|廣東話版|cantonese',
    'mandarin': r'國語版|国语版|mandarin',
    'demo': r'\bdemo\b',
    'speed': r'加速|減速|减速|sped up|slowed|nightcore',
}
REMASTER = re.compile(r'\s*[(（\[]?\s*(?:\d{4}\s*)?(?:remaster(?:ed)?)(?:\s*\d{4})?\s*[)）\]]?\s*$', re.I)
SECONDS = 3


def markers(*texts):
    text = ' '.join(filter(None, texts))
    return {name for name, pattern in MARKERS.items() if re.search(pattern, text, re.I)}


def _bare(name):
    return _key(re.sub(r'[(（\[【].*?[)）\]】]', ' ', REMASTER.sub('', name)))


def find_recording(title, artist, video_title, duration):
    """(status, {title, artist}) of the one catalog recording this audio must be.

    matched: every catalog track with this title or artist, kind of version and length is by one artist under one name.
    ambiguous: several songs, artists or versions fit. none: nothing fits. unavailable: the catalog did not answer.
    """
    title, artist = (title or '').strip(), (artist or '').strip()
    if not duration or not (title or artist):
        return 'none', {}
    try:
        tracks = _store_recordings(' '.join(filter(None, (title or video_title, artist))), int(monotonic() // 3600))
    except (requests.RequestException, ValueError):
        return 'unavailable', {}
    version, heard = markers(title, video_title), _key(video_title or '')
    named = []
    for name, by, length in tracks:
        if artist and _key(by) != _key(artist):
            continue
        if title and _bare(name) != _bare(title):
            continue
        # With no title to go by, the whole catalog title has to stand in the video's own.
        if not title and (len(_bare(name)) < 2 or _bare(name) not in heard):
            continue
        named.append((name, by, length))
    fits = [(name, by) for name, by, length in named if markers(name) == version
            and isinstance(length, (int, float)) and abs(length/1000-duration) <= SECONDS]
    if not fits:
        return 'none', {}
    artists = {_key(by) for _, by, _ in named} if not artist else {_key(by) for _, by in fits}
    names = {_bare(name) for name, _ in fits}
    # Without a known artist, the same title by anybody else in the catalog leaves it open whose it is.
    if len(artists) > 1 or len(names) > 1:
        return 'ambiguous', {}
    name, by = min(fits, key=lambda item: len(item[0]))
    return 'matched', {'title': REMASTER.sub('', name).strip()[:100], 'artist': by[:100]}


def missing_facts(video):
    """Song facts the catalog can add to what was recognised: only blanks, and never who wrote the song."""
    suggestion = (video or {}).get('suggestion') or {}
    known = {field: (suggestion.get(field) or '').strip() for field in ('title', 'artist')}
    if all(known.values()):
        return {'status': 'complete', 'fields': {}}
    status, found = find_recording(known['title'], known['artist'], (video or {}).get('title') or '', (video or {}).get('duration'))
    return {'status': status, 'fields': {field: value for field, value in found.items() if not known[field]}}
