"""Score-grid recovery from an independently timed audio track."""
import numpy as np
import pytest
import soundfile as sf

from workbench import audio_grid


def render(path, pulses, seconds, rate=11025):
    audio = np.zeros((round(seconds*rate), 2), dtype='float32')
    t = np.arange(round(rate*.08))/rate
    rng = np.random.default_rng(230)
    burst = np.exp(-t/.015)*(.55*np.sin(2*np.pi*100*t) + .27*rng.normal(size=len(t)))
    for i, beat in enumerate(pulses):
        start = round(beat*rate)
        audio[start:start+len(t)] += ((1. if i%4 == 0 else .7)*burst)[:, None]
    sf.write(path, audio, rate)


@pytest.mark.parametrize('checkpoint', [True, False])
def test_repair_local_phase_slip_keeps_score_counting_and_bar_origins(tmp_path, monkeypatch, checkpoint):
    audio = tmp_path/'song.wav'
    pulse = .2+np.arange(192)*.30
    score = pulse[::2].copy()
    original = score.copy()
    original[36:44] += .14
    render(audio, pulse, 58)
    monkeypatch.setattr(audio_grid, '_recording_beats', lambda *_: (pulse, pulse[::4]) if checkpoint else None)
    result = audio_grid.calibrate_grid(audio, {'beats': original, 'bpm': 100.})
    assert result['bpm'] == pytest.approx(100., abs=.06)
    assert result['t0'] == pytest.approx(.2, abs=.025)
    assert np.allclose(result['beats'][36:44], score[36:44], atol=.025)
    assert np.allclose(result['beats'][::4], score[::4], atol=.025)
    assert result['audio_grid']['changed_beats'] == 8


def test_a_loud_syncopation_cannot_rephase_bars_without_musical_evidence(tmp_path, monkeypatch):
    audio = tmp_path/'offbeats.wav'
    pulse = .2+np.arange(192)*.30
    render(audio, pulse+.15, 58)
    # The strongest raw transients conflict with the independently detected beat.
    monkeypatch.setattr(audio_grid, '_recording_beats', lambda *_: (pulse, pulse[::4]))
    grid = pulse[::2].copy()
    grid[36:44] += .14
    assert audio_grid.calibrate_grid(audio, {'bpm': 100., 'beats': grid}) == {}


def test_silent_break_and_real_tempo_change_retain_original_beats(tmp_path, monkeypatch):
    audio = tmp_path/'tempo-change.wav'
    beat = np.r_[.2+np.arange(160)*.30, 50.6+np.arange(24)*.34]
    render(audio, beat, 59)
    monkeypatch.setattr(audio_grid, '_recording_beats', lambda *_: (beat, beat[::4]))
    original = beat[::2].copy()
    original[20:28] += .14
    result = audio_grid.calibrate_grid(audio, {'bpm': 100., 'beats': original})
    output = result['beats']
    assert np.allclose(output[20:28], beat[::2][20:28], atol=.025)
    assert np.allclose(output[76:], original[76:], atol=.001)
