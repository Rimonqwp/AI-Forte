import json

import numpy as np
import pytest

from test_piano_jobs import cloud, finish, piano_job, no_local_models, run  # noqa: F401
from workbench import embellish, jobs, piano_flow, piano_jobs, piano_levels, piano_smooth
from workbench.piano_arrange import check

BEAT = .6


def n(step, pitch, steps=4, hand='R', role='melody', velocity=80):
    return {'step': step, 'steps': steps, 'pitch': pitch, 'hand': hand, 'role': role, 'velocity': velocity, 'source': 'piano'}


def score(notes, bars=4, pedals=(), mode='solo'):
    return {'format': 'piano-score-v1', 'mode': mode, 'title': '测试曲', 'key': 'C', 'bpm': 60/BEAT, 'step_seconds': BEAT/4, 't0': 0., 'bars': bars,
            'fifths': 0, 'spelling': 'sharp', 'chords': ['C', 'C', 'F', 'F', 'G', 'G', 'C', 'C'][:bars*2], 'pedals': [dict(p) for p in pedals],
            'notes': sorted(notes, key=lambda x: (x['step'], x['hand'], x['pitch'])), 'level': 2}


def tune(bars=4):
    return [n(s, 72+(s//4) % 5) for s in range(0, bars*16, 4)]


class Sound:
    """A recording that goes on, except between these times."""
    def __init__(self, silences=(), company=False):
        self.silences, self.company = silences, lambda t: company

    def fall(self, start, end, before=.4):
        return -40. if any(a <= start+.05 and end-.05 <= b for a, b in self.silences) else -3.

    def stops(self, start, end):
        return self.fall(start, end) < -9


def kinds(issues):
    return [(c['kind'], c['step'], c['certain']) for c in issues]


def test_a_flowing_score_is_left_as_it_is():
    s = score(tune())
    assert piano_flow.find(s, Sound()) == []
    assert piano_flow.mend(s, Sound()) == (s, {})


def test_a_tear_is_held_where_the_recording_goes_on_and_kept_where_it_does_not():
    torn = score([x for x in tune() if x['step'] not in (20, 24)])
    assert kinds(piano_flow.find(torn, Sound())) == [('gap', 16, True)]
    mended, done = piano_flow.mend(torn, Sound())
    assert done == {'gap': 1} and piano_flow.gaps(mended) == [] and mended['notes'] == torn['notes']
    assert torn['pedals'] == []  # The score it came from is not touched.
    assert piano_flow.find(torn, Sound([(2.9, 4.3)])) == []
    # Without the recording nothing proves it, so it is only offered.
    assert kinds(piano_flow.find(torn)) == [('gap', 16, False)] and piano_flow.mend(torn)[1] == {}


def test_the_piano_of_a_band_may_rest_while_the_others_play():
    torn = score([x for x in tune() if x['step'] not in (20, 24)], mode='original')
    assert piano_flow.find(torn, Sound(company=True)) == []
    assert kinds(piano_flow.find(torn, Sound())) == [('gap', 16, True)]


def rolled():
    return [x for x in tune() if x['step'] not in (24, 28)]+[n(22, 60, 9, 'L', 'accompaniment'), n(23, 64, 9), n(23, 65, 9), n(24, 69, 8)]


def test_a_chord_in_pieces_is_put_together_and_the_tune_does_not_move():
    s = score(rolled())
    assert kinds(piano_flow.find(s, Sound())) == [('scatter', 24, True)]
    out, done = piano_flow.mend(s, Sound())
    assert done == {'scatter': 1} and check(out) == []
    assert {x['pitch'] for x in out['notes'] if x['step'] == 24} == {60, 64, 65, 69}
    assert {x['step']+x['steps'] for x in out['notes'] if x['step'] == 24} <= {31, 32}
    assert sorted(x['pitch'] for x in out['notes']) == sorted(x['pitch'] for x in s['notes'])


def test_fewer_notes_are_put_together_only_when_chosen():
    s = score([x for x in rolled() if x['pitch'] != 65])
    found = piano_flow.find(s, Sound())
    assert kinds(found) == [('scatter', 24, False)] and piano_flow.mend(s, Sound())[1] == {}
    assert piano_flow.mend(s, Sound(), {found[0]['id']})[1] == {'scatter': 1}
    # The model never moves the tune itself.
    high = score([x for x in rolled() if x['pitch'] != 65]+[n(23, 80, 9)])
    assert not any(c['kind'] == 'scatter' for c in piano_flow.find(high, Sound()))


def test_a_figure_is_not_a_chord():
    run_up = [x for x in tune() if x['step'] not in (24, 28)]+[n(21+i, 60+2*i, 1) for i in range(7)]
    assert not any(c['kind'] == 'scatter' for c in piano_flow.find(score(run_up), Sound()))


def test_a_lost_note_of_the_tune_is_brought_up():
    notes = tune()
    notes[6]['velocity'], notes[10]['velocity'] = 20, 45
    found = piano_flow.find(score(notes), Sound())
    assert kinds(found) == [('faint', 24, True), ('faint', 40, False)]
    out, done = piano_flow.mend(score(notes), Sound())
    assert done == {'faint': 1} and [x['velocity'] for x in out['notes']][6] == 68 and [x['velocity'] for x in out['notes']][10] == 45


def test_pedal_and_balance_stay_within_their_bars_and_bounds():
    s = score([n(i, 60, 1) for i in range(0, 64, 2)], pedals=[{'step': 2, 'steps': 2}, {'step': 32, 'steps': 8}])
    out, done = piano_flow.apply(s, [], [[0, 2]], [([1, 1], 24), ([3, 3], -12)])
    assert out['pedals'] == [{'step': 0, 'steps': 16}, {'step': 16, 'steps': 16}, {'step': 32, 'steps': 8}, {'step': 40, 'steps': 8}]
    assert done == {'balance': 2, 'pedal': 5}
    assert {x['step']//16: x['velocity'] for x in out['notes']} == {0: 80, 1: 104, 2: 80, 3: 68}


def test_an_unplayable_chord_is_taken_back(monkeypatch):
    s = score(rolled())
    found = piano_flow.find(s, Sound())
    monkeypatch.setattr(piano_flow, 'check', lambda made: [['span', 24, 'R']] if any(x['step'] == 24 and x['pitch'] == 60 for x in made['notes']) else [])
    out, done = piano_flow.mend(s, Sound(), {found[0]['id']})
    assert done == {} and out['notes'] == s['notes']


def answer(**result):
    return {'choices': [{'message': {'content': '好的：```json\n'+json.dumps(result)+'\n```'}, 'finish_reason': 'stop'}]}


def test_the_model_can_only_choose_what_is_offered_to_it():
    notes = [x for x in rolled() if x['pitch'] != 65]
    notes[2]['velocity'] = 20  # Certain, so not the model's to choose.
    found = piano_flow.find(score(notes), Sound())
    certain, doubtful = next(c['id'] for c in found if c['certain']), next(c['id'] for c in found if not c['certain'])
    parsed = piano_smooth.parse_response(answer(fix=[certain, f'{doubtful} scatter 2:3', 99, 'x', True], pedal=[[1, 2], [0, 1], [3, 9], 'all'],
                                                balance=[{'bars': [1, 2], 'by': 10}, {'bars': [2, 3], 'by': 5}, {'bars': [4, 4], 'by': 90}, {}, {'bars': [3, 4], 'by': -5}], summary='好'), 4, found)
    assert parsed == {'fix': [doubtful], 'pedal': [[0, 1]], 'balance': [([0, 1], 10), ([2, 3], -5)], 'summary': '好'}


def test_the_model_does_not_fade_a_whole_section():
    long = piano_smooth.parse_response(answer(balance=[{'bars': [1, 5], 'by': -5}, {'bars': [6, 12], 'by': 5}]), 12, [])
    assert long['balance'] == [([5, 11], 5)]


@pytest.mark.parametrize('bad', [{'choices': []}, {'choices': [{'message': {'content': '没有问题'}}]}, answer(notes=[]), answer(fix={'a': 1}),
                                 {'choices': [{'message': {'content': '{"fix":[]}'}, 'finish_reason': 'length'}]}])
def test_an_answer_of_another_kind_is_refused(bad):
    with pytest.raises(piano_smooth.PolishError, match='只按录音修补'):
        piano_smooth.parse_response(bad, 4, [])


def test_the_request_says_how_each_bar_sounds():
    s = score([x for x in tune() if x['step'] not in (20, 24)], pedals=[{'step': 0, 'steps': 8}])
    body = json.loads(piano_smooth.build_request('测试曲', s, piano_flow.find(s, Sound()), [0, -3, -6, -9], 'claude-opus-5-5')['messages'][1]['content'])
    assert body['bars'][0]['pedal'] == [100, 0] and body['bars'][1]['silent'] == 8 and body['bars'][3]['loud'] == -9
    assert body['issues'] == ['0 gap 2:1 静默 1.20 秒，录音里声音没有断 ✓']


def test_a_failing_model_leaves_what_the_recording_proves():
    torn = score([x for x in tune() if x['step'] not in (20, 24)])
    out, about, request = piano_smooth.make(torn, '', 'claude-opus-5-5', None, Sound())
    assert about['status'] == 'no_key' and about['done'] == {'gap': 1} and request is None and piano_flow.gaps(out) == []


def test_a_level_is_not_torn_either_and_keeps_the_stops_of_the_recording():
    torn = score([x for x in tune() if x['step'] not in (20, 24)])
    (out, report), count = piano_flow.settled(torn, {'problems': [], 'touches': {'stop': 0}}, Sound())
    assert count == 1 and piano_flow.gaps(out) == [] and report['touches'] == {'stop': 0} and report['notes'] == len(torn['notes'])
    stopped = dict(torn, expression={'stops': [{'step': 20, 'steps': 8}]})
    assert piano_flow.settled(stopped, {}, Sound())[1] == 0


def test_a_stop_is_only_offered_where_the_recording_stops():
    s = score([x for x in tune(8) if x['step'] % 64 not in (24, 28)]+[n(bar*16, 40, 8, 'L', 'bass') for bar in range(8)], bars=8)
    s['chords'] = ['C']*16
    stops = [c['step'] for c in piano_levels.candidates(s) if c['kind'] == 'stop']
    assert len(stops) == 2
    g = piano_levels.grid_of(s)
    silent = Sound([(g.time_of(24), g.time_of(32))])
    assert [c['step'] for c in piano_levels.candidates(s, silent.stops) if c['kind'] == 'stop'] == [s for s in stops if s < 32]


def test_the_recording_is_heard_to_stop_and_to_go_on(tmp_path):
    sf = pytest.importorskip('soundfile')
    t = np.arange(6*8000)/8000
    sf.write(tmp_path/'a.wav', .3*np.sin(2*np.pi*440*t)*np.where((t > 2) & (t < 3), .001, 1.), 8000)
    heard = piano_flow.Recording(tmp_path/'a.wav', [{'start': 4., 'end': 5., 'instrument': 'voice', 'pitch': 60}])
    assert heard.stops(2., 3.) and not heard.stops(4., 4.5)
    assert heard.fall(2., 3.) < piano_flow.SUNK < heard.fall(4., 5.)
    assert heard.fall(0., 1.) is None and heard.fall(5.5, 9.) is None
    assert heard.company(4.5) and not heard.company(1.)


def test_every_job_is_checked_before_its_levels_are_made(tmp_path, cloud):  # noqa: F811
    store = jobs.Store(tmp_path)
    job = run(store, piano_job(store))
    steps = {s['id']: s for s in job['steps']}
    assert steps['flow']['state'] == 'done' and [s['id'] for s in job['steps']][-3:] == ['flow', 'check', 'levels']
    folder = piano_jobs.score_folder(store.folder(job['id']), 'solo')
    assert jobs.read_json(folder/'flow.json')['status'] == 'rules'
    assert jobs.result(store, job['id'])['piano_modes'][0]['levels']['flow']['text']


def test_a_model_mends_the_plain_score_and_a_failure_is_reported(tmp_path, cloud, monkeypatch):  # noqa: F811
    asked = []

    class Answer:
        ok, status_code, text = True, 200, ''

        def __init__(self, body):
            self.body = body

        def json(self):
            return self.body

    def post(url, json=None, **kwargs):
        asked.append(json['messages'][0]['content'])
        if asked[-1] == piano_smooth.SYSTEM:
            return Answer(answer(fix=[], pedal=[], balance=[{'bars': [1, 2], 'by': 7}], summary='前两小节提亮'))
        raise embellish.requests.ConnectionError('only the first is answered')
    monkeypatch.setattr(embellish.requests, 'post', post)
    store = jobs.Store(tmp_path)
    job_id = piano_job(store)
    store.update(job_id, lambda j: j['options'].update(arranger='claude-opus-5-5'))
    runner = jobs.Runner(store, lambda: {'claude-opus-5-5': 'k'})
    runner.submit(job_id)
    job = finish(store, job_id)
    assert job['state'] == 'done' and asked[:2] == [piano_smooth.SYSTEM]*2
    about = jobs.read_json(piano_jobs.score_folder(store.folder(job_id), 'solo')/'flow.json')
    assert about['status'] == 'model' and about['done']['balance'] == 1
    steps = {s['id']: s for s in job['steps']}
    assert '调整 1 段力度' in steps['flow']['detail'] and steps['levels']['state'] == 'warning'
