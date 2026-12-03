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

from . import kugou, song_titles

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
    'lyricist': r'(?:作詞|作词|填詞|填词|詞|词|lyricists?|lyrics(?: by)?)',
    'composer': r'(?:作曲|曲|composers?|music(?: by)?|composed by)',
}


def credits_from(description):
    """作词 / 作曲 lines exactly as the uploader wrote them; never guessed. "Written by" names no single role."""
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


_LABEL_PART = (
    r'(?:(?:高清|超清|官方|正版|純享|纯享|完整|高音質|高音质|無損|无损|動態|动态|拼音|雙語|双语|中英|中文|繁體|简体)*'
    r'(?:動態歌詞|动态歌词|歌詞版|歌词版|歌詞MV|歌词MV|歌詞|歌词|字幕版|中英字幕|中日字幕|中韓字幕|中文字幕|雙語字幕|双语字幕|繁體字幕|简体字幕|CC字幕|字幕|'
    r'純享版|纯享版|完整版|高清版|超清版|官方版|官方|正版|高音質版?|高音质版?|超高音質|超高音质|無損音質|无损音质|無損版?|无损版?|CD音質|CD音质|'
    r'高清|超清|單曲|单曲|新歌|全球大?首播|大?首播|伴奏版?|純音樂版?|纯音乐版?|現場版?|现场版?|演唱會版?|演唱会版?|拼音|KTV版?|ktv)|'
    r'official(?:\s+(?:hd|4k|music|lyric|lyrics|live|audio|video|m/v|mv|visualizer|visualiser|version))+|'
    r'(?:hd\s+|4k\s+)?(?:music\s*video|lyric\s*video|lyrics?\s*video|pinyin\s*lyrics?|live\s*video|live\s*session|acoustic\s*version|'
    r'eng(?:lish)?\s*sub(?:titles?|s)?|chi(?:nese)?\s*sub(?:titles?|s)?|backing\s*track)|'
    r'official|pinyinlyrics|lyrics?|pinyin|m/v|mv|visualizer|visualiser|audio|karaoke|instrumental|'
    r'live|acoustic|hd|hq|4k|1080p|720p|60fps|hi-res|flac|ost)'
)
LABEL = re.compile(rf'^\s*{_LABEL_PART}(?:\s*[/｜|・·,&+＋\-]\s*{_LABEL_PART}|\s+{_LABEL_PART})*\s*$', re.I)
HASHTAG = re.compile(r'(?<![A-Ga-g])#[^\s#]+')
MUSIC_SYMBOL = re.compile(r'[♪♫♬♩🎵🎶🎧🎤✨🔥💫⭐🌟❤💔💕]+|\ufe0f')
OST_TAG = re.compile(
    r'(?:電視劇|电视剧|電影|电影|網劇|网剧|影集|韓劇|韩剧|陸劇|陆剧|日劇|日剧|泰劇|泰剧|動畫|动画|動漫|动漫|遊戲|游戏|手遊|手游|綜藝|综艺|紀錄片|纪录片)'
    r'\s*[《〈「『【\[][^》〉」』】\]]+[》〉」』】\]]'
    r'(?:\s*(?:同名)?(?:主題曲|主题曲|片頭曲|片头曲|片尾曲|插曲|推廣曲|推广曲|宣傳曲|宣传曲|概念曲|片中曲|印象曲|原聲帶|原声带|OST))?',
    re.I,
)
EXTRA_PAREN = re.compile(
    r'[\(（\[【]\s*(?:(?:feat\.?|ft\.?|featuring|with|合唱|對唱|对唱)\s*[:：]?\s*[^\)）\]】]+|'
    r'(?:19|20)\d{2}(?:年)?)\s*[\)）\]】]',
    re.I,
)
COVER_PAREN = re.compile(r'[\(（\[【]\s*(?:cover|翻唱)[^\)）\]】]*[\)）\]】]', re.I)
UNBRACKETED_NOISE = re.compile(
    r'(?<![A-Za-z0-9])(?:'
    r'official(?:\s+(?:hd|4k|music|lyric|lyrics|live|audio|video|m/v|mv|visualizer|visualiser|version))+|'
    r'(?:hd\s+|4k\s+)?(?:music\s+video|lyric\s+video|lyrics?\s+video|pinyin\s*lyrics?|live\s+video|live\s+session|'
    r'eng(?:lish)?\s+sub(?:titles?|s)?|chi(?:nese)?\s+sub(?:titles?|s)?|backing\s+track)|'
    r'official|pinyinlyrics|lyrics?|pinyin|m/v|mv|visualizer|visualiser|karaoke|ktv|instrumental|'
    r'hd|hq|4k|1080p|720p|60fps|hi-res|flac|ost'
    r')(?![A-Za-z0-9])|'
    r'(?:高清|超清|官方|正版|純享|纯享|完整|高音質|高音质|無損|无损|動態|动态|拼音|雙語|双语|中英|中文|繁體|简体)*'
    r'(?:動態歌詞|动态歌词|歌詞版|歌词版|歌詞MV|歌词MV|字幕版|純享版|纯享版|完整版|高清版|超清版|官方版|'
    r'高音質版|高音质版|超高音質|超高音质|無損音質|无损音质|無損版|无损版|伴奏版|純音樂版|纯音乐版|現場版|现场版|演唱會版|演唱会版|KTV版)|'
    r'(?:動態|动态|拼音|高清|完整|官方)?(?:歌詞|歌词)(?:版|MV)?(?![\u4e00-\u9fff])|'
    r'(?<![\u4e00-\u9fff])(?:中英字幕|中日字幕|中韓字幕|中文字幕|雙語字幕|双语字幕|繁體字幕|简体字幕|CC字幕|字幕|拼音|'
    r'官方|高清|超清|高音質|高音质|無損|无损|CD音質|CD音质|伴奏|單曲|单曲|全球大?首播|大?首播|'
    r'主題曲|主题曲|片頭曲|片头曲|片尾曲|插曲|推廣曲|推广曲|宣傳曲|宣传曲)(?![\u4e00-\u9fff])|'
    r'(?:吉他|鋼琴|钢琴|指彈|指弹|彈唱|弹唱|木吉他|女聲|女声|男聲|男声|抒情|深情|不插電|不插电|翻唱)版(?![\u4e00-\u9fff])',
    re.I,
)
PAIRED_BRACKET = re.compile(
    r'《([^》]+)》|〈([^〉]+)〉|【([^】]+)】|「([^」]+)」|『([^』]+)』|\[([^\]]+)\]|\(([^)]+)\)|（([^）]+)）|“([^”]+)”|"([^"]+)"'
)
ROLE_PREFIX = re.compile(r'^(?:演唱者|演唱|主唱|歌手|翻唱|cover(?:ed)?\s*by|by)\s*[:：]?\s*(.+)$', re.I)
# Who sang the song first, when the video says so. On a cover it is somebody else than the singer heard here.
ORIGINAL_LABEL = r'(?:原唱者|原唱歌手|原唱|original(?:ly)?\s+(?:sung\s+)?(?:by|singer|artist))'
ORIGINAL_PREFIX = re.compile(rf'^{ORIGINAL_LABEL}\s*[:：／/｜|\s]\s*(.+)$', re.I)
COVER_OF = re.compile(r'^(?:翻唱自|cover\s*(?:自|of)|cover(?![a-z]|\s*by\b|\s*ver))\s*[:：]?\s*(.+)$', re.I)
COVER_MARK = re.compile(r'^(?:原唱|翻唱|cover)(?:版|\s*ver(?:sion)?\.?)?$', re.I)
INLINE_ORIGINAL = re.compile(
    rf'(?:^|(?<=[\s｜|/・·》〉」』】）)\]]))原唱(?:者|歌手)?\s*[:：]\s*([^\s｜|()（）\[\]【】《》「」『』–—－]+(?:\s+(?!official\b|lyrics?\b|mv\b|cover\b)[A-Za-z][A-Za-z.\'-]*)*)', re.I)
DASH_SEP = re.compile(r'\s+[-–—－]\s+|(?<=[\u4e00-\u9fff】」》』\]\)）])\s*[-–—－]\s*|\s*[-–—－]\s*(?=[\u4e00-\u9fff【「《『\[\(（])')

_ARTIST_NAMES = """
周杰伦 周杰倫 林俊杰 林俊傑 陈奕迅 陳奕迅 梁静茹 梁靜茹 邓紫棋 鄧紫棋 五月天 孙燕姿 孫燕姿 蔡依林 张学友 張學友
刘德华 劉德華 王菲 张惠妹 張惠妹 莫文蔚 李荣浩 李榮浩 薛之谦 薛之謙 毛不易 赵雷 趙雷 周深 周兴哲 周興哲 告五人
逃跑计划 逃跑計劃 房东的猫 房東的貓 草东没有派对 草東沒有派對 买辣椒也用券 買辣椒也用券 队长 隊長 颜人中 顏人中
汪苏泷 汪蘇瀧 许嵩 許嵩 张杰 張杰 华晨宇 華晨宇 王力宏 陶喆 方大同 萧敬腾 蕭敬騰 田馥甄 伍佰 张信哲 張信哲
李宗盛 罗大佑 羅大佑 光良 张宇 張宇 任贤齐 任賢齊 张韶涵 張韶涵 王心凌 杨丞琳 楊丞琳 郁可唯 张靓颖 張靚穎 那英
李健 朴树 樸樹 许巍 許巍 宋冬野 马頔 馬頔 陈粒 陳粒 郭顶 郭頂 单依纯 單依純 张碧晨 張碧晨 蓝心羽 藍心羽 井胧 井朧
承桓 卢广仲 盧廣仲 韦礼安 韋禮安 茄子蛋 苏打绿 蘇打綠 吴青峰 吳青峰 八三夭 动力火车 動力火車 信乐团 信樂團
陈绮贞 陳綺貞 蔡健雅 戴佩妮 许茹芸 許茹芸 梁咏琪 梁詠琪 郑秀文 鄭秀文 杨千嬅 楊千嬅 容祖儿 容祖兒 张国荣 張國榮
梅艳芳 梅艷芳 谭咏麟 譚詠麟 陈百强 陳百強 陈慧娴 陳慧嫻 李克勤 古巨基 张敬轩 張敬軒 林宥嘉 徐佳莹 徐佳瑩 魏如萱
王杰 王傑 齐秦 齊秦 周华健 周華健 费玉清 費玉清 邓丽君 鄧麗君 刘若英 劉若英 温岚 溫嵐 陈小春 陳小春 郑中基 鄭中基
萧亚轩 蕭亞軒 潘玮柏 潘瑋柏 罗志祥 羅志祥 杨宗纬 楊宗緯 胡夏 胡彦斌 胡彥斌 张震岳 張震嶽 热狗 蔡琴 凤飞飞 鳳飛飛
黄家驹 黃家駒 谢霆锋 謝霆鋒 陈冠希 陳冠希 Twins Beyond S.H.E F.I.R. TANK A-Lin G.E.M. IU Mi2 By2
黄丽玲 黃麗玲 吴映洁 吳映潔 戴爱玲 戴愛玲 家家 丁当 丁噹 徐佳莹 曾沛慈 郭静 郭靜 张栋梁 張棟樑 品冠 曹格 林志炫
动力火车 飞儿乐团 飛兒樂團 苏见信 蘇見信 信 许美静 許美靜 辛晓琪 辛曉琪 万芳 萬芳 陈洁仪 陳潔儀 孙楠 孫楠 韩红 韓紅
毛阿敏 刀郎 凤凰传奇 凤凰傳奇 筷子兄弟 隔壁老樊 王靖雯 程响 程響 任然 阿冗 海来阿木 海來阿木 大籽 小阿七
""".split()
KNOWN_ARTISTS = frozenset(_ARTIST_NAMES)
# 周杰伦 周杰倫: characters that differ between the two forms of one listed name.
NAME_CHARACTERS = str.maketrans({b: a for simplified, traditional in zip(_ARTIST_NAMES, _ARTIST_NAMES[1:])
                                 if len(simplified) == len(traditional) and any(a == b for a, b in zip(simplified, traditional))
                                 for a, b in zip(simplified, traditional) if a != b and a > '\u3400'})

SURNAMES = frozenset(
    '陈陳林黄黃张張李王吴吳刘劉蔡杨楊许許郑鄭谢謝郭洪曾邱廖赖賴周徐苏蘇叶葉庄莊吕呂江何萧蕭罗羅高简簡朱钟鍾彭胡余卢盧潘'
    '颜顏梁赵趙孙孫马馬宋唐韩韓曹邓鄧冯馮程袁于董魏蒋蔣田杜丁沈姜范傅汪戴崔任陆陸姚方金夏谭譚韦韋贾賈邹鄒石熊孟秦薛侯雷白龙龍毛顾顧严嚴温溫蓝藍郁伍齐齊费費莫那朴'
)
SONG_WORDS = frozenset('歌曲愛爱情心夢梦風风雨雪夜天海星月花淚泪笑哭痛傷伤愁戀恋想念記记忘等走回來来去說说聽听看唱我你妳他她們们的了嗎吗呢吧不沒没別别最太好')
EDGE_STRIP = ' -–—－｜|·・/／:：'


def _clean_text(text):
    text = HASHTAG.sub(' ', text or '')
    text = MUSIC_SYMBOL.sub(' ', text)
    return re.sub(r'\s+', ' ', text).strip(EDGE_STRIP)


def _strip_noise(text):
    text = _clean_text(text)
    text = OST_TAG.sub(' ', text)
    text = COVER_PAREN.sub(' ', EXTRA_PAREN.sub(' ', text))
    text = UNBRACKETED_NOISE.sub(' ', text)
    return re.sub(r'\s+', ' ', text).strip(EDGE_STRIP)


def _is_lyric_clause(text):
    s = text.strip()
    if not s:
        return False
    if re.search(r'[，,。；;…～~、]', s) or re.search(r'[！!？?].', s):
        return True
    if len(re.findall(r'[\u4e00-\u9fff]', s)) > 12:
        return True
    return bool(re.search(r'[\u4e00-\u9fff]{3,}\s+[\u4e00-\u9fff]{3,}', s))


def _description_hints(description):
    hints = {'artist': '', 'original': '', 'title': '', 'lyrics': ''}
    lyric_lines = []
    for raw_line in (description or '').splitlines()[:80]:
        line = raw_line.strip()
        if not line:
            continue
        m_original = re.match(rf'^{ORIGINAL_LABEL}\s*[:：／/｜|]\s*(.+)$', line, re.I)
        if m_original:
            hints['original'] = hints['original'] or _strip_noise(m_original[1])[:80]
            continue
        m_art = re.match(r'^(?:翻唱|演唱|主唱|歌手|演唱者|vocal(?:s|ist)?|singer|artist|performed\s+by)\s*[:：／/｜|]\s*(.+)$', line, re.I)
        if m_art and not hints['artist']:
            hints['artist'] = _strip_noise(m_art[1])[:80]
            continue
        m_tit = re.match(r'^(?:歌名|曲名|歌曲|song(?:\s*title|\s*name)?|track(?:\s*name)?)\s*[:：／/｜|]\s*(.+)$', line, re.I)
        if m_tit and not hints['title']:
            hints['title'] = _strip_noise(m_tit[1]).strip('《》〈〉「」『』【】')[:80]
            continue
        lrc = re.sub(r'^(?:\[\d+:\d+(?:\.\d+)?\])+\s*', '', line)
        if lrc != line and lrc:
            lyric_lines.append(lrc)
    if len(lyric_lines) >= 4:
        hints['lyrics'] = '\n'.join(lyric_lines)
    return hints


def _matches_name(part, ref):
    if not part or not ref:
        return False
    p_low, r_low = part.lower(), ref.lower()
    if p_low == r_low or (len(p_low) >= 2 and (p_low in r_low or r_low in p_low)):
        return True
    for tok in re.findall(r'[\u4e00-\u9fff]{2,}|[A-Za-z0-9.]{3,}', part):
        if tok.lower() in r_low:
            return True
    return False


def _same_singer(a, b):
    a, b = (name.translate(NAME_CHARACTERS) for name in (a, b))
    return _matches_name(a, b) or _matches_name(b, a)


def _artist_score(part, other=''):
    s = part.strip()
    if not s:
        return -10
    score = 0
    tokens = re.findall(r'[\u4e00-\u9fff]+|[A-Za-z0-9.&-]+', s)
    if s in KNOWN_ARTISTS or any(tok in KNOWN_ARTISTS for tok in tokens):
        score += 4
    if re.search(r'(?:^|\s)(?:feat\.?|ft\.?|featuring)(?:\s|$)|[&×xX、/／]', s) and len(s) <= 24:
        score += 1
    cjk_parts = re.findall(r'[\u4e00-\u9fff]+', s)
    lat_parts = re.findall(r'[A-Za-z][A-Za-z0-9.\'-]*', s)
    # Bilingual artist credit like "周杰伦 Jay Chou" or "Eric 周興哲".
    if len(cjk_parts) == 1 and 2 <= len(cjk_parts[0]) <= 4 and 1 <= len(lat_parts) <= 3:
        score += 2
    if not cjk_parts and re.fullmatch(r'[A-Za-z][A-Za-z0-9.&-]{1,12}', s) and re.search(r'[0-9.]', s) and re.search(r'[\u4e00-\u9fff]', other):
        score += 2
    if len(cjk_parts) == 1 and not lat_parts and 2 <= len(cjk_parts[0]) <= 3:
        word = cjk_parts[0]
        if word[0] in SURNAMES and not any(ch in SONG_WORDS for ch in word):
            score += 1
    if cjk_parts and not lat_parts:
        joined = ''.join(cjk_parts)
        if re.match(r'^(?:我|你|妳|他|她|我們|我们)', joined) or re.search(r'(?:的|了|嗎|吗|呢|吧|啊|呀|歌|曲|[？?！!])$', s):
            score -= 2
    return score


def _pick_title_artist(left, right, *, hints=None, credits=None, topic_artist='', channel='', lyric_quotes=(), label_before_sep=False):
    hints = hints or {}
    credits = credits or {}
    m_left, m_right = ROLE_PREFIX.match(left), ROLE_PREFIX.match(right)
    if m_left and not m_right:
        return right, _strip_noise(m_left[1])
    if m_right and not m_left:
        return left, _strip_noise(m_right[1])
    if label_before_sep:
        return left, right

    known_artist_refs = [r for r in (hints.get('artist'), hints.get('original'), topic_artist, credits.get('composer'), credits.get('lyricist'), channel) if r]
    left_ref = any(_matches_name(left, ref) for ref in known_artist_refs)
    right_ref = any(_matches_name(right, ref) for ref in known_artist_refs)
    if left_ref and not right_ref:
        return right, left
    if right_ref and not left_ref:
        return left, right
    if hints.get('title'):
        if _matches_name(left, hints['title']) and not _matches_name(right, hints['title']):
            return left, right
        if _matches_name(right, hints['title']) and not _matches_name(left, hints['title']):
            return right, left

    lyric_ref = '\n'.join([*lyric_quotes, hints.get('lyrics') or '']).strip()
    if lyric_ref:
        in_left = len(left) >= 2 and left in lyric_ref
        in_right = len(right) >= 2 and right in lyric_ref
        if in_left and not in_right:
            return left, right
        if in_right and not in_left:
            return right, left

    s_left = _artist_score(left, right)
    s_right = _artist_score(right, left)
    if s_right > s_left:
        return left, right
    return right, left


def _split_space_cjk(plain, **ctx):
    plain = re.sub(r'^(.{2,}?)\s+([\u4e00-\u9fff]{4,}\s+[\u4e00-\u9fff]{4,})$', r'\1', plain).strip(EDGE_STRIP)
    parts = plain.split()
    if len(parts) < 2 or not re.search(r'[\u4e00-\u9fff]', plain):
        return plain, ''
    is_cjk = lambda s: bool(re.fullmatch(r'[\u4e00-\u9fff0-9、]{1,12}[？?！!]?', s)) and bool(re.search(r'[\u4e00-\u9fff]', s))
    is_lat = lambda s: bool(re.fullmatch(r'[A-Za-z][A-Za-z0-9.\'&-]*', s))
    if len(parts) == 2:
        a, b = parts
        if len(re.findall(r'[\u4e00-\u9fff]', a)) >= 6 and len(re.findall(r'[\u4e00-\u9fff]', b)) >= 6:
            if _artist_score(a, b) <= 0 and _artist_score(b, a) <= 0:
                return plain, ''
        return _pick_title_artist(a, b, **ctx)
    # "梁靜茹 Fish Leong 情歌" -> artist="梁靜茹 Fish Leong", title="情歌"
    if is_cjk(parts[0]) and len(parts[0]) <= 5 and is_cjk(parts[-1]) and all(is_lat(p) for p in parts[1:-1]):
        return parts[-1], ' '.join(parts[:-1])
    # "Eric 周興哲 你好不好" -> artist="Eric 周興哲", title="你好不好"
    if is_cjk(parts[-1]) and is_cjk(parts[-2]) and len(parts[-2]) <= 5 and all(is_lat(p) for p in parts[:-2]):
        return parts[-1], ' '.join(parts[:-1])
    # "周杰倫 晴天 Sunny Day" -> artist="周杰倫", title="晴天 Sunny Day"
    if is_cjk(parts[0]) and len(parts[0]) <= 5 and is_cjk(parts[1]) and all(is_lat(p) for p in parts[2:]):
        return ' '.join(parts[1:]), parts[0]
    # "周杰倫 費玉清 千里之外" -> two singers + song title
    if len(parts) == 3 and all(is_cjk(p) for p in parts) and len(parts[0]) <= 4 and len(parts[1]) <= 4 and _artist_score(parts[0]) > 0 and _artist_score(parts[1]) > 0:
        return parts[2], f'{parts[0]} {parts[1]}'
    return plain, ''


def suggest_song(info):
    """Clean song title and the singer heard in the video (never a random YouTube uploader channel).

    original_artist is there only for a cover whose video says who sang the song first."""
    found = _suggest_song(info)
    artist, original = found['artist'], found.pop('original_artist', '')
    if not artist:
        found['artist'] = original  # Nobody else is named: it is the original recording.
    elif original and not _same_singer(original, artist):
        found['original_artist'] = original
    return found


def correct_suggestion(video):
    """The suggestion of a video read before covers were told apart, when the original singer was taken for the performer."""
    saved = video.get('suggestion') or {}
    if 'original_artist' in saved or not saved.get('artist') or not re.search(r'原唱|cover|original', video.get('title') or '', re.I):
        return video
    labels = {'lyricist': '作词', 'composer': '作曲'}
    credits = '\n'.join(f'{label}：{saved[field]}' for field, label in labels.items() if saved.get(field))
    found = suggest_song({**video, 'description': video.get('description') or credits})
    if not found.get('original_artist') or not _same_singer(found['original_artist'], saved['artist']):
        return video
    return {**video, 'suggestion': {**saved, 'artist': found['artist'], 'original_artist': found['original_artist']}}


def _suggest_song(info):
    credits = credits_from(info.get('description'))
    hints = _description_hints(info.get('description'))
    raw_channel = (info.get('channel') or info.get('uploader') or '').strip()
    topic_artist = ''
    if raw_channel.endswith(' - Topic'):
        cand = _clean_text(raw_channel.removesuffix(' - Topic'))
        if cand.lower() not in ('', 'various artists'):
            topic_artist = cand
    clean_channel = _clean_text(raw_channel.removesuffix(' - Topic'))

    yt_title = _strip_noise(info.get('track') or '')
    yt_artist = _clean_text(info.get('artist') or info.get('creator') or '')
    if yt_title and yt_artist:
        return {'title': yt_title[:100], 'artist': yt_artist[:100], 'original_artist': hints['original'], **credits}

    raw = OST_TAG.sub(' ', _clean_text(info.get('title') or ''))
    raw = EXTRA_PAREN.sub(' ', raw)

    title_brackets = []
    lyric_quotes = []
    bracket_artist = ''
    original = ''
    covered = False
    label_before_dash = False

    def title_before_dash(start, end):
        """A note between the first name and the dash belongs to the title: 晴天【歌词】- 周杰伦."""
        before_raw = PAIRED_BRACKET.sub(' ', raw[:start]).strip()
        return bool(before_raw and not DASH_SEP.search(before_raw) and re.match(r'^[-–—－]', raw[end:].lstrip()))

    inline = INLINE_ORIGINAL.search(raw)
    if inline:
        original = _strip_noise(inline[1])
        raw = raw[:inline.start()] + ' ' + raw[inline.end():]

    for m in PAIRED_BRACKET.finditer(raw):
        open_ch = m.group(0)[0]
        inner = next(g for g in m.groups() if g is not None).strip()
        if not inner:
            continue
        m_original = None if open_ch in '《〈' or COVER_MARK.match(inner) else ORIGINAL_PREFIX.match(inner) or COVER_OF.match(inner)
        if m_original or (open_ch not in '《〈' and COVER_MARK.match(inner)):
            if m_original:
                original = original or _strip_noise(m_original[1])
            label_before_dash = label_before_dash or title_before_dash(m.start(), m.end())
            continue
        m_role = re.match(r'^(?:(?:演唱者|演唱|主唱|歌手)\s*[:：]|翻唱\s*[:：\s])\s*(.+)$|^cover(?:ed)?\s*by\s*[:：]?\s*(.+)$', inner, re.I)
        if m_role:
            bracket_artist = bracket_artist or _strip_noise(m_role[1] or m_role[2])
            covered = covered or bool(re.match('翻唱|cover', inner, re.I))
            continue
        if COVER_PAREN.fullmatch(m.group(0)):
            continue
        if LABEL.match(inner):
            label_before_dash = label_before_dash or title_before_dash(m.start(), m.end())
            continue
        if open_ch in ('(', '（', '“', '"'):
            if _is_lyric_clause(inner):
                lyric_quotes.append(inner)
            continue
        before_clean = _strip_noise(PAIRED_BRACKET.sub(' ', raw[:m.start()]))
        if _is_lyric_clause(inner) or len(inner) > 32 or (open_ch != '《' and DASH_SEP.search(before_clean)):
            lyric_quotes.append(inner)
            continue
        if open_ch == '『' and len(before_clean.split()) >= 2 and len(re.findall(r'[\u4e00-\u9fff]+', before_clean)) >= 2:
            lyric_quotes.append(inner)
            continue
        cleaned_inner = _strip_noise(inner)
        if cleaned_inner:
            title_brackets.append((0 if open_ch in ('《', '〈') else 1, m.start(), m.end(), open_ch, cleaned_inner))

    ctx = dict(hints=hints, credits=credits, topic_artist=topic_artist, channel=clean_channel,
               lyric_quotes=lyric_quotes, label_before_sep=label_before_dash)
    title = yt_title
    artist = yt_artist or bracket_artist

    if not title and title_brackets:
        title_brackets.sort(key=lambda item: (item[0], item[1]))
        _, start, end, open_ch, cand = title_brackets[0]
        other_spans = [(s, e, tx) for _, s, e, _, tx in title_brackets[1:]]
        # Keep non-chosen title brackets (e.g. 【梁靜茹】 before 《情歌》) as plain text outside.
        def _outside(a, b):
            pieces, pos = [], a
            for m in PAIRED_BRACKET.finditer(raw, a, b):
                pieces.append(raw[pos:m.start()])
                if any(m.start() == s and m.end() == e for s, e, _ in other_spans):
                    pieces.append(' ' + next(tx for s, e, tx in other_spans if s == m.start()) + ' ')
                pos = m.end()
            pieces.append(raw[pos:b])
            segs = [seg for seg in re.split(r'\s*[｜|]\s*', _strip_noise(''.join(pieces))) if seg and not _is_lyric_clause(seg)]
            return segs[0] if segs else ''

        before = _outside(0, start)
        after = _outside(end, len(raw))
        if before:
            m_role = ROLE_PREFIX.match(before)
            title = cand
            artist = artist or (m_role[1].strip() if m_role else before)
        elif after:
            if open_ch in ('《', '〈'):
                m_role = ROLE_PREFIX.match(after)
                title = cand
                artist = artist or (m_role[1].strip() if m_role else after)
            else:
                title, picked_artist = _pick_title_artist(cand, after, **ctx)
                artist = artist or picked_artist
        else:
            # Whole video title was inside a single bracket, e.g. 《梁靜茹 情歌 歌詞》.
            raw = cand

    if not title:
        plain = _strip_noise(PAIRED_BRACKET.sub(' ', raw))
        pipe_segs = [_strip_noise(seg) for seg in re.split(r'\s*[｜|]\s*', plain)]
        pipe_segs = [seg for seg in pipe_segs if seg and not _is_lyric_clause(seg)]
        if pipe_segs:
            for seg in pipe_segs[1:]:
                m_role = ROLE_PREFIX.match(seg)
                if m_role and not artist:
                    artist = _strip_noise(m_role[1])
            if len(pipe_segs) >= 2 and not DASH_SEP.search(pipe_segs[0]) and len(pipe_segs[0].split()) == 1 and len(pipe_segs[1].split()) == 1:
                t_cand, a_cand = _pick_title_artist(pipe_segs[0], pipe_segs[1], **ctx)
                title, artist = t_cand, artist or a_cand
            else:
                plain = pipe_segs[0]

    if not title:
        dash_segs = [_strip_noise(seg) for seg in DASH_SEP.split(plain)]
        dash_segs = [seg for seg in dash_segs if seg and not _is_lyric_clause(seg)]
        if len(dash_segs) >= 2:
            t_cand, a_cand = _pick_title_artist(dash_segs[0], dash_segs[1], **ctx)
            if covered and not original and _artist_score(a_cand, t_cand) > 0:
                original = a_cand  # 周杰倫 - 晴天 (cover by 小夏)
            title, artist = t_cand, artist or a_cand
        elif dash_segs:
            t_cand, a_cand = _split_space_cjk(dash_segs[0], **ctx)
            title, artist = t_cand, artist or a_cand

    title = _strip_noise(title or hints.get('title') or '') or _clean_text(info.get('title') or '')
    if not artist:
        artist = yt_artist or hints.get('artist') or topic_artist
        if not artist and clean_channel and not re.search(r'channel|music|studio|records|唱片|音樂|音乐|頻道|频道|歌詞|歌词', clean_channel, re.I) and (
            clean_channel in KNOWN_ARTISTS
            or any(tok in KNOWN_ARTISTS for tok in re.findall(r'[\u4e00-\u9fff]+|[A-Za-z0-9.&-]+', clean_channel))
        ):
            artist = clean_channel
    artist = _strip_noise(artist) if artist else ''
    return {'title': title[:100], 'artist': artist[:100], 'original_artist': (original or hints['original'])[:100], **credits}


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
    allowed = bool(duration and duration <= MAX_SECONDS and not live)
    suggestion = suggest_song(info)
    if allowed and not info.get('track'):
        suggestion['title'] = song_titles.confirm_title(suggestion['title'], suggestion['artist'])
    return {
        'video_id': vid, 'url': canonical_url(vid), 'title': info.get('title') or '', 'channel': info.get('channel') or info.get('uploader') or '',
        'channel_url': info.get('channel_url') or info.get('uploader_url') or '', 'duration': duration,
        'upload_date': f'{upload[:4]}-{upload[4:6]}-{upload[6:]}' if len(upload) == 8 else None,
        'view_count': info.get('view_count'), 'thumbnail': cover_url(vid), 'is_live': live,
        'description': (info.get('description') or '')[:2000],
        'allowed': allowed,
        'reason': '直播或预告视频不能转换。' if live else f'视频超过 {MAX_SECONDS//60} 分钟，暂不支持。' if duration > MAX_SECONDS else '' if duration else '无法确定视频时长。',
        'suggestion': suggestion,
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
    title = title or stem
    original = re.search(rf'\s*[\(（\[【]\s*{ORIGINAL_LABEL}\s*[:：]?\s*([^)）\]】]+)[\)）\]】]', title, re.I)
    if original:
        title = (title[:original.start()] + title[original.end():]).strip()
    found = {'title': title[:100], 'artist': (artist or (original[1].strip() if original else ''))[:100]}
    if original and artist and not _same_singer(original[1].strip(), artist):
        found['original_artist'] = original[1].strip()[:100]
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
