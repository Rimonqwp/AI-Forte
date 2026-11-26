"""Switching a finished tab between embellishment versions: none, all rule ones, and each model's choice."""
import pytest

pytest.importorskip('guitarpro')
pytest.importorskip('mido')

from test_workbench import relay_state  # noqa: E402
from workbench import arrange, embellish, jobs  # noqa: E402

TITLE = '测试歌曲 - fingerstyle'
OWN, OTHER = 'claude-opus-5-5', 'gemini-4-argon'


def finished_job(folder, *, keep_state=True):
    """A job folder as do_arrange, do_embellish and do_check leave it, with OWN keeping every other candidate."""
    analysis, state = relay_state()  # a melody with phrase endings, so the rules place embellishments
    assert len(state['candidates']) >= 3
    for name, placed in (('rules', state['placed']), ('plain', state['plain'])):
        data, text, problems, fingering = arrange.checked(placed, state['capo'], state['bars'], state['chords'], state['grid'], TITLE)
        jobs.write_json(folder/'arrangement'/name/'tab.json', data)
        jobs.write_json(folder/'arrangement'/name/'check.json', arrange.report_for(data, problems, fingering))
    jobs.write_json(folder/'arrangement'/'candidates.json', state['candidates'])
    jobs.write_json(folder/'analysis.json', analysis)
    if keep_state:
        jobs.save_arrangement_state(folder, state)
    keep = [c['id'] for c in state['candidates']][::2]
    selection = {'model': OWN, 'status': 'model', 'keep': keep, 'sections': [], 'summary': '保留一半', 'error': None}
    final = folder/'arrangement'/'final'
    data, report, chosen = jobs.apply_embellishment(final, state, selection, TITLE, analysis['key']['name'], log=lambda *_: None)
    data['lyrics'] = [{'step': 0, 'text': '啦'}]
    jobs.write_json(final/'tab.json', data)
    jobs.write_json(final/'check.json', report)
    jobs.write_json(final/'embellish.json', chosen)
    return state


def test_every_job_switches_between_its_own_model_all_rules_and_no_embellishment(tmp_path):
    state = finished_job(tmp_path)
    options = jobs.embellishment_options(tmp_path, {OWN: 'k', OTHER: None})
    others = [(m, False) for m in embellish.MODELS if m != OWN]
    assert [(o['id'], o['ready']) for o in options] == [('final', True), *others, ('rules', True), ('plain', True)]
    assert options[0]['label'] == 'Claude Opus 5.5 加花' and options[1]['key'] is False
    assert {'gemini-4-carbon', 'gemini-4-hydrogen'} <= set(embellish.MODELS)

    plain = jobs.embellishment_version(tmp_path, 'plain')
    assert plain['embellish']['status'] == 'none' and not any(c['kept'] for c in plain['embellish']['candidates'])
    assert all(e['role'] != 'ornament' and not e['tech'] and not e['vibrato'] for e in plain['tab']['events'])
    rules = jobs.embellishment_version(tmp_path, 'rules')
    assert all(c['kept'] for c in rules['embellish']['candidates'])
    final = jobs.embellishment_version(tmp_path, 'final')
    techniques = lambda version: sum(bool(e['tech'] or e['vibrato'] or e['role'] == 'ornament') for e in version['tab']['events'])
    # All rule embellishments > the model's half of them > none.
    assert techniques(rules) == len(state['candidates']) > techniques(final) == len(final['embellish']['kept']) > techniques(plain) == 0
    # Song facts and lyrics carry over to the versions that were saved without them.
    assert plain['tab']['title'] == TITLE and plain['tab']['lyrics'] == [{'step': 0, 'text': '啦'}] and plain['tab']['level'] >= 1
    assert jobs.embellishment_version(tmp_path, OTHER) is None and jobs.embellishment_version(tmp_path, 'nope') is None
    assert len(state['candidates']) == len(rules['embellish']['candidates'])


def test_another_model_embellishes_the_saved_arrangement_once(tmp_path, monkeypatch):
    state = finished_job(tmp_path)
    ids = [c['id'] for c in state['candidates']]
    calls = []

    def choose(key, title, analysis, restored, model):
        calls.append((key, title, model))
        assert [c['id'] for c in restored['candidates']] == ids and restored['grid'] == state['grid']
        return {'keep': ids[:2], 'sections': [{'bars': [1, 4], 'note': '只在开头加花'}], 'summary': '克制',
                'usage': {}, 'request': {'model': model}}

    monkeypatch.setattr(embellish, 'request_selection', choose)
    job = {'id': 'job', 'video': {'title': '视频标题', 'suggestion': {'title': '测试歌曲'}}}
    store = type('Store', (), {'folder': lambda self, job_id: tmp_path})()
    made = jobs.embellish_with_model(store, job, OTHER, {OTHER: 'relay-key'})
    assert calls == [('relay-key', '测试歌曲', OTHER)]
    assert made['embellish']['model'] == OTHER and made['embellish']['summary'] == '克制'
    expected = arrange.apply_selection(state, ids[:2], TITLE, log=lambda *_: None)
    assert made['tab']['events'] == expected['data']['events'] and made['tab']['lyrics'] == [{'step': 0, 'text': '啦'}]
    assert jobs.embellishment_options(tmp_path, {})[1] == {'id': OTHER, 'label': 'Gemini 4 Argon 加花', 'model': OTHER, 'ready': True, 'key': False}
    # The saved result is reused; the relay is not called a second time.
    assert jobs.embellish_with_model(store, job, OTHER, {OTHER: 'relay-key'})['tab'] == made['tab'] and len(calls) == 1


def test_model_switch_is_refused_without_an_exact_arrangement_or_a_key(tmp_path, monkeypatch):
    monkeypatch.setattr(embellish, 'request_selection', lambda *a, **k: pytest.fail('the relay must not be called'))
    job = {'id': 'job', 'video': {'title': 't', 'suggestion': {'title': 't'}}}
    store = type('Store', (), {'folder': lambda self, job_id: tmp_path})()
    finished_job(tmp_path, keep_state=False)  # an older job: no state.json and no transcription notes to rebuild from
    with pytest.raises(jobs.EmbellishmentUnavailable, match='旧版编配'):
        jobs.embellish_with_model(store, job, OTHER, {OTHER: 'k'})
    other = tmp_path/'with-state'
    finished_job(other)
    store = type('Store', (), {'folder': lambda self, job_id: other})()
    with pytest.raises(jobs.EmbellishmentUnavailable, match='密钥'):
        jobs.embellish_with_model(store, job, OTHER, {OTHER: None})
