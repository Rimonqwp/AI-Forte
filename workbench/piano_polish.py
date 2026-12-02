"""Ask the arranging model (through the relay) how the three levels of a piano score should be played.

The model plans loudness, accompaniment and which of the rule-found touches to use (piano_levels.py); it cannot
write or move notes, and every level is re-checked for playability. Only note data, per-bar loudness numbers and
the song title are sent: no audio, URL or account data.
"""
import json
import re
from pathlib import Path

from . import embellish, piano_arrange, piano_export, piano_flow, piano_levels

SYSTEM = (Path(__file__).parent/'prompts'/'piano_polish.txt').read_text(encoding='utf-8').strip()
BAR = piano_levels.BAR
INSTEAD = '已改用规则编排难易度'
MODELS = embellish.MODELS
PolishError = embellish.EmbellishError


def build_request(title, score, found, loud, model):
    line, recorded = piano_levels.line_of(score), piano_levels.recorded_bars(score)
    bars = []
    for bar in range(score['bars']):
        here = [n for n in line if n['step']//BAR == bar]
        item = {'bar': bar+1, 'chords': score['chords'][bar*2:bar*2+2],
                'melody': ' '.join(f"{(n['step'] % BAR)/4+1:g}:{embellish.note_name(n['pitch'])}" for n in here),
                'vocal': any(n['source'] == 'voice' for n in here)}
        if loud:
            item['loud'] = loud[bar]
        if bar in recorded and score['mode'] != 'original':
            item['recorded'] = True
        bars.append(item)
    offered = []
    for c in found:
        text = f"{c['id']} {c['kind']} {c['step']//BAR+1}:{(c['step'] % BAR)/4+1:g}"
        if c['kind'] == 'slide':
            text += ' 上行' if c['pitches'][0] < c['into'] else ' 下行'
        offered.append(text+(' 全曲结尾' if c['weight'] >= 100 else ''))
    draft = {'song': {'title': title, 'key': score['key'], 'bpm': round(score['bpm']), 'bars': score['bars'], 'kind': piano_arrange.MODES[score['mode']]},
             'textures': {'left': piano_levels.LEFT, 'right': piano_levels.RIGHT}, 'bars': bars, 'candidates': offered}
    # Generous output budget: reasoning models spend part of it before the JSON answer.
    return {'model': MODELS[model]['model'] if model in MODELS else model, 'max_tokens': 8000,
            'messages': [{'role': 'system', 'content': SYSTEM},
                         {'role': 'user', 'content': json.dumps(draft, ensure_ascii=False, separators=(',', ':'))}]}


def whole(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError('not a valid number')
    return value


def number(value):
    """A candidate's id, also when the model repeats the line it stands on ("12 slide 5:1") or wraps it in an object."""
    value = value.get('id') if isinstance(value, dict) else value
    found = re.match(r'\s*(\d+)', str(value)) if isinstance(value, (int, str)) and value is not True else None
    return int(found[1]) if found else None


def words(value, most):
    return value.strip()[:most] if isinstance(value, str) else ''


def parse_response(data, bars, found):
    """The plan, with only known textures, marks and candidates in it. A wrong detail is left out; a plan without
    sections is refused."""
    content = ''
    try:
        choice = data['choices'][0]
        content = choice['message']['content']
        if not isinstance(content, str) or len(content) > 60000:
            raise ValueError('no text')
        if choice.get('finish_reason') == 'length':
            raise ValueError('cut short')
        # Some models explain themselves around the object, or fence it.
        result = json.loads(content[content.index('{'):content.rindex('}')+1])
        sections = []
        for item in sorted(result['sections'], key=lambda s: s['bars'][0]):
            start = whole(item['bars'][0], 1, bars)
            if item['dynamic'] not in piano_levels.MARKS:
                raise ValueError('unknown dynamic')
            if sections and start <= sections[-1]['bars'][0]:
                continue
            chosen = {}
            for hand, options in (('left', piano_levels.LEFT), ('right', piano_levels.RIGHT)):
                given = item.get(hand) or {}
                chosen[hand] = {level: given[level] for level in piano_levels.LEVELS if given.get(level) in options[level]}
            sections.append({'bars': [start, bars], 'name': words(item.get('name'), 12), 'dynamic': item['dynamic'], 'note': words(item.get('note'), 80), **chosen})
        if not 1 <= len(sections) <= 60:
            raise ValueError('no sections')
        sections[0]['bars'][0] = 1
        for one, two in zip(sections, sections[1:]):
            one['bars'][1] = two['bars'][0]-1
        hairpins = []
        for item in (result.get('hairpins') or [])[:40]:
            try:
                a, b = (whole(x, 1, bars) for x in item['bars'])
                if item['kind'] in ('crescendo', 'diminuendo') and a <= b:
                    hairpins.append({'bars': [a, min(b, a+7)], 'kind': item['kind']})
            except (KeyError, TypeError, ValueError):
                continue
        allowed = {c['id']: c['levels'] for c in found}
        given = result.get('touches') or {}
        touches = {level: sorted({i for i in map(number, given.get(level) or ()) if level in allowed.get(i, ())}) for level in piano_levels.LEVELS}
        return {'sections': sections, 'hairpins': hairpins, 'touches': touches, 'summary': words(result.get('summary'), 400)}
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
        error = PolishError(f"模型的回答{'太长被截断' if str(exc) == 'cut short' else '格式无效'}，{INSTEAD}。")
        error.answer = content if isinstance(content, str) else ''
        raise error from exc


def request_plan(key, title, score, found, loud, model):
    """(plan, request, usage)."""
    if model not in MODELS:
        raise PolishError(f'这个模型已被管理员移除，{INSTEAD}。')
    payload = build_request(title, score, found, loud, model)
    data = embellish.ask(key, payload, model, instead=INSTEAD)
    plan = parse_response(data, score['bars'], found)
    plan['answer'] = data['choices'][0]['message']['content'][:30000]
    usage = data.get('usage') if isinstance(data.get('usage'), dict) else {}
    return plan, payload, {k: usage[k] for k in ('prompt_tokens', 'completion_tokens', 'total_tokens') if isinstance(usage.get(k), int)}


def make(score, title, model, key, loud=(), recording=None):
    """(what was decided and by whom, {level: (score, report)}, the request or None). A failing model falls back to rules."""
    found = piano_levels.candidates(score, recording.stops if recording else None)
    about = {'model': model, 'status': 'rules', 'error': None, 'usage': {}}
    plan = request = None
    if model != 'rules':
        if not key:
            about.update(status='no_key', error=f'没有中转站密钥，{INSTEAD}。')
        else:
            try:
                plan, request, about['usage'] = request_plan(key, title, score, found, loud, model)
                about.update(status='model', answer=plan.pop('answer'))
                if not any(plan['touches'].values()):  # A plan without a single touch would be flat.
                    plan['touches'] = piano_levels.rule_plan(score, found, loud)['touches']
            except PolishError as exc:
                about.update(status='failed', error=str(exc), answer=getattr(exc, 'answer', '')[:8000])
    plan = plan or piano_levels.rule_plan(score, found, loud)
    made, mended = {}, {}
    for level in piano_levels.LEVELS:
        made[level], mended[level] = piano_flow.settled(*piano_levels.make_level(score, level, plan, found), recording)
    about.update(plan=plan, candidates=found, mended=mended)
    return about, made, request


def save(folder, made, composer=''):
    """Each level beside its score, with the same files."""
    from . import jobs
    for level, (score, report) in made.items():
        piano_export.export(folder/level, score, composer)
        jobs.write_json(folder/level/'tab.json', score)
        jobs.write_json(folder/level/'check.json', report)
