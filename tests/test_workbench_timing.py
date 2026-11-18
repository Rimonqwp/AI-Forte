"""Audio evidence and lossless MIDI checks for the optional timing correction pass."""
import collections
import copy
import json
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from types import SimpleNamespace

import mido
import numpy as np
import pytest

from workbench import timing


@pytest.mark.parametrize('first_fails', [False, True])
def test_parallel_models_share_complete_features_and_retry_failed_preparation(tmp_path, monkeypatch, first_fails):
    clips = [tmp_path/'muscriptor.wav', tmp_path/'dettato.wav']
    for clip in clips:
        clip.write_bytes(b'same recording')
    cache = tmp_path/'timing-cache'
    writing, release, second_started = threading.Event(), threading.Event(), threading.Event()
    writes = []

    def write_features(audio, paths, vocal_audio):
        writes.append(audio)
        data = dict(times=[0], salience=[[2]], onsets=[[3]])
        np.savez(paths['vocals'], **data)
        if audio == clips[0]:
            writing.set()
            assert release.wait(5)
            if first_fails:
                raise RuntimeError('separation interrupted')
        np.savez(paths['accompaniment'], **data)
        np.savez(paths['vocals_f0'], pitch=[60])
        vocal_audio.write_bytes(b'complete vocal stem')

    def prepare_second():
        second_started.set()
        return timing.prepare_features(clips[1], cache)

    monkeypatch.setattr(timing, '_write_features', write_features)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(timing.prepare_features, clips[0], cache)
        assert writing.wait(5)
        second = pool.submit(prepare_second)
        try:
            assert second_started.wait(5)
            with pytest.raises(TimeoutError):
                second.result(timeout=.1)
        finally:
            release.set()
        if first_fails:
            with pytest.raises(RuntimeError, match='interrupted'):
                first.result(timeout=5)
        else:
            assert first.result(timeout=5)['vocals_f0']['pitch'].tolist() == [60]
        features = second.result(timeout=5)
        assert features['vocals']['salience'].tolist() == [[2]]
        assert features['accompaniment']['onsets'].tolist() == [[3]]
        assert features['vocals_f0']['pitch'].tolist() == [60]
    assert writes == (clips if first_fails else [clips[0]])


def note(pitch=60, start=.58, duration=.25, instrument='acoustic_piano'):
    return {'pitch': pitch, 'start': start, 'end': start+duration, 'instrument': instrument}


def plucks(attacks, rate=22050, seconds=2.):
    """Known attacks with a 3 ms rise; no detector-generated timings in the fixture."""
    wave = np.zeros(round(seconds*rate), dtype=np.float32)
    t = np.arange(round(.35*rate))/rate
    envelope = (1-np.exp(-t/.003))*np.exp(-t/.2)
    for pitch, start in attacks:
        a = round(start*rate)
        wave[a:a+len(t)] += np.sin(2*np.pi*440*2**((pitch-69)/12)*t)*envelope
    return wave


@pytest.mark.parametrize('stereo', [False, True])
def test_audio_evidence_brings_delayed_notes_closer_to_known_attacks(stereo):
    rate = 22050
    attacks = [(60, .50), (67, 1.20)]
    wave = plucks(attacks, rate)
    if stereo:
        wave = np.column_stack((wave, wave*.7))
    features = timing.audio_features(wave, rate)
    original = [note(pitch, at+.08) for pitch, at in attacks]
    untouched = copy.deepcopy(original)
    corrected, report = timing.refine_onsets(original, {'accompaniment': features})
    assert original == untouched
    assert report['changed_notes'] == 2
    for before, after, (_, onset) in zip(original, corrected, attacks):
        assert abs(after['start']-onset) < .04
        assert abs(after['start']-onset) < abs(before['start']-onset)
        assert after['pitch'] == before['pitch'] and after['instrument'] == before['instrument']
        assert after['end']-after['start'] == pytest.approx(before['end']-before['start'], abs=1e-6)


def test_silence_and_a_flat_sustained_tone_provide_no_attack():
    rate = 11025
    for wave in [np.zeros(rate*2), np.sin(2*np.pi*261.625565*np.arange(rate*2)/rate)]:
        features = timing.audio_features(wave, rate)
        assert timing.attack_proposal(note(start=.8), features) is None


def test_an_unrelated_pitch_attack_does_not_move_the_note():
    features = timing.audio_features(plucks([(60, .5)]), 22050)
    original = [note(61)]
    corrected, report = timing.refine_onsets(original, {'accompaniment': features})
    assert corrected == original and report['changed_notes'] == 0


def test_equally_supported_attacks_on_both_sides_are_ambiguous():
    times = np.arange(201)/100
    salience = np.zeros((128, len(times)))
    onsets = np.zeros_like(salience)
    for at in [.91, 1.09]:
        onsets[60, round(at*100)] = 1
        salience[60, (times >= at+.01) & (times <= at+.09)] = 1
    features = {'times': times, 'salience': salience, 'onsets': onsets}
    assert timing.attack_proposal(note(start=1, duration=.5), features) is None


@pytest.mark.parametrize('original_strength, expected', [(0., 1.1), (.12, None)])
def test_later_vowel_swell_does_not_replace_an_already_audible_onset(original_strength, expected):
    times = np.arange(201)/100
    salience = np.zeros((128, len(times)))
    onsets = np.zeros_like(salience)
    salience[60, (times >= .98) & (times <= 1.1)] = original_strength
    salience[60, (times >= 1.11) & (times <= 1.4)] = 1.
    onsets[60, 110] = 1.
    features = {'times': times, 'salience': salience, 'onsets': onsets}
    proposal = timing.attack_proposal(note(start=1., duration=.4), features)
    if expected is None:
        assert proposal is None
    else:
        assert proposal is not None and proposal['time'] == pytest.approx(expected)


def test_voice_uses_vocal_evidence_and_drums_are_untouched():
    accompaniment = timing.audio_features(plucks([(60, .5)]), 22050)
    vocals = timing.audio_features(plucks([(60, 1.2)]), 22050)
    original = [note(), note(instrument='voice'), note(start=1.28, instrument='voice'), note(instrument='drums')]
    corrected, report = timing.refine_onsets(original, {'accompaniment': accompaniment, 'vocals': vocals})
    assert corrected[0]['start'] < original[0]['start']
    assert corrected[1] == original[1]  # No vocal attack near the piano's attack.
    assert corrected[2]['start'] < original[2]['start']
    assert corrected[3] == original[3]
    assert report['changed_notes'] == 2


def proposals(monkeypatch, offsets):
    """Isolate group/order rules from the separately tested audio attack detector."""
    def propose(n, _):
        shift = offsets.get((n['pitch'], n['start']), offsets.get(n['pitch']))
        return None if shift is None else {'time': n['start']+shift, 'strength': 1., 'rise': 10.}
    monkeypatch.setattr(timing, 'attack_proposal', propose)


def test_a_chord_moves_together_when_a_majority_supports_one_attack(monkeypatch):
    original = [note(pitch) for pitch in (60, 64, 67)]
    proposals(monkeypatch, {60: -.06, 64: -.06})
    corrected, report = timing.refine_onsets(original, {'accompaniment': {}})
    assert [n['start'] for n in corrected] == pytest.approx([.52]*3)
    assert [n['end'] for n in corrected] == pytest.approx([.77]*3)
    assert report['changed_notes'] == 3


def test_one_voice_cannot_drag_a_two_note_chord(monkeypatch):
    original = [note(pitch) for pitch in (60, 64)]
    proposals(monkeypatch, {60: -.06})
    corrected, report = timing.refine_onsets(original, {'accompaniment': {}})
    assert corrected == original and report['changed_notes'] == 0


def test_conflicting_chord_attacks_remain_unchanged(monkeypatch):
    original = [note(pitch) for pitch in (60, 64, 67)]
    proposals(monkeypatch, {60: -.08, 64: .04, 67: .04})
    corrected, report = timing.refine_onsets(original, {'accompaniment': {}})
    assert corrected == original and report['changed_notes'] == 0


def test_neighboring_corrections_cannot_cross_even_when_each_fits_the_old_neighbors(monkeypatch):
    original = [note(60, 1., .2), note(64, 1.1, .2)]
    proposals(monkeypatch, {60: .07, 64: -.07})
    corrected, _ = timing.refine_onsets(original, {'accompaniment': {}})
    assert corrected[0]['start'] < corrected[1]['start']
    # Input ordering must not decide which conflicting proposal wins.
    reversed_result, _ = timing.refine_onsets(list(reversed(original)), {'accompaniment': {}})
    assert list(reversed(reversed_result)) == corrected


def midi_template(path, instruments):
    template = mido.MidiFile(type=1, ticks_per_beat=480)
    template.tracks.append(mido.MidiTrack([mido.MetaMessage('set_tempo', tempo=600000)]))
    for instrument, channel, program in instruments:
        template.tracks.append(mido.MidiTrack([
            mido.MetaMessage('track_name', name=instrument.replace('_', ' ')),
            mido.Message('program_change', channel=channel, program=program),
            mido.Message('control_change', channel=channel, control=7, value=100),
            mido.Message('note_on', channel=channel, note=60, velocity=82),
            mido.Message('note_off', channel=channel, note=60, time=480),
        ]))
    template.save(path)
    return path


def midi_notes(path):
    midi = mido.MidiFile(path)
    result = []
    for track in midi.tracks:
        tempo = 500000
        seconds = 0.
        active = collections.defaultdict(collections.deque)
        for message in track:
            seconds += mido.tick2second(message.time, midi.ticks_per_beat, tempo)
            if message.type == 'set_tempo':
                tempo = message.tempo
            elif message.type == 'note_on' and message.velocity:
                active[(message.channel, message.note)].append(seconds)
            elif message.type == 'note_off' or (message.type == 'note_on' and not message.velocity):
                start = active[(message.channel, message.note)].popleft()
                result.append((track.name.replace(' ', '_'), message.channel, message.note, start, seconds))
        assert not any(active.values()), 'MIDI contains a note without its release'
    return sorted(result)


def test_midi_roundtrip_preserves_all_instruments_programs_and_seconds(tmp_path):
    instruments = [('voice', 0, 53), ('acoustic_piano', 1, 0), ('electric_bass', 2, 33), ('flutes', 3, 73), ('drums', 9, 0)]
    template = midi_template(tmp_path/'original.mid', instruments)
    original_bytes = template.read_bytes()
    notes = [note(pitch, at, .23456, instrument)
             for instrument, _, _ in instruments for pitch, at in [(60, .12345), (64, .34567), (60, 1.23456)]]
    target = tmp_path/'timing.mid'
    timing.write_transcription_midi(target, notes, template)
    assert template.read_bytes() == original_bytes
    expected = sorted((n['instrument'], next(channel for instrument, channel, _ in instruments if instrument == n['instrument']),
                       n['pitch'], n['start'], n['end']) for n in notes)
    actual = midi_notes(target)
    assert len(actual) == len(notes)
    for got, wanted in zip(actual, expected):
        assert got[:3] == wanted[:3]
        assert got[3:] == pytest.approx(wanted[3:], abs=1/1920)
    mapped = {track.name.replace(' ', '_'): [(m.channel, m.program) for m in track if m.type == 'program_change']
              for track in mido.MidiFile(target).tracks if track.name}
    assert mapped == {name: [(channel, program)] for name, channel, program in instruments}


def test_repeated_pitch_releases_do_not_cut_off_the_next_corrected_attack(monkeypatch, tmp_path):
    original = [note(60, 1., .04), note(60, 1.1, .1)]
    proposals(monkeypatch, {(60, 1.): .04, (60, 1.1): -.03})
    corrected, _ = timing.refine_onsets(original, {'accompaniment': {}})
    assert [n['start'] for n in corrected] == pytest.approx([1.04, 1.07])
    assert corrected[0]['end'] == corrected[1]['start']
    assert corrected[1]['end'] == pytest.approx(1.17)
    template = midi_template(tmp_path/'original.mid', [('acoustic_piano', 0, 0)])
    target = tmp_path/'timing.mid'
    timing.write_transcription_midi(target, corrected, template)
    actual = midi_notes(target)
    assert len(actual) == 2 and actual[0][4] == actual[1][3]
    messages = [m for m in mido.MidiFile(target).tracks[1] if m.type in ('note_on', 'note_off')]
    assert [m.type for m in messages] == ['note_on', 'note_off', 'note_on', 'note_off']


def test_a_connected_same_pitch_repetition_is_left_unchanged(monkeypatch):
    original = [note(60, 1., .08), note(60, 1.1, .1)]
    proposals(monkeypatch, {(60, 1.1): -.03})
    corrected, report = timing.refine_onsets(original, {'accompaniment': {}})
    assert corrected == original and report['changed_notes'] == 0


def test_a_genuine_original_same_pitch_overlap_keeps_its_duration(monkeypatch):
    original = [note(60, 1., .15), note(60, 1.1, .15)]
    proposals(monkeypatch, {(60, 1.): .03, (60, 1.1): -.03})
    corrected, _ = timing.refine_onsets(original, {'accompaniment': {}})
    assert [n['end']-n['start'] for n in corrected] == pytest.approx([.15, .15])
    assert corrected[0]['end'] > corrected[1]['start']


def test_missing_instrument_mapping_fails_without_overwriting_output(tmp_path):
    template = midi_template(tmp_path/'original.mid', [('acoustic_piano', 0, 0)])
    output = tmp_path/'timing.mid'
    output.write_bytes(b'previous artifact')
    with pytest.raises(ValueError, match='flutes'):
        timing.write_transcription_midi(output, [note(instrument='flutes')], template)
    assert output.read_bytes() == b'previous artifact'


@pytest.fixture
def analysis_pipeline(tmp_path, monkeypatch):
    from workbench import jobs
    store = jobs.Store(tmp_path/'jobs')
    runner = SimpleNamespace(store=store, cancelled=set())
    video = {'video_id': 'test-video', 'title': 'test', 'thumbnail': '', 'suggestion': {'title': 'test'}}
    job = jobs.new_job(store, video, {'instrument': 'guitar', 'arranger': 'rules', 'timing': 'audio'})
    pipeline = jobs.Pipeline(runner, job['id'])
    transcription = pipeline.folder/'transcription'
    transcription.mkdir()
    original = [note(), note(65, 1.28, instrument='voice'), note(36, .5, instrument='drums')]
    body = {'model': 'fixture', 'notes': original, 'vocal_pass': {'sung_notes': 1}}
    jobs.write_json(transcription/'notes.json', body)
    midi_template(transcription/'muscriptor.mid', [('acoustic_piano', 0, 0), ('voice', 1, 53), ('drums', 9, 0)])
    untouched = {name: (transcription/name).read_bytes() for name in ('notes.json', 'muscriptor.mid')}
    analysed = []

    def analyse(notes):
        analysed.append(copy.deepcopy(notes))
        return {'bpm': 80., 'key': {'name': 'C', 'mode': 'major'}}
    monkeypatch.setattr(jobs, 'analyse', analyse)
    return SimpleNamespace(jobs=jobs, job=job, pipeline=pipeline, transcription=transcription,
                           original=original, untouched=untouched, analysed=analysed)


@pytest.mark.parametrize('cleanup', [False, True], ids=['V2-timing-only', 'V3-with-piano-cleanup'])
def test_analysis_uses_derived_notes_without_rewriting_raw_artifacts(analysis_pipeline, monkeypatch, cleanup):
    case = analysis_pipeline
    case.job['options']['piano_cleanup'] = cleanup
    features = {'accompaniment': timing.audio_features(plucks([(60, .5)]), 22050),
                'vocals': timing.audio_features(plucks([(65, 1.2)]), 22050)}
    monkeypatch.setattr(timing, 'prepare_features', lambda *_: features)
    cleanup_calls = []

    def clean(notes, evidence):
        assert cleanup, 'V2 must not call piano pitch cleanup'
        assert notes[0]['start'] < case.original[0]['start']  # Timing runs before pitch cleanup.
        assert evidence is features['accompaniment']
        cleanup_calls.append(copy.deepcopy(notes))
        changed = [dict(n) for n in notes]
        changed[0]['pitch'] += 12
        return changed, {'changed_notes': 1, 'changes': [{'index': 0}], 'uncertain': []}
    monkeypatch.setattr(case.jobs, 'cleanup_piano', clean)
    case.pipeline.do_analyse(case.job)
    derived = json.loads((case.transcription/'timed_notes.json').read_text())
    report = json.loads((case.transcription/'timing.json').read_text())
    assert case.analysed == [derived['notes']]
    assert case.pipeline.notes == derived['notes']
    assert derived['notes'][0]['start'] < case.original[0]['start']
    assert derived['notes'][0]['pitch'] == (72 if cleanup else 60)
    assert derived['notes'][2] == case.original[2]  # Drum timing and pitch remain untouched.
    assert bool(cleanup_calls) == cleanup
    assert (report['piano_cleanup'] is not None) == cleanup
    assert report['timing']['status'] == 'applied'
    assert case.pipeline.analysis['timing']['changed_notes'] == report['timing']['changed_notes']
    assert len(midi_notes(case.transcription/'timing.mid')) == len(case.original)
    assert {name: (case.transcription/name).read_bytes() for name in case.untouched} == case.untouched


def test_missing_audio_evidence_keeps_raw_notes_and_reports_unavailable(analysis_pipeline, monkeypatch):
    case = analysis_pipeline
    for name in ('timed_notes.json', 'timing.mid', 'timing.json'):
        (case.transcription/name).write_bytes(b'stale output from an earlier attempt')

    def unavailable(*_):
        raise RuntimeError('separator unavailable')
    def should_not_run(*_):
        pytest.fail('No correction may run without audio evidence')
    monkeypatch.setattr(timing, 'prepare_features', unavailable)
    monkeypatch.setattr(timing, 'refine_onsets', should_not_run)
    monkeypatch.setattr(case.jobs, 'cleanup_piano', should_not_run)
    case.pipeline.do_analyse(case.job)
    report = json.loads((case.transcription/'timing.json').read_text())
    assert case.pipeline.notes == case.original and case.analysed == [case.original]
    assert report['timing']['status'] == case.pipeline.analysis['timing']['status'] == 'unavailable'
    assert report['timing']['changed_notes'] == 0 and report['piano_cleanup'] is None
    assert not (case.transcription/'timed_notes.json').exists()
    assert not (case.transcription/'timing.mid').exists()
    step = next(s for s in case.pipeline.store.get(case.job['id'])['steps'] if s['id'] == 'analyse')
    assert step['state'] == 'warning' and '未执行' in step['detail']
    assert {name: (case.transcription/name).read_bytes() for name in case.untouched} == case.untouched


def test_disabled_timing_does_not_request_features_or_cleanup(analysis_pipeline, monkeypatch):
    case = analysis_pipeline
    case.job['options']['timing'] = 'off'

    def should_not_run(*_):
        pytest.fail('Disabled timing must not separate audio or change piano notes')
    monkeypatch.setattr(timing, 'prepare_features', should_not_run)
    monkeypatch.setattr(case.jobs, 'cleanup_piano', should_not_run)
    case.pipeline.do_analyse(case.job)
    assert case.pipeline.notes == case.original and case.analysed == [case.original]
    assert case.pipeline.analysis['timing']['status'] == 'disabled'
    assert not (case.transcription/'timing.mid').exists()
    assert {name: (case.transcription/name).read_bytes() for name in case.untouched} == case.untouched
