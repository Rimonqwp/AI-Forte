"""Prepared model reviews feed analysis without overwriting the untouched transcription."""
import copy
from types import SimpleNamespace

import mido
import pytest

from workbench import jobs


def note(pitch, start, end, instrument='voice'):
    return {'pitch': pitch, 'start': start, 'end': end, 'instrument': instrument}


def midi_notes(path):
    result = []
    for track in mido.MidiFile(path).tracks:
        at = 0.
        active = {}
        for event in track:
            at += event.time/960.
            if event.type == 'note_on' and event.velocity:
                active[event.note] = at
            elif event.type == 'note_off' or event.type == 'note_on' and not event.velocity:
                result.append((track.name.replace(' ', '_'), event.note,
                               active.pop(event.note), at))
        assert not active
    return sorted(result)


@pytest.fixture
def case(tmp_path, monkeypatch):
    store = jobs.Store(tmp_path/'jobs')
    job = jobs.new_job(store, {'video_id': 'fixture', 'title': 'fixture', 'thumbnail': '',
                              'suggestion': {'title': 'fixture'}},
                       {'instrument': 'guitar', 'arranger': 'rules', 'timing': 'off',
                        'piano_cleanup': False})
    pipeline = jobs.Pipeline(SimpleNamespace(store=store, cancelled=set()), job['id'])
    folder = pipeline.folder/'transcription'
    folder.mkdir()
    raw = [note(61, 1., 2.), note(62, 2., 3.), note(48, .5, 1.5, 'acoustic_piano')]
    reviewed = [dict(n) for n in raw]
    reviewed[0]['pitch'] = 60
    jobs.write_json(folder/'notes.json', {'model': 'fixture', 'notes': raw})
    template = mido.MidiFile(ticks_per_beat=480)
    template.tracks.append(mido.MidiTrack([mido.MetaMessage('set_tempo', tempo=500000)]))
    for instrument, channel, program in [('voice', 0, 53), ('acoustic_piano', 1, 0)]:
        template.tracks.append(mido.MidiTrack([
            mido.MetaMessage('track_name', name=instrument.replace('_', ' ')),
            mido.Message('program_change', channel=channel, program=program),
            mido.Message('note_on', channel=channel, note=60, velocity=100),
            mido.Message('note_off', channel=channel, note=60, time=960),
        ]))
    template.save(folder/'muscriptor.mid')
    untouched = {name: (folder/name).read_bytes() for name in ('notes.json', 'muscriptor.mid')}
    analysed = []

    def analyse(notes):
        analysed.append(copy.deepcopy(notes))
        return {'bpm': 80., 'key': {'name': 'C', 'mode': 'major'}}

    monkeypatch.setattr(jobs, 'analyse', analyse)
    return SimpleNamespace(store=store, job=job, pipeline=pipeline, folder=folder,
                           raw=raw, reviewed=reviewed, untouched=untouched, analysed=analysed)


def prepare_review(case, status='applied'):
    jobs.write_json(case.folder/'reviewed_notes.json', {'notes': case.reviewed, 'source': 'notes.json'})
    jobs.write_json(case.folder/'model_review.json', {'status': status, 'version': 1,
                    'changed_notes': 1, 'removed_notes': 0, 'changes': [{'index': 0}],
                    'uncertain': [], 'windows': [{'start': 0, 'notes': case.reviewed}]})


def assert_raw_unchanged(case):
    assert {name: (case.folder/name).read_bytes() for name in case.untouched} == case.untouched


def test_prepared_review_is_used_with_automatic_timing_disabled(case, monkeypatch):
    prepare_review(case)

    def forbidden(*_):
        pytest.fail('Timing=off must not request audio, align vocals or clean piano notes')

    monkeypatch.setattr(jobs.timing, 'prepare_features', forbidden)
    monkeypatch.setattr(jobs.vocal_alignment, 'align_vocals', forbidden)
    monkeypatch.setattr(jobs, 'cleanup_piano', forbidden)
    case.pipeline.do_analyse(case.job)

    assert case.pipeline.notes == case.reviewed
    assert case.analysed == [case.reviewed]
    assert case.pipeline.analysis['model_review'] == {
        'status': 'applied', 'version': 1, 'changed_notes': 1, 'removed_notes': 0}
    assert case.pipeline.analysis['timing']['status'] == 'disabled'
    assert case.pipeline.analysis['vocal_alignment']['status'] == 'disabled'
    assert not (case.folder/'timing.mid').exists()
    assert ('voice', 60, 1., 2.) in midi_notes(case.folder/'model.mid')
    assert jobs.result(case.store, case.job['id'])['files']['model-midi']
    assert_raw_unchanged(case)


@pytest.mark.parametrize('mode', ['no_files', 'missing_report', 'missing_notes', 'failed',
                                 'partial', 'not_needed', 'unavailable', 'invalid_notes'])
def test_incomplete_review_does_not_claim_execution_or_offer_stale_model_midi(case, mode):
    non_applied = {'failed', 'partial', 'not_needed', 'unavailable'}
    prepare_review(case, mode if mode in non_applied else 'applied')
    if mode in ('no_files', 'missing_report'):
        (case.folder/'model_review.json').unlink()
    if mode in ('no_files', 'missing_notes'):
        (case.folder/'reviewed_notes.json').unlink()
    if mode == 'invalid_notes':
        jobs.write_json(case.folder/'reviewed_notes.json', {'notes': 'not a note list'})
    (case.folder/'model.mid').write_bytes(b'stale successful review')

    case.pipeline.do_analyse(case.job)

    assert case.pipeline.notes == case.raw and case.analysed == [case.raw]
    assert case.pipeline.analysis['model_review']['status'] != 'applied'
    if mode in non_applied:
        assert case.pipeline.analysis['model_review']['status'] == mode
        assert case.pipeline.analysis['model_review']['changed_notes'] == 0
    assert not (case.folder/'model.mid').exists()
    assert not jobs.result(case.store, case.job['id'])['files']['model-midi']
    assert_raw_unchanged(case)


def test_explicit_review_disable_preserves_the_raw_input(case):
    prepare_review(case)
    case.job['options']['model_review'] = False
    case.pipeline.do_analyse(case.job)
    assert case.pipeline.notes == case.raw
    assert case.pipeline.analysis['model_review']['status'] == 'disabled'
    assert not (case.folder/'model.mid').exists()
    assert_raw_unchanged(case)


def test_review_then_instrument_timing_then_short_window_vocals_feed_the_arranger(case, monkeypatch):
    prepare_review(case)
    case.job['options'].update(timing='audio', piano_cleanup=True)
    features = {'accompaniment': object(), 'vocals': object(), 'vocals_f0': object()}
    monkeypatch.setattr(jobs.timing, 'prepare_features', lambda *_: features)
    order = []

    def instrumental(notes, evidence):
        order.append('instrumental')
        assert notes == case.reviewed
        assert evidence == {'accompaniment': features['accompaniment']}
        result = copy.deepcopy(notes)
        result[2]['start'] += .02
        return result, {'changed_notes': 1, 'changed_onsets': 1, 'changes': [{'index': 2}]}

    def vocal(notes, evidence):
        order.append('vocal')
        assert notes[2]['start'] == pytest.approx(.52)
        assert evidence is features['vocals_f0']
        result = copy.deepcopy(notes)
        result[0]['end'] = result[1]['start'] = 2.1
        return result, {'changed_notes': 2, 'changed_boundaries': 1,
                        'changes': [{'index': 1, 'previous_index': 0}], 'uncertain': []}

    def cleanup(notes, evidence):
        order.append('cleanup')
        assert notes[1]['start'] == 2.1
        assert evidence is features['accompaniment']
        result = copy.deepcopy(notes)
        result[2]['pitch'] = 49
        return result, {'changed_notes': 1, 'changes': [{'index': 2}], 'uncertain': []}

    monkeypatch.setattr(jobs.timing, 'refine_onsets', instrumental)
    monkeypatch.setattr(jobs.vocal_alignment, 'align_vocals', vocal)
    monkeypatch.setattr(jobs, 'cleanup_piano', cleanup)
    case.pipeline.do_analyse(case.job)

    assert order == ['instrumental', 'vocal', 'cleanup']
    assert case.pipeline.notes == case.analysed[0]
    assert case.pipeline.notes[0]['pitch'] == 60
    assert case.pipeline.notes[1]['start'] == 2.1
    assert case.pipeline.notes[2]['pitch'] == 49
    assert case.pipeline.analysis['vocal_alignment'] == {
        'status': 'applied', 'changed_notes': 2, 'changed_boundaries': 1}
    assert ('voice', 62, 2.1, 3.) in midi_notes(case.folder/'model.mid')
    assert ('voice', 62, 2.1, 3.) in midi_notes(case.folder/'timing.mid')
    assert_raw_unchanged(case)


def test_reference_edit_count_is_visible_without_copying_the_manual_patch_list(case):
    prepare_review(case)
    report = jobs.read_json(case.folder/'model_review.json')
    report.update(reference_edit_count=1, reference_edits=[{'source': 'user screenshot', 'index': 0}])
    jobs.write_json(case.folder/'model_review.json', report)
    case.pipeline.do_analyse(case.job)
    summary = case.pipeline.analysis['model_review']
    assert summary['reference_edit_count'] == 1
    assert 'reference_edits' not in summary
    assert_raw_unchanged(case)


def test_missing_f0_never_falls_back_to_the_long_window_vowel_peak(case, monkeypatch):
    case.job['options']['timing'] = 'audio'
    features = {'accompaniment': object(), 'vocals': object()}
    monkeypatch.setattr(jobs.timing, 'prepare_features', lambda *_: features)

    def instrumental(notes, evidence):
        assert set(evidence) == {'accompaniment'}
        return copy.deepcopy(notes), {'changed_notes': 0, 'changes': []}

    monkeypatch.setattr(jobs.timing, 'refine_onsets', instrumental)
    monkeypatch.setattr(jobs.vocal_alignment, 'align_vocals', lambda *_: pytest.fail('No F0 available'))
    case.pipeline.do_analyse(case.job)
    assert case.pipeline.notes == case.raw
    assert case.pipeline.analysis['vocal_alignment']['status'] == 'unavailable'
    assert case.pipeline.analysis['vocal_alignment']['changed_boundaries'] == 0
    assert_raw_unchanged(case)


def test_failed_audio_preparation_retains_completed_review_and_reports_no_alignment(case, monkeypatch):
    prepare_review(case)
    case.job['options']['timing'] = 'audio'
    (case.folder/'timing.mid').write_bytes(b'stale timed output')

    def unavailable(*_):
        raise RuntimeError('no source evidence')

    monkeypatch.setattr(jobs.timing, 'prepare_features', unavailable)
    case.pipeline.do_analyse(case.job)
    assert case.pipeline.notes == case.reviewed and case.analysed == [case.reviewed]
    assert case.pipeline.analysis['model_review']['status'] == 'applied'
    assert case.pipeline.analysis['timing']['status'] == 'unavailable'
    assert case.pipeline.analysis['vocal_alignment']['status'] == 'unavailable'
    assert (case.folder/'model.mid').exists() and not (case.folder/'timing.mid').exists()
    assert_raw_unchanged(case)


def test_insufficient_f0_is_reported_as_unavailable(case, monkeypatch):
    case.job['options']['timing'] = 'audio'
    monkeypatch.setattr(jobs.timing, 'prepare_features', lambda *_: {'accompaniment': {}, 'vocals_f0': {}})
    monkeypatch.setattr(jobs.timing, 'refine_onsets', lambda notes, _: (copy.deepcopy(notes), {'changed_notes': 0}))
    case.pipeline.do_analyse(case.job)
    assert case.pipeline.notes == case.raw
    assert case.pipeline.analysis['vocal_alignment']['status'] == 'unavailable'
    assert case.pipeline.analysis['vocal_alignment']['skipped'] == 'missing_or_insufficient_f0'
    assert_raw_unchanged(case)


def requested_review(case, monkeypatch):
    case.job['options']['model_review'] = True
    case.raw.append(note(64, 4.97, 5.01))
    jobs.write_json(case.folder/'notes.json', {'model': 'fixture', 'notes': case.raw})
    case.untouched['notes.json'] = (case.folder/'notes.json').read_bytes()
    cache = case.folder/'cache'/'models'
    cache.mkdir(parents=True)
    (cache/'muscriptor-large.safetensors').write_bytes(b'fixture weight file; child is mocked')
    monkeypatch.setattr(jobs, 'LOCAL_CACHE', cache)
    monkeypatch.setattr(jobs, 'WEIGHTS', case.folder/'missing-weights.safetensors')
    features_folder = case.folder/'cache'/'timing'/'fixture'
    features_folder.mkdir(parents=True)
    (features_folder/'vocals.wav').write_bytes(b'fixture audio; child is mocked')
    monkeypatch.setattr(jobs.timing, 'feature_folder', lambda *_: features_folder)
    return cache, features_folder


def test_quality_mode_without_suspicious_seams_never_loads_audio_or_the_model(case, monkeypatch):
    case.job['options']['model_review'] = True
    monkeypatch.setattr(jobs.timing, 'prepare_features', lambda *_: pytest.fail('No suspicious seams'))
    monkeypatch.setattr(jobs.subprocess, 'Popen', lambda *_args, **_kw: pytest.fail('No model needed'))
    case.pipeline.do_analyse(case.job)
    assert case.pipeline.notes == case.raw
    assert case.pipeline.analysis['model_review']['status'] == 'not_needed'
    assert not (case.folder/'model.mid').exists()
    assert_raw_unchanged(case)


def test_quality_mode_reuses_a_complete_prepared_review_without_inference(case, monkeypatch):
    case.job['options']['model_review'] = True
    prepare_review(case)
    monkeypatch.setattr(jobs.timing, 'prepare_features', lambda *_: pytest.fail('Review already exists'))
    monkeypatch.setattr(jobs.subprocess, 'Popen', lambda *_args, **_kw: pytest.fail('No model reload'))
    case.pipeline.do_analyse(case.job)
    assert case.pipeline.notes == case.reviewed
    assert_raw_unchanged(case)


def test_requested_review_runs_a_cancellable_child_and_reuses_audio_features(case, monkeypatch):
    cache, features_folder = requested_review(case, monkeypatch)
    case.job['options']['timing'] = 'audio'
    feature_calls = []
    features = {'accompaniment': object(), 'vocals_f0': object()}

    def prepare(*args):
        feature_calls.append(args)
        return features

    monkeypatch.setattr(jobs.timing, 'prepare_features', prepare)
    monkeypatch.setattr(jobs.timing, 'refine_onsets',
                        lambda notes, evidence: (copy.deepcopy(notes), {'changed_notes': 0}))
    monkeypatch.setattr(jobs.vocal_alignment, 'align_vocals',
                        lambda notes, evidence: (copy.deepcopy(notes), {'changed_notes': 0, 'changed_boundaries': 0}))
    launched = []

    def launch(command, **options):
        launched.append((command, options))
        assert command[:3] == [jobs.sys.executable, '-m', 'workbench.review_runner']
        assert command[3] == str(cache/'muscriptor-large.safetensors')
        assert command[5] == str(case.folder/'notes.json')
        assert command[-2:] == ['--vocal-audio', str(features_folder/'vocals.wav')]
        assert options['cwd'] == str(jobs.ROOT)
        output = jobs.Path(command[6])

        class Process:
            def wait(self):
                assert self.job_id == case.job['id']
                assert case.pipeline.runner.process is self
                jobs.write_json(output/'reviewed_notes.json', {'notes': case.reviewed})
                jobs.write_json(output/'model_review.json', {'status': 'applied', 'changed_notes': 1})
                return 0

        return Process()

    monkeypatch.setattr(jobs.subprocess, 'Popen', launch)
    case.pipeline.do_analyse(case.job)
    assert len(launched) == len(feature_calls) == 1
    assert case.pipeline.runner.process is None
    assert case.pipeline.notes == case.reviewed
    assert case.pipeline.analysis['model_review']['status'] == 'applied'
    assert (case.folder/'model.mid').exists()
    assert_raw_unchanged(case)


def test_failed_review_child_leaves_raw_notes_and_clears_the_process_handle(case, monkeypatch):
    requested_review(case, monkeypatch)
    monkeypatch.setattr(jobs.timing, 'prepare_features', lambda *_: {})

    class Process:
        def wait(self):
            return 7

    monkeypatch.setattr(jobs.subprocess, 'Popen', lambda *_args, **_kw: Process())
    case.pipeline.do_analyse(case.job)
    assert case.pipeline.runner.process is None
    assert case.pipeline.notes == case.raw
    assert case.pipeline.analysis['model_review']['status'] == 'unavailable'
    assert not (case.folder/'model.mid').exists()
    assert_raw_unchanged(case)


def test_cancelled_review_is_not_reported_as_a_success_or_ordinary_failure(case, monkeypatch):
    requested_review(case, monkeypatch)
    monkeypatch.setattr(jobs.timing, 'prepare_features', lambda *_: {})

    class Process:
        def wait(self):
            case.pipeline.runner.cancelled.add(case.job['id'])
            return -9

    monkeypatch.setattr(jobs.subprocess, 'Popen', lambda *_args, **_kw: Process())
    with pytest.raises(jobs.Cancelled):
        case.pipeline.do_analyse(case.job)
    assert case.pipeline.runner.process is None
    assert not (case.folder/'model.mid').exists()
    assert_raw_unchanged(case)


def test_cancellation_during_process_start_kills_and_reaps_the_new_child(case, monkeypatch):
    requested_review(case, monkeypatch)
    monkeypatch.setattr(jobs.timing, 'prepare_features', lambda *_: {})
    case.pipeline.runner.process = None
    actions = []

    class Process:
        def kill(self):
            assert case.pipeline.runner.process is self
            actions.append('kill')

        def wait(self):
            assert actions == ['kill']
            actions.append('wait')
            return -9

    def launch(*_args, **_kwargs):
        assert case.pipeline.runner.process is None
        jobs.ModelWorker.cancel(case.pipeline.runner, case.job['id'])
        return Process()

    monkeypatch.setattr(jobs.subprocess, 'Popen', launch)
    with pytest.raises(jobs.Cancelled):
        case.pipeline.do_analyse(case.job)
    assert actions == ['kill', 'wait']
    assert case.pipeline.runner.process is None
    assert not (case.folder/'model_review.json').exists()
    assert not (case.folder/'model.mid').exists()
    assert_raw_unchanged(case)


def test_missing_review_weights_never_downloads_or_starts_the_model(case, monkeypatch):
    cache, _ = requested_review(case, monkeypatch)
    (cache/'muscriptor-large.safetensors').unlink()
    monkeypatch.setattr(jobs.timing, 'prepare_features', lambda *_: pytest.fail('No local weights'))
    monkeypatch.setattr(jobs.subprocess, 'Popen', lambda *_args, **_kw: pytest.fail('No model available'))
    case.pipeline.do_analyse(case.job)
    assert case.pipeline.notes == case.raw
    assert case.pipeline.analysis['model_review']['status'] == 'unavailable'
    assert_raw_unchanged(case)
