"""Ask the arranging model (through the relay) to make a finished piano score flow, before its levels are made.

The model chooses among what piano_flow.py found and may ask for pedal or balance in a range of bars; it cannot write,
move or remove notes. What the recording itself proves wrong is mended with or without it. Only note data, per-bar
loudness numbers and the song title are sent: no audio, URL or account data.
"""
import json
from pathlib import Path

from . import embellish, piano_arrange, piano_flow
from .piano_polish import MODELS, PolishError, number, whole, words

SYSTEM = (Path(__file__).parent/'prompts'/'piano_smooth.txt').read_text(encoding='utf-8').strip()
BAR = piano_flow.BAR
INSTEAD = '只按录音修补不流畅的地方'
RANGES = 24       # Most ranges of bars of one kind.
SUDDEN = 4        # Most bars turned down at once: more would be a fade of the model's own.


def offered(found):
    """What the model may choose from: the doubtful, at most so many."""
    return [c for c in found if not c['certain']][:piano_flow.MOST]


def build_request(title, score, found, loud, model):
    shown = sorted(offered(found)+[c for c in found if c['certain']][:piano_flow.MOST], key=lambda c: c['id'])
    issues = [f"{c['id']} {c['kind']} {c['step']//BAR+1}:{(c['step'] % BAR)/4+1:g} {c['detail']}"+(' ✓' if c['certain'] else '') for c in shown]
    draft = {'song': {'title': title, 'key': score['key'], 'bpm': round(score['bpm']), 'bars': score['bars'], 'kind': piano_arrange.MODES[score['mode']]},
             'bars': piano_flow.described(score, loud), 'issues': issues}
    return {'model': MODELS[model]['model'] if model in MODELS else model, 'max_tokens': 8000,
            'messages': [{'role': 'system', 'content': SYSTEM},
                         {'role': 'user', 'content': json.dumps(draft, ensure_ascii=False, separators=(',', ':'))}]}


def span(value, bars):
    a, b = (whole(x, 1, bars) for x in value)
    if a > b:
        raise ValueError('not a range')
    return [a-1, b-1]


def parse_response(data, bars, found):
    """{'fix', 'pedal', 'balance', 'summary'} with only what is offered in it. A wrong detail is left out."""
    content = ''
    try:
        choice = data['choices'][0]
        content = choice['message']['content']
        if not isinstance(content, str) or len(content) > 60000:
            raise ValueError('no text')
        if choice.get('finish_reason') == 'length':
            raise ValueError('cut short')
        result = json.loads(content[content.index('{'):content.rindex('}')+1])
        allowed = {c['id'] for c in offered(found)}
        lists = {key: result.get(key) or [] for key in ('fix', 'pedal', 'balance')}
        if not any(key in result for key in lists) or not all(isinstance(value, list) for value in lists.values()):
            raise ValueError('no answer')
        pedal, balance, covered = [], [], set()
        for item in lists['pedal'][:RANGES]:
            try:
                pedal.append(span(item, bars))
            except (TypeError, ValueError):
                continue
        low, high = piano_flow.LIFT
        for item in lists['balance'][:RANGES]:
            try:
                over, by = span(item['bars'], bars), whole(item['by'], low, high)
            except (KeyError, TypeError, ValueError):
                continue
            # Two changes of one bar would add up.
            if by and (by > 0 or over[1]-over[0] < SUDDEN) and not covered & set(range(over[0], over[1]+1)):
                covered |= set(range(over[0], over[1]+1))
                balance.append((over, by))
        fix = sorted({i for i in map(number, lists['fix']) if i in allowed})
        return {'fix': fix, 'pedal': pedal, 'balance': balance, 'summary': words(result.get('summary'), 300)}
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
        error = PolishError(f"模型的回答{'太长被截断' if str(exc) == 'cut short' else '格式无效'}，{INSTEAD}。")
        error.answer = content if isinstance(content, str) else ''
        raise error from exc


def request_fixes(key, title, score, found, loud, model):
    """(answer, request, usage)."""
    if model not in MODELS:
        raise PolishError(f'这个模型已被管理员移除，{INSTEAD}。')
    payload = build_request(title, score, found, loud, model)
    data = embellish.ask(key, payload, model, instead=INSTEAD)
    answer = parse_response(data, score['bars'], found)
    answer['answer'] = data['choices'][0]['message']['content'][:30000]
    usage = data.get('usage') if isinstance(data.get('usage'), dict) else {}
    return answer, payload, {k: usage[k] for k in ('prompt_tokens', 'completion_tokens', 'total_tokens') if isinstance(usage.get(k), int)}


def make(score, title, model, key, recording=None, loud=()):
    """(the score, what was done and by whom, the request or None). A failing model leaves what the recording proves."""
    found = piano_flow.find(score, recording)
    about = {'model': model, 'status': 'rules', 'error': None, 'usage': {}, 'summary': '', 'issues': found}
    answer, request = {'fix': [], 'pedal': [], 'balance': []}, None
    if model != 'rules':
        if not key:
            about.update(status='no_key', error=f'没有中转站密钥，{INSTEAD}。')
        else:
            try:
                answer, request, about['usage'] = request_fixes(key, title, score, found, loud, model)
                about.update(status='model', summary=answer['summary'], answer=answer['answer'])
            except PolishError as exc:
                about.update(status='failed', error=str(exc), answer=getattr(exc, 'answer', '')[:8000])
    out, done = piano_flow.mend(score, recording, set(answer['fix']), answer['pedal'], answer['balance'])
    about.update(chosen={k: answer[k] for k in ('fix', 'pedal', 'balance')}, done=done)
    return out, about, request
