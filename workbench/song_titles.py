"""Check possible English subtitles on public video titles against the iTunes song catalog."""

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


@lru_cache(maxsize=256)
def _store_tracks(term, hour):
    """Use an hourly cache for successful searches, including empty results."""
    response = requests.get('https://itunes.apple.com/search', params={
        'term': term, 'country': 'HK', 'media': 'music', 'entity': 'song', 'limit': 12,
    }, timeout=(1.5, 2.5))
    response.raise_for_status()
    data = response.json()
    results = data.get('results') if isinstance(data, dict) else None
    if not isinstance(results, list):
        raise ValueError('Invalid iTunes Search response')
    return tuple(
        (item['trackName'], item['artistName'])
        for item in results
        if isinstance(item, dict) and item.get('kind') == 'song'
        and isinstance(item.get('trackName'), str) and isinstance(item.get('artistName'), str)
    )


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
