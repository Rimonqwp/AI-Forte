"""Automatic lyric fetching, parsing, and syllable-to-tablature step alignment.

Places sung characters/words directly beneath their corresponding melody notes on each
16-step guitar tablature bar (`tab['lyrics'] = [{'step': int, 'text': str}, ...]`).
"""
import hashlib
import json
import re
from pathlib import Path

import numpy as np
import requests

from . import arrange

# Bump when alignment changes so lyrics saved in finished jobs' tab.json are realigned.
ALIGN_VERSION = 4

TOKEN_RE = re.compile(r'[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]|[\u3100-\u312f]+|[A-Za-z0-9]+(?:\'[A-Za-z]+)?')
CJK_TITLE_RE = re.compile(r'[0-9]*[\u4e00-\u9fff]+[0-9\u4e00-\u9fff]*')
CJK_RE = re.compile(r'[\u4e00-\u9fff]+')
ZHUYIN_RE = re.compile(r'[\u3100-\u312f]')
LRC_LINE_RE = re.compile(r'^\[(\d+):(\d+(?:\.\d+)?)\]\s*(.*)$')
CREDIT_LINE_RE = re.compile(
    r'^(?:作詞|作词|填詞|填词|作曲|詞曲|词曲|編曲|编曲|監製|监制|製作|制作|演唱|主唱|和聲|和声|吉他|鍵盤|键盘|'
    r'合成器|錄音|录音|混音|母帶|母带|音樂總監|音乐总监|詞|词|曲|編|编|監|监|OP|SP|ISRC|'
    r'lyricist|composer|arranger|arrangement|producer|production|vocal|guitar|keyboard|synthesizer|'
    r'mixing|mastering|recording|music\s+director|chorus)\b.*[:：／/]',
    re.I,
)


def tokenize_phrase(text):
    """Split a lyric phrase into individual CJK characters or Latin words."""
    if not text:
        return []
    return TOKEN_RE.findall(text)


def _clean_query_title(raw):
    if not raw:
        return ''
    # Drop workbench suffix like "· V4 ..." or parenthetical descriptors.
    s = raw.split('·')[0].strip()
    s = re.sub(r'[\(（【\[].*?[\)）】\]]', ' ', s)
    cjk = CJK_TITLE_RE.findall(s)
    if cjk:
        return ' '.join(cjk).strip()
    return re.sub(r'\s+', ' ', s).strip()


def _clean_query_artist(raw):
    if not raw:
        return ''
    s = re.sub(r'《.*?》|【.*?】|\(.*?\)', ' ', raw)
    s = re.sub(r'\b(?:Official|Music|Video|Lyric|MV|HD|4K)\b', ' ', s, flags=re.I)
    cjk = CJK_RE.findall(s)
    if cjk:
        return cjk[0]
    return re.sub(r'\s+', ' ', s).strip()


def _near_cjk(a, b):
    """Same CJK name up to Traditional/Simplified spelling: equal length, at most a quarter of characters differ."""
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b)) <= max(1, len(a) // 4)


def _title_matches(candidate_name, target_title):
    if not candidate_name or not target_title:
        return False
    c_cjk = ''.join(CJK_TITLE_RE.findall(candidate_name))
    t_cjk = ''.join(CJK_TITLE_RE.findall(target_title))
    if c_cjk and t_cjk:
        if t_cjk == c_cjk or (len(t_cjk) >= 3 and (t_cjk in c_cjk or c_cjk in t_cjk)):
            return True
        # 阿拉斯加海灣 / 阿拉斯加海湾: the title written in the other script, possibly with a suffix such as (深情版).
        return len(t_cjk) >= 3 and any(_near_cjk(t_cjk, c_cjk[i:i + len(t_cjk)]) for i in range(len(c_cjk) - len(t_cjk) + 1))
    return target_title.lower() in candidate_name.lower() or candidate_name.lower() in target_title.lower()


def _artist_matches(candidate_artist, target_artist, raw_artist=''):
    if not target_artist and not raw_artist:
        return True
    cand = (candidate_artist or '').lower()
    if not cand:
        return False
    # Check both cleaned CJK artist and any Latin/CJK tokens in raw_artist (e.g. "Eric周興哲", "吳映潔 GEmma Wu", "Michael Wong 光良").
    for src in (target_artist, raw_artist):
        if not src:
            continue
        for tok in re.findall(r'[\u4e00-\u9fff]{2,}|[A-Za-z0-9]{3,}', src):
            t_low = tok.lower()
            if t_low in ('official', 'music', 'video', 'lyric', 'lyrics', 'channel', 'topic'):
                continue
            if t_low in cand:
                return True
            # Handle 1-char Traditional/Simplified difference in 2-3 char Chinese artist names (e.g. 周興哲 vs 周兴哲, 周杰倫 vs 周杰伦, 吳映潔 vs 吴映洁).
            if len(tok) >= 2 and CJK_RE.fullmatch(tok):
                for c_tok in CJK_RE.findall(cand):
                    if len(c_tok) == len(tok) and sum(a == b for a, b in zip(tok, c_tok)) >= len(tok) - 1:
                        return True
    return False


def _lyrics_overlap_ok(lrc_text, plain_lines):
    """If video description already has plain lyrics, verify the LRC is the same song."""
    if not plain_lines or len(plain_lines) < 4:
        return True
    plain_text = [''.join(CJK_RE.findall(line)) for line in plain_lines]
    lrc_text_lines = [''.join(CJK_RE.findall(txt)) for _, txt in parse_lrc_lines(lrc_text or '')]
    plain_chars = set(''.join(plain_text))
    lrc_chars = set(''.join(lrc_text_lines))
    if len(plain_chars) < 10 or len(lrc_chars) < 10:
        return True
    overlap = len(plain_chars & lrc_chars) / max(1, min(len(plain_chars), len(lrc_chars)))
    if overlap >= 0.45:
        return True
    # A description in the other script shares few characters; its lines still match one for one.
    lrc_set = [line for line in lrc_text_lines if len(line) >= 3]
    lines = [line for line in plain_text if len(line) >= 3]
    same = sum(1 for line in lines if any(_near_cjk(line, other) for other in lrc_set))
    return bool(lines) and same / len(lines) >= 0.5


def fetch_synced_lrc(video_info, cache_dir=None, *, allow_network=True, timeout=6):
    """Fetch timestamped LRC lyrics for a video from local cache or LRCLIB."""
    if not isinstance(video_info, dict):
        return None
    vid = (video_info.get('video_id') or '').strip()
    sug = video_info.get('suggestion') or {}
    raw_title = sug.get('title') or video_info.get('title') or ''
    raw_artist = sug.get('artist') or video_info.get('channel') or ''
    title = _clean_query_title(raw_title) or _clean_query_title(video_info.get('title') or '')
    artist = _clean_query_artist(raw_artist)
    duration = video_info.get('duration') or 0
    plain_lines = extract_plain_lyrics(video_info.get('description') or '')

    if not title:
        return None

    cache_path = None
    if cache_dir is not None:
        cdir = Path(cache_dir)
        cdir.mkdir(parents=True, exist_ok=True)
        key = vid if vid and len(vid) >= 6 else hashlib.sha1(f'{title}|{artist}'.encode('utf-8')).hexdigest()[:16]
        cache_path = cdir / f'{key}-v3.json'
        if cache_path.is_file():
            try:
                cached = json.loads(cache_path.read_text(encoding='utf-8'))
                if cached.get('synced_lrc'):
                    return cached['synced_lrc']
                if cached.get('not_found'):
                    return None
            except Exception:
                pass

    if not allow_network:
        return None

    queries = []
    if title and artist:
        queries.append(f'{title} {artist}')
    if title:
        queries.append(title)

    found = {}
    done = set()
    while queries and len(done) < 4:
        q = queries.pop(0)
        if q in done:
            continue
        done.add(q)
        try:
            resp = requests.get('https://lrclib.net/api/search', params={'q': q}, timeout=timeout)
            if not resp.ok:
                continue
            items = resp.json()
        except Exception:
            continue
        if not isinstance(items, list):
            continue
        for it in items:
            if not (isinstance(it, dict) and it.get('syncedLyrics') and _title_matches(it.get('trackName') or '', title)
                    and _artist_matches(it.get('artistName') or '', artist, raw_artist)):
                continue
            found.setdefault(it.get('id') or id(it), it)
            # The same song is often filed under its other script (阿拉斯加海湾 · 蓝心羽): search that spelling too.
            spelled = f"{it.get('trackName') or ''} {it.get('artistName') or ''}".strip()
            if spelled not in done and spelled not in queries:
                queries.append(spelled)

    synced = [it for it in found.values() if _lyrics_overlap_ok(it.get('syncedLyrics') or '', plain_lines)
              and not re.search(r'伴奏|instrumental|karaoke|off vocal', it.get('trackName') or '', re.I)]

    def rank_key(it):
        lrc_s = it.get('syncedLyrics') or ''
        has_zhuyin = 1 if ZHUYIN_RE.search(lrc_s) else 0
        # The cut whose length matches the video is the one whose timestamps fit it.
        dur_diff = abs(float(it.get('duration') or 0) - float(duration)) if duration else 0.0
        return (has_zhuyin, round(dur_diff, 1))

    synced.sort(key=rank_key)
    best_lrc = synced[0]['syncedLyrics'] if synced else None

    if cache_path is not None:
        try:
            payload = {'title': title, 'artist': artist, 'synced_lrc': best_lrc, 'not_found': best_lrc is None}
            cache_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
        except Exception:
            pass
    return best_lrc


PROMO_RE = re.compile(r'頻道|频道|訂閱|订阅|關註|關注|关注|版權|版权|侵權|侵权|subscribe|comment|follow|instagram|facebook|'
                      r'https?://|www\.|音樂公司|音乐公司|試聽|试听', re.I)
LYRIC_MARKER_RE = re.compile(r'(?:歌詞|歌词|lyrics?)\s*(?:在下面|在下方|如下|below)|^[❖◆◇★☆♪♫🎵🎶\s]*(?:歌詞|歌词|lyrics?)[❖◆◇★☆♪♫🎵🎶\s:：]*$', re.I)


def _lyric_block_score(block):
    """How much a description block reads like lyrics: short sung lines count, channel blurbs count against."""
    score = 0
    for ln in block.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        if PROMO_RE.search(ln):
            score -= 3
        elif 1 <= len(tokenize_phrase(ln)) <= 28 and not CREDIT_LINE_RE.match(ln):
            score += 1
    return score


def extract_plain_lyrics(description):
    """Extract clean sung lyric lines from a YouTube video description when present."""
    if not description or len(description.strip()) < 20:
        return []
    text = description
    # If there is an explicit Lyrics section or horizontal rule before the song title, start there.
    m_lyrics = re.search(r'▎\s*Lyrics', text, re.I)
    if m_lyrics:
        text = text[m_lyrics.end():]
    else:
        # Divider lines separate the lyrics from channel blurbs, which may come before or after them.
        blocks = [b for b in re.split(r'(?m)^\s*[—\-_─=═~*·•]{4,}\s*$', text) if b.strip()]
        if len(blocks) > 1:
            text = max(blocks, key=_lyric_block_score)

    m_foot = re.search(r'(?:▎\s*Music\s*Credit|▼\s*Follow|Provided to YouTube|Auto-generated by YouTube)', text, re.I)
    if m_foot and m_foot.start() > 15:
        text = text[:m_foot.start()]

    raw_lines = [ln.strip() for ln in text.splitlines()]
    # Skip initial title / credit block at the top of the lyrics section, stopping once real lyrics start.
    last_credit = -1
    seen_credit = False
    for i, ln in enumerate(raw_lines[:18]):
        if not ln:
            continue
        is_cred = bool(CREDIT_LINE_RE.match(ln) or re.match(r'^(?:【[^】]+】|《[^》]+》)$', ln) or (i <= 2 and ' - ' in ln and len(ln) <= 35))
        if is_cred:
            last_credit = i
            seen_credit = True
        elif seen_credit:
            break
    if last_credit >= 0:
        raw_lines = raw_lines[last_credit + 1:]

    lines = []
    for ln in raw_lines:
        if not ln:
            continue
        if ln.startswith(('http://', 'https://', '🔔', '▎', '▼', '—', '---', '《', '【')):
            continue
        if PROMO_RE.search(ln) or LYRIC_MARKER_RE.search(ln):
            continue
        if CREDIT_LINE_RE.match(ln):
            continue
        # Remove inline stage directions or backing chants in parentheses only if main lyrics remain.
        cleaned = re.sub(r'[\(（][^\)）]{1,15}[\)）]', '', ln).strip() or ln
        toks = tokenize_phrase(cleaned)
        if 1 <= len(toks) <= 28:
            lines.append(cleaned)
    return lines


def parse_lrc_lines(lrc_text):
    """Parse LRC text into sorted `[(time_sec, text), ...]`, preserving empty separator lines."""
    if not lrc_text:
        return []
    parsed = []
    for raw in lrc_text.splitlines():
        m = LRC_LINE_RE.match(raw.strip())
        if not m:
            continue
        t = int(m.group(1)) * 60 + float(m.group(2))
        txt = m.group(3).strip()
        if txt and (CREDIT_LINE_RE.match(txt) or re.match(r'^(?:【[^】]+】|《[^》]+》)$', txt)):
            continue
        parsed.append((t, txt))
    parsed.sort(key=lambda item: item[0])
    return parsed


def align_tokens_to_steps(tokens, notes):
    """Map `M` lyric tokens onto `N` vocal melody notes (`[{'step', 'start', 'end', 'pitch'}]`)."""
    if not tokens or not notes:
        return []
    m, n = len(tokens), len(notes)
    if m == n:
        return [{'step': int(notes[i]['step']), 'text': tokens[i]} for i in range(n)]
    if m < n:
        # More notes than tokens (melisma / tied or repeated notes): assign tokens to the most
        # salient syllable attacks while keeping monotonic order and balanced spacing.
        scores = []
        for j, nt in enumerate(notes):
            dur = nt['end'] - nt['start']
            gap = (nt['start'] - notes[j - 1]['end']) if j > 0 else 0.5
            p_change = (nt['pitch'] != notes[j - 1]['pitch']) if j > 0 else True
            sc = dur * 1.5 + min(0.5, max(0.0, gap)) * 2.5 + (0.25 if p_change else -0.25)
            scores.append(sc)
        dp = {}

        def solve(i, j):
            if i == m:
                return 0.0, ()
            if n - j < m - i:
                return -1e9, ()
            state = (i, j)
            if state in dp:
                return dp[state]
            target_j = i * (n - 1) / max(1, m - 1)
            pos_pen = -0.22 * abs(j - target_j)
            take_sc, take_path = solve(i + 1, j + 1)
            best = (scores[j] + pos_pen + take_sc, (j,) + take_path)
            if j > 0:
                skip = solve(i, j + 1)
                if skip[0] > best[0]:
                    best = skip
            dp[state] = best
            return best

        _, chosen = solve(0, 0)
        return [{'step': int(notes[j]['step']), 'text': tokens[i]} for i, j in enumerate(chosen)]

    # More tokens than notes: group extra fast syllables onto the longest notes in order.
    counts = [1] * n
    extra = m - n
    order = sorted(range(n), key=lambda j: (notes[j]['end'] - notes[j]['start']), reverse=True)
    for k in range(extra):
        counts[order[k % n]] += 1
    out = []
    cur = 0
    for j in range(n):
        c = counts[j]
        out.append({'step': int(notes[j]['step']), 'text': ''.join(tokens[cur:cur + c])})
        cur += c
    return out


def _extract_tab_voice_notes(tab):
    """Extract sorted unique-step vocal melody notes with real recording timestamps."""
    events = tab.get('events') or []
    if not events:
        return []
    g = arrange.Grid(tab['bpm'], tab['t0'], {}, '', tuple(tab.get('beats', ())))
    voice_evs = sorted(
        (e for e in events if e.get('role') == 'melody' and e.get('source') == 'voice'),
        key=lambda e: (e['step'], e['string']),
    )
    if len(voice_evs) < 8:
        voice_evs = sorted(
            (e for e in events if e.get('role') == 'melody'),
            key=lambda e: (e['step'], e['string']),
        )
    notes = []
    for e in voice_evs:
        s0 = int(e['step'])
        if notes and notes[-1]['step'] == s0:
            continue
        s1 = s0 + max(1, int(e.get('steps', 1)))
        notes.append({
            'step': s0,
            'start': float(g.time_of(s0)),
            'end': float(g.time_of(s1)),
            'pitch': int(e.get('pitch', 60)),
        })
    return notes


def _estimate_lrc_offset(lines, notes):
    """Estimate a small global time offset (in [-2.5s, +2.5s]) between LRC timestamps and audio."""
    non_empty = [t for t, txt in lines if txt][:12]
    if not non_empty or not notes:
        return 0.0
    phrase_starts = [notes[0]['start']]
    for k in range(1, len(notes)):
        if notes[k]['start'] - notes[k - 1]['end'] >= 0.25:
            phrase_starts.append(notes[k]['start'])
    if not phrase_starts:
        return 0.0

    best_delta = 0.0
    best_score = -1e9
    for step_i in range(-20, 21):
        delta = step_i * 0.1
        score = -0.45 * abs(delta)
        for t in non_empty:
            target = t + delta
            dist = min(abs(ps - target) for ps in phrase_starts)
            if dist <= 0.55:
                score += 1.0 - dist
        if score > best_score:
            best_score = score
            best_delta = delta
    return best_delta


def _melody_slots(tab, grid):
    """Per-step onset kind for the tab's melody: 2 = sung (voice) onset, 1 = other melody onset."""
    kinds = {}
    for e in tab.get('events') or ():
        if e.get('role') != 'melody':
            continue
        s = int(e['step'])
        kinds[s] = max(kinds.get(s, 0), 2 if e.get('source') == 'voice' else 1)
    return kinds


def _place_line(tokens, start, end, lo_step, hi_step, grid, kinds, gap_before):
    """Place one line's tokens on increasing steps in `[lo_step, hi_step)` by time and melody onsets.

    Each syllable is expected at an even pace from the line's (LRC) start; sung onsets are preferred,
    other melody onsets and free steps are allowed so a line never borrows the next line's notes and
    fast syllables are not glued together while room remains.
    """
    m = len(tokens)
    slots = list(range(lo_step, hi_step))
    if not slots:
        return []
    if len(slots) < m:
        # Not enough room: one token per step, the rest joined onto the last step.
        head = [{'step': s, 'text': tok} for s, tok in zip(slots, tokens)]
        head[-1]['text'] += ''.join(tokens[len(slots):])
        return head
    times = [grid.time_of(s) for s in slots]
    pace = min(0.55, max(0.14, (end - start) * 0.85 / m))
    expected = [start + k * pace for k in range(m)]
    voice_before = [0]
    for s in slots:
        voice_before.append(voice_before[-1] + (kinds.get(s) == 2))

    def bonus(j, k):
        kind = kinds.get(slots[j], 0)
        b = 1.2 if kind == 2 else 0.6 if kind == 1 else 0.0
        if k == 0 and kind == 2 and gap_before.get(slots[j], 0) >= 0.15:
            b += 0.5
        return b

    n = len(slots)
    inf = float('inf')
    cost = [[inf] * n for _ in range(m)]
    back = [[-1] * n for _ in range(m)]
    for j in range(n - m + 1):
        cost[0][j] = 2.0 * abs(times[j] - expected[0]) - bonus(j, 0)
    for k in range(1, m):
        best, arg = inf, -1
        for j in range(k, n - (m - 1 - k)):
            # Running minimum over predecessors i < j; skipping sung onsets inside the line costs a little.
            i = j - 1
            cand = cost[k - 1][i] - 0.5 * voice_before[i + 1]
            if cand < best:
                best, arg = cand, i
            if arg < 0:
                continue
            here = 0.7 * abs(times[j] - expected[k]) - bonus(j, k) + best + 0.5 * voice_before[j]
            cost[k][j], back[k][j] = here, arg
    j = min(range(n), key=lambda x: cost[m - 1][x])
    chosen = []
    for k in range(m - 1, -1, -1):
        chosen.append(j)
        j = back[k][j]
    chosen.reverse()
    return [{'step': slots[j], 'text': tok} for j, tok in zip(chosen, tokens)]


def _wide_lrc_offset(lines, notes, limit=15.0):
    """Detect a large LRC-to-audio shift (e.g. an MV intro) that the fine search cannot reach.

    Accepts it only when sung phrase starts clearly prefer it over every small shift and the
    voiced spans of the recording agree, so songs without clear breath gaps keep their timing.
    """
    starts = [t for t, txt in lines if tokenize_phrase(txt)]
    phrases = [notes[0]['start']] + [notes[k]['start'] for k in range(1, len(notes))
                                      if notes[k]['start'] - notes[k - 1]['end'] >= 0.25]
    if len(starts) < 8 or len(phrases) < 10:
        return 0.0
    ps = np.array(phrases)
    shifts = np.round(np.arange(-limit, limit + 0.05, 0.1), 1)
    hits = np.array([np.mean([np.min(np.abs(ps - (s + d))) <= 0.35 for s in starts]) for d in shifts])
    small = np.abs(shifts) <= 2.5
    best = float(shifts[hits.argmax()])
    if abs(best) <= 2.5 or hits.max() < max(0.3, hits[small].max() + 0.1):
        return 0.0
    # Voiced time in the recording against the time each lyric line is being sung.
    size = int((max(n['end'] for n in notes) + limit + 10) * 10)
    voiced = np.zeros(size)
    for n in notes:
        voiced[int(n['start'] * 10):int(n['end'] * 10) + 1] = 1
    voiced -= voiced.mean()

    def agreement(d):
        sung = np.zeros(size)
        for i, (t, txt) in enumerate(lines):
            k = len(tokenize_phrase(txt))
            if not k:
                continue
            nxt = lines[i + 1][0] if i + 1 < len(lines) else t + 8.0
            a, b = int((t + d) * 10), int((min(nxt, t + 0.3 * k + 0.6) + d) * 10)
            sung[max(0, a):max(0, min(size, b))] = 1
        sung -= sung.mean()
        return float(sung @ voiced) / (np.linalg.norm(sung) * np.linalg.norm(voiced) + 1e-9)

    agree = np.array([agreement(d) for d in shifts])
    return best if abs(float(shifts[agree.argmax()]) - best) <= 0.6 else 0.0


def align_lrc_to_tab(lrc_text, tab):
    """Align timestamped LRC lyrics to the tablature's steps, guided by the sung melody notes."""
    lines = parse_lrc_lines(lrc_text)
    notes = _extract_tab_voice_notes(tab)
    if not lines or not notes:
        return []
    grid = arrange.Grid(tab['bpm'], tab['t0'], {}, '', tuple(tab.get('beats', ())))
    total = int(tab.get('bars') or (max(int(e['step']) for e in tab['events']) // 16 + 1)) * 16
    kinds = _melody_slots(tab, grid)
    gap_before = {}
    for k, nt in enumerate(notes):
        gap_before[nt['step']] = nt['start'] - notes[k - 1]['end'] if k else 2.0

    shift = _wide_lrc_offset(lines, notes)
    if shift:
        lines = [(t + shift, txt) for t, txt in lines]
    delta = _estimate_lrc_offset(lines, notes)
    if abs(delta) >= 0.2:
        lines = [(t + delta, txt) for t, txt in lines]

    aligned = []
    last = -1
    first = grid.time_of(0) - 0.5
    for idx, (start, txt) in enumerate(lines):
        tokens = tokenize_phrase(txt)
        if not tokens or start < first:  # sung before the tablature begins
            continue
        nxt = lines[idx + 1][0] if idx + 1 < len(lines) else start + 8.0
        end = min(nxt, start + max(4.0, 0.6 * len(tokens)))
        lo = max(last + 1, 0, grid.to_step(start - 0.45))
        hi = min(total, grid.to_step(end - 0.05))
        placed = _place_line(tokens, start, end, lo, hi, grid, kinds, gap_before)
        if placed:
            aligned.extend(placed)
            last = placed[-1]['step']
    return aligned


def align_plain_lyrics_to_tab(plain_lines, tab):
    """Align un-timestamped lyric lines (from video description) across detected vocal phrases."""
    notes = _extract_tab_voice_notes(tab)
    line_tokens = [tokenize_phrase(ln) for ln in (plain_lines or ()) if tokenize_phrase(ln)]
    if not line_tokens or not notes:
        return []

    # Group vocal notes into phrases separated by clear breath pauses (>= 0.35s),
    # dropping isolated 1-note noise blips surrounded by > 1.5s silence.
    raw_phrases = []
    cur = [notes[0]]
    for nt in notes[1:]:
        if nt['start'] - cur[-1]['end'] >= 0.35:
            raw_phrases.append(cur)
            cur = [nt]
        else:
            cur.append(nt)
    raw_phrases.append(cur)

    cleaned_notes = []
    for idx, ph in enumerate(raw_phrases):
        prev_gap = (ph[0]['start'] - raw_phrases[idx - 1][-1]['end']) if idx > 0 else 2.0
        next_gap = (raw_phrases[idx + 1][0]['start'] - ph[-1]['end']) if idx + 1 < len(raw_phrases) else 2.0
        if len(ph) == 1 and prev_gap >= 1.2 and next_gap >= 1.2 and (ph[0]['end'] - ph[0]['start']) < 0.25:
            continue
        cleaned_notes.extend(ph)
    if not cleaned_notes:
        cleaned_notes = notes

    # Partition `cleaned_notes` into `len(line_tokens)` contiguous segments snapping to breath gaps.
    n_notes = len(cleaned_notes)
    n_lines = len(line_tokens)
    total_toks = max(1, sum(len(t) for t in line_tokens))
    cum_toks = 0
    bounds = [0]
    for i in range(n_lines - 1):
        cum_toks += len(line_tokens[i])
        expected = cum_toks / total_toks * n_notes
        prev_b = bounds[-1]
        remaining_lines = n_lines - 1 - i
        lo = max(prev_b + 1, int(expected) - 6)
        hi = min(n_notes - remaining_lines, int(expected) + 7)
        if lo > hi:
            bounds.append(min(n_notes - 1, prev_b + 1))
            continue
        best_k = max(prev_b + 1, min(n_notes - remaining_lines, round(expected)))
        best_sc = -1e9
        for k in range(lo, hi + 1):
            gap = cleaned_notes[k]['start'] - cleaned_notes[k - 1]['end']
            ioi = cleaned_notes[k]['start'] - cleaned_notes[k - 1]['start']
            sc = min(1.5, max(0.0, gap)) * 2.5 + min(1.0, ioi) * 0.8 - 0.28 * abs(k - expected)
            if sc > best_sc:
                best_sc = sc
                best_k = k
        bounds.append(best_k)
    bounds.append(n_notes)

    aligned = []
    for toks, a, b in zip(line_tokens, bounds[:-1], bounds[1:]):
        if b > a:
            aligned.extend(align_tokens_to_steps(toks, cleaned_notes[a:b]))
    return aligned


def lyrics_for_tab(tab, video_info=None, *, cache_dir=None, allow_network=True):
    """Return `[{'step': int, 'text': str}, ...]` aligned to `tab`, using LRC first then description."""
    if not isinstance(tab, dict) or not tab.get('events'):
        return []
    lrc = fetch_synced_lrc(video_info, cache_dir=cache_dir, allow_network=allow_network)
    if lrc:
        aligned = align_lrc_to_tab(lrc, tab)
        if aligned:
            return aligned
    desc = (video_info or {}).get('description') or ''
    plain = extract_plain_lyrics(desc)
    if plain:
        return align_plain_lyrics_to_tab(plain, tab)
    return []
