"""Difficulty levels: the tune stays, hands can play them, and any plan only uses what the rules found."""
import json
import xml.etree.ElementTree as ET

import mido
import pytest

from tests.test_piano_arrange import made
from workbench import embellish, piano_arrange as pa, piano_export, piano_levels as pl, piano_polish as pp


def song():
    """A sung song of two-bar phrases that end on a long note and breathe, over a bass and chords."""
    score = dict(made('solo')[0], bars=24, chords=['C', 'Am']*24, pedals=[{'step': i*8, 'steps': 8} for i in range(48)])
    score['beats'] = [i*.5 for i in range(97)]
    def one(step, steps, pitch, hand='R', role='melody', source='voice'):
        return {'step': step, 'steps': steps, 'pitch': pitch, 'hand': hand, 'role': role, 'velocity': 80, 'source': source}
    notes = []
    for bar in range(0, 24, 2):
        at = bar*16
        notes += [one(at, 4, 67), one(at+4, 4, 76), one(at+8, 8, 72), one(at+16, 2, 69), one(at+18, 2, 71), one(at+20, 6, 72)]
        notes += [one(at, 4, 64, role='inner', source='harmony')]
        for half in range(4):
            low = at+half*8
            notes += [one(low, 4, 36, 'L', 'bass', 'harmony'), one(low+4, 4, 48, 'L', 'accompaniment', 'harmony')]
    return dict(score, notes=sorted(notes, key=lambda n: (n['step'], n['hand'], n['pitch'])))


def every(found):
    return {level: [c['id'] for c in found if level in c['levels']] for level in pl.LEVELS}


def plan_with(score, found, **changes):
    return dict(pl.rule_plan(score, found), **changes)


def line(score):
    return {n['step']: n['pitch'] for n in pl.line_of(score)}


@pytest.mark.parametrize('mode', pa.MODES)
@pytest.mark.parametrize('left,right', [(l, r) for l in ('single', 'block', 'original', 'broken', 'octave', 'arpeggio') for r in ('melody', 'harmony', 'octaves', 'chords')])
def test_every_texture_is_playable_and_keeps_the_tune(mode, left, right):
    score = song() if mode == 'solo' else made(mode)[0]
    found = pl.candidates(score)
    plan = plan_with(score, found, touches=every(found))
    for s in plan['sections']:
        s['left'] = dict.fromkeys(pl.LEVELS, left)
        s['right'] = dict.fromkeys(pl.LEVELS, right)
    before, before_text = line(score), json.dumps(score)
    for level in pl.LEVELS:
        out, report = pl.make_level(score, level, plan, found)
        assert report['problems'] == []
        after = line(out)
        assert all(before[step] == pitch for step, pitch in after.items())
        sung = {n['step'] for n in pl.line_of(score) if n['source'] == 'voice'}
        assert sung <= set(after)
        for n in out['notes']:
            assert set(n) == set(pa.NOTE_FIELDS) and 1 <= n['velocity'] <= 127 and n['step']+n['steps'] <= score['bars']*16
        for p in out['pedals']:
            assert p['steps'] >= 1 and p['step']+p['steps'] <= score['bars']*16
        json.dumps([out, report])
    assert json.dumps(score) == before_text  # The score itself is the level called none.


def test_levels_get_harder():
    score = song()
    found = pl.candidates(score)
    levels = {level: pl.make_level(score, level, pl.rule_plan(score, found), found) for level in pl.LEVELS}
    attacks = [len({(n['step'], n['hand']) for n in out['notes']}) for out, _ in levels.values()]
    assert attacks == sorted(set(attacks)) and levels['easy'][1]['notes'] < levels['hard'][1]['notes']
    stars = [out['level'] for out, _ in levels.values()]
    assert stars == sorted(set(stars))
    assert levels['easy'][1]['max_fingers'] <= 3 and levels['easy'][1]['max_span'] <= 12


def test_loudness_follows_the_marks_and_hairpins():
    score = song()
    sections = [{'bars': [1, 12], 'dynamic': 'p', 'left': {}, 'right': {}}, {'bars': [13, 24], 'dynamic': 'ff', 'left': {}, 'right': {}}]
    plan = {'sections': sections, 'hairpins': [{'bars': [11, 12], 'kind': 'crescendo'}], 'touches': {}, 'summary': ''}
    out, _ = pl.make_level(score, 'medium', plan, [])
    def mean(a, b):
        here = [n['velocity'] for n in out['notes'] if a <= n['step']//16 < b and n['role'] == 'melody']
        return sum(here)/len(here)
    assert mean(4, 10) < mean(10, 12) < mean(12, 20)
    assert [d['mark'] for d in out['expression']['dynamics']] == ['p', 'ff']
    for n in out['notes']:  # Nothing covers the tune.
        top = max((m['velocity'] for m in out['notes'] if m['step'] == n['step'] and m['role'] == 'melody'), default=None)
        assert n['role'] == 'melody' or top is None or n['velocity'] <= top


def test_a_stop_is_silent_and_a_pause_takes_time_only_alone():
    score = song()
    found = pl.candidates(score)
    stop = next(c for c in found if c['kind'] == 'stop')
    out, _ = pl.make_level(score, 'hard', plan_with(score, found, touches={'hard': [stop['id']]}), found)
    a, b = stop['step'], stop['step']+stop['steps']
    assert not any(n['step'] < b and n['step']+n['steps'] > a for n in out['notes'])
    assert not any(p['step'] < b and p['step']+p['steps'] > a for p in out['pedals'])
    assert pl.stretch_at(out, a-8) == 0 < pl.stretch_at(out, b+8) and out['beats'] == score['beats']


def test_runs_and_grace_notes_belong_to_the_key_and_lead_into_the_tune():
    score = song()
    found = pl.candidates(score)
    scale, tune = pl.scale_of(score), line(score)
    kinds = {c['kind'] for c in found}
    assert {'slide', 'stop', 'fermata', 'ritardando', 'roll'} <= kinds
    for c in found:
        if c['kind'] in ('grace', 'slide'):
            assert all(p % 12 in scale for p in c['pitches']) and tune[c['step']] == c['into'] and 'easy' not in c['levels']
    out, _ = pl.make_level(score, 'hard', plan_with(score, found, touches=every(found)), found)
    assert out['expression']['graces'] and out['expression']['fermatas'] and out['expression']['rolls']


def test_the_files_say_the_same(tmp_path):
    score = song()
    found = pl.candidates(score)
    out, _ = pl.make_level(score, 'hard', plan_with(score, found, touches=every(found)), found)
    piano_export.export(tmp_path, out)
    piano_export.export(tmp_path/'none', score)
    small, _ = pl.ornaments(out)
    assert small and sum(1 for m in mido.MidiFile(tmp_path/'piano.mid') if m.type == 'note_on') == len(out['notes'])+len(small)
    longer = mido.MidiFile(tmp_path/'piano.mid').length-mido.MidiFile(tmp_path/'none'/'piano.mid').length
    assert longer > .5
    tree = ET.parse(tmp_path/'piano.musicxml').getroot()
    assert len(list(tree.iter('grace'))) == len(small) and len(list(tree.iter('fermata'))) and len(list(tree.iter('caesura')))
    assert len(list(tree.iter('dynamics'))) == len(out['expression']['dynamics'])


ANSWER = {'sections': [{'bars': [1, 10], 'name': '主歌', 'dynamic': 'p', 'left': {'easy': 'single', 'hard': 'nothing'}, 'right': {}, 'note': ''},
                       {'bars': [12, 24], 'name': '副歌', 'dynamic': 'f', 'left': {}, 'right': {}}],
          'hairpins': [{'bars': [9, 10], 'kind': 'crescendo'}, {'bars': [0, 3], 'kind': 'crescendo'}, {'bars': 'x'}],
          'touches': {'easy': [], 'medium': [], 'hard': []}, 'summary': '思路'}


def reply(content, **choice):
    return {'choices': [dict({'message': {'content': content if isinstance(content, str) else json.dumps(content)}}, **choice)], 'usage': {'total_tokens': 9}}


def test_an_answer_is_read_strictly_and_repaired_where_that_is_harmless():
    found = pl.candidates(song())
    slide = next(c['id'] for c in found if c['kind'] == 'slide')
    body = dict(ANSWER, touches={'easy': [slide, 99999], 'medium': [f'{slide} slide 3:1', {'id': slide}], 'hard': [slide, slide, True, None]})
    plan = pp.parse_response(reply('好的：\n```json\n'+json.dumps(body)+'\n```'), 24, found)
    assert [s['bars'] for s in plan['sections']] == [[1, 11], [12, 24]]
    assert plan['sections'][0]['left'] == {'easy': 'single'}
    assert plan['hairpins'] == [{'bars': [9, 10], 'kind': 'crescendo'}]
    assert plan['touches'] == {'easy': [], 'medium': [slide], 'hard': [slide]}
    for bad in ('没有 JSON', '{}', dict(ANSWER, sections=[]), dict(ANSWER, sections=[{'bars': [1, 4], 'dynamic': 'loud'}])):
        with pytest.raises(pp.PolishError, match='格式无效'):
            pp.parse_response(reply(bad), 24, found)
    with pytest.raises(pp.PolishError, match='截断'):
        pp.parse_response(reply(ANSWER, finish_reason='length'), 24, found)


def test_only_notes_loudness_and_the_title_are_sent(monkeypatch):
    score, sent = song(), []
    class Answer:
        ok, status_code = True, 200
        def json(self):
            return reply(ANSWER)
    monkeypatch.setattr(embellish.requests, 'post', lambda url, **kwargs: sent.append(kwargs['json']) or Answer())
    about, levels, request = pp.make(score, '测试曲', 'claude-opus-5-5', 'k', [-3]*score['bars'])
    assert about['status'] == 'model' and set(levels) == set(pl.LEVELS)
    assert any(about['plan']['touches'].values())  # An answer without touches takes those of the rules.
    body = json.loads(sent[0]['messages'][1]['content'])
    assert set(body) == {'song', 'textures', 'bars', 'candidates'} and 'http' not in sent[0]['messages'][1]['content']
    assert all(set(b) <= {'bar', 'chords', 'melody', 'vocal', 'loud', 'recorded'} for b in body['bars'])


def test_an_empty_account_is_not_reported_as_a_wrong_key(monkeypatch):
    class Refused:
        ok, status_code, text = False, 403, '{"error":{"code":"insufficient_user_quota"}}'
    monkeypatch.setattr(embellish.requests, 'post', lambda url, **kwargs: Refused())
    about, levels, _ = pp.make(song(), '', 'claude-opus-5-5', 'k')
    assert about['status'] == 'failed' and '余额不足' in about['error'] and set(levels) == set(pl.LEVELS)


def test_a_written_chord_name_gives_its_tones():
    assert pl.tones_of('C#m7b5/E') == (1, 4, 7, 11) and pl.tones_of('Bb7') == (10, 2, 5, 8) and pl.tones_of('Am') == (9, 0, 4) and pl.tones_of('') == ()
