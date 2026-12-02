"""Ask an arranging model (through the relay) which rule-placed embellishments to keep.

The model only selects candidate ids; it cannot add or move notes, and the result is re-checked
for playability afterwards. Only note data and the song title are sent: no audio, URL or account data.
"""
import json
import re
from pathlib import Path

import requests

from . import settings

MODEL = 'claude-opus-5-5'
# Each model is reached through the relay address where its channel is enabled, with its own relay key
# (key_env in .env). The list is edited in the admin console (workbench/settings.py); every model gets the
# same prompt and candidates, so results compare fairly.
MODELS = settings.Live(settings.models)
ENDPOINT = settings.builtin_models()[0]['endpoint']
SYSTEM = (Path(__file__).parent/'prompts'/'embellish.txt').read_text(encoding='utf-8').strip()
NAMES = 'C C# D Eb E F F# G Ab A Bb B'.split()


class EmbellishError(Exception):
    pass


def note_name(pitch):
    return f'{NAMES[pitch % 12]}{pitch//12-1}'


def build_request(title, analysis, state, model=MODEL):
    g, chords, placed = state['grid'], state['chords'], state['placed']
    bars = []
    for bar in range(state['bars']):
        melody = [e for e in placed if e['role'] == 'melody' and bar*16 <= e['step'] < (bar+1)*16]
        bars.append({'bar': bar+1, 'chords': chords[bar*2:bar*2+2],
                     'melody': ' '.join(f"{(e['step'] % 16)/4+1:g}:{note_name(e['pitch'])}" for e in melody)})
    candidates = [{'id': c['id'], 'kind': c['kind'], 'bar': c['bar'], 'beat': c['beat'],
                   'notes': ' '.join(f"{n['string']}弦{n['fret']}品" for n in c['notes'])} for c in state['candidates']]
    draft = {'song': {'title': title, 'key': analysis['key']['name'], 'bpm': g.bpm, 'capo': state['capo'], 'bars': state['bars']},
             'bars': bars, 'candidates': candidates}
    # Generous output budget: reasoning models spend part of it before the JSON answer.
    api_model = MODELS[model]['model'] if model in MODELS else model
    return {'model': api_model, 'max_tokens': 8000,
            'messages': [{'role': 'system', 'content': SYSTEM},
                         {'role': 'user', 'content': json.dumps(draft, ensure_ascii=False, separators=(',', ':'))}]}


def parse_response(data, count):
    try:
        content = data['choices'][0]['message']['content']
        if not isinstance(content, str) or len(content) > 30000:
            raise ValueError('invalid content')
        content = re.sub(r'^```(?:json)?\s*|\s*```$', '', content.strip(), flags=re.I)
        result = json.loads(content)
        if not isinstance(result, dict) or not {'keep', 'summary'} <= set(result) or set(result)-{'keep', 'sections', 'summary'}:
            raise ValueError('invalid fields')
        keep = result['keep']
        if not isinstance(keep, list) or any(type(i) is not int or not 0 <= i < count for i in keep) or len(set(keep)) != len(keep):
            raise ValueError('invalid ids')
        summary = result['summary']
        if not isinstance(summary, str) or not summary.strip():
            raise ValueError('invalid summary')
        sections = []
        for item in result.get('sections') or []:
            span, note = item.get('bars'), item.get('note')
            if (isinstance(span, list) and len(span) == 2 and all(type(x) is int for x in span)
                    and isinstance(note, str) and note.strip()):
                sections.append({'bars': sorted(span), 'note': note.strip()[:80]})
        return {'keep': sorted(keep), 'sections': sections[:12], 'summary': summary.strip()[:400]}
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, json.JSONDecodeError) as exc:
        raise EmbellishError('模型返回的格式无效，已改用规则加花。') from exc


def ask(key, payload, model, timeout=(15, 300), instead='已改用规则加花'):
    """The relay's answer to a chat request, or EmbellishError saying what went wrong and what is used instead."""
    try:
        response = requests.post(settings.endpoint_url(MODELS[model]['endpoint']), headers={'Authorization': 'Bearer '+key}, json=payload,
                                 timeout=timeout, allow_redirects=False)
    except requests.RequestException as exc:
        raise EmbellishError(f'无法连接中转站，{instead}。') from exc
    if response.status_code == 403 and 'quota' in response.text:
        raise EmbellishError(f'中转站余额不足，{instead}。')
    if response.status_code in (401, 403):
        raise EmbellishError(f'中转站拒绝了密钥，{instead}。')
    if response.status_code in (404, 503) and 'model_not_found' in response.text:
        raise EmbellishError(f'这个密钥在中转站上没有开通 {model}，{instead}。')
    if response.status_code == 429:
        raise EmbellishError(f'中转站额度不足或请求过于频繁，{instead}。')
    if not response.ok:
        raise EmbellishError(f'中转站返回错误（HTTP {response.status_code}），{instead}。')
    try:
        return response.json()
    except ValueError as exc:
        raise EmbellishError(f'中转站返回了无法识别的结果，{instead}。') from exc


def request_selection(key, title, analysis, state, model=MODEL, timeout=(15, 300)):
    if model not in MODELS:
        raise EmbellishError('这个加花模型已被管理员移除，已改用规则加花。')
    payload = build_request(title, analysis, state, model)
    data = ask(key, payload, model, timeout)
    result = parse_response(data, len(state['candidates']))
    if state['candidates'] and len(result['keep']) < .15*len(state['candidates']):
        raise EmbellishError('模型几乎删掉了全部加花，已改用规则加花。')
    usage = data.get('usage') if isinstance(data.get('usage'), dict) else {}
    result['usage'] = {k: usage[k] for k in ('prompt_tokens', 'completion_tokens', 'total_tokens') if isinstance(usage.get(k), int)}
    result['request'] = payload
    return result
