"""Repair drifting score beats only in stretches with a stable, independently audible pulse."""
import os
from pathlib import Path

import numpy as np
from scipy.fft import next_fast_len, rfft
from scipy.ndimage import gaussian_filter1d


def _onsets(wave, rate):
    import soxr

    mono = wave.mean(axis=1) if wave.ndim == 2 else wave
    samples = soxr.resample(mono, rate, 11025)
    size, hop = 512, 110
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(samples, size//2), size)[::hop]
    window = np.hanning(size).astype('float32')
    bands = ((40, 150), (150, 420), (420, 2700), (2700, 5400))
    hz = np.fft.rfftfreq(size, 1/11025)
    flux = np.zeros((len(frames), len(bands)))
    for start in range(0, len(frames), 512):
        spectrum = np.log1p(3*np.abs(rfft(frames[max(0, start-2):start+512]*window)))
        rises = np.maximum(0, spectrum[2:]-spectrum[:-2])
        offset = max(2, start)
        for column, (lo, hi) in enumerate(bands):
            flux[offset:offset+len(rises), column] = rises[:, (hz >= lo) & (hz < hi)].mean(axis=1)
    return np.arange(len(frames))*hop/11025, np.minimum(3, flux / np.maximum(np.percentile(flux, 95, axis=0), .01))


def _recording_beats(wave, rate):
    # Passing a missing path to Beat This triggers a download. Only use an installed checkpoint.
    import torch

    override = os.environ.get('WORKBENCH_BEAT_CHECKPOINT')
    checkpoint = Path(override) if override else Path(torch.hub.get_dir())/'checkpoints'/'beat_this-final0.ckpt'
    if not checkpoint.is_file():
        return None
    from beat_this.inference import Audio2Beats

    device = 'cuda' if torch.cuda.is_available() else 'mps' if torch.backends.mps.is_available() else 'cpu'
    return Audio2Beats(str(checkpoint), device=device)(wave, rate)


def _raw_period(times, flux, expected):
    """Interpolate the local Fourier peak; the score sets the counting range, never the phase."""
    env = flux.mean(axis=1)
    sample_rate = 1/(times[1]-times[0])
    size = next_fast_len(16*len(env))
    power = np.abs(rfft((env-env.mean())*np.hanning(len(env)), size))
    lo, hi = np.asarray([.98, 1.02])*size/(sample_rate*expected)
    bins = np.arange(max(1, int(lo)), min(len(power)-1, int(hi)+1))
    peak = bins[np.argmax(power[bins])]
    left, middle, right = power[peak-1:peak+2]
    correction = .5*(left-right)/(left+right-2*middle) if middle > max(left, right) else 0.
    return size/(sample_rate*(peak+correction)), middle


def _pulse_phase(times, flux, period):
    # Fold the original recording's onset strength into one pulse. A short smoothing
    # window tolerates attack and STFT timing differences while keeping offbeats distinct.
    bins = max(24, round(period/.008))
    indexes = np.rint(times%period*bins/period).astype(int)%bins
    counts = np.maximum(1, np.bincount(indexes, minlength=bins))
    folded = np.stack([np.bincount(indexes, weights=row, minlength=bins)/counts for row in flux.T])
    folded = gaussian_filter1d(folded, .018*bins/period, axis=1, mode='wrap')
    return np.argmax(folded, axis=1)*period/bins, folded.max(axis=1)/np.maximum(.025, np.median(folded, axis=1))


def _offset(values, phase, period):
    return (values-phase+period/2)%period-period/2


def _beat_fit(times, period):
    # Extra and missed tracker beats have no effect on the assigned indices.
    phase = np.angle(np.mean(np.exp(2j*np.pi*times/period)))*period/(2*np.pi)
    matched = np.abs(_offset(times, phase, period)) < .055
    if matched.sum() < 20 or matched.mean() < .75:
        return None
    indices = np.rint((times[matched]-phase)/period)
    slope, phase = np.polyfit(indices, times[matched], 1)
    return slope, phase


def _calibrate(grid, score_period, times, flux, tracking):
    if len(grid) < 17 or len(times) < 2 or times[-1] < 10:
        return {}
    if tracking is not None:
        beats, bars = (np.asarray(x) for x in tracking)
        if len(beats) < 20 or len(bars) < 5:
            return {}
        factor = min((1, 2), key=lambda f: abs(score_period/f-np.median(np.diff(beats))))
        period, _ = _raw_period(times, flux, score_period/factor)
        if abs(np.median(np.diff(beats))/period-1) > .08:
            return {}
        fit = _beat_fit(beats, period)
        if not fit:
            return {}
        period, phase = fit
        # Only 4/4 with reliable musical downbeats can change the score's bar phase.
        bar_votes = np.rint((bars-phase)/period).astype(int)%4
        counts = np.bincount(bar_votes, minlength=4)
        if counts.max()/len(bars) < .8 or abs(np.median(np.diff(bars))/(4*period)-1) > .12:
            return {}
        anchor = phase+int(counts.argmax())*period
        bar_period = 4*period
    else:
        # Without an independent downbeat detector, keep the bar phase already supported
        # by the score. This can repair a local detour, but cannot resolve an ambiguous meter.
        candidates = [(f, *_raw_period(times, flux, score_period/f)) for f in (1, 2)]
        factor, period, _ = max(candidates, key=lambda option: option[2])
        phases, contrast = _pulse_phase(times, flux, period)
        phase = phases[contrast.argmax()]
        anchor, bar_period = phase, period
    score_period = factor*period
    ordinal = np.arange(len(grid))
    # Keep the score's existing measures and half-time convention. At 80 BPM a
    # 160 BPM song has two possible recorded downbeats per notated bar.
    origin = anchor+round((np.median(grid-ordinal*score_period)-anchor)/bar_period)*bar_period
    candidate = origin+ordinal*score_period
    shift = abs(grid-candidate)
    if tracking is None and np.mean(shift < .045) < .7:
        return {}
    supported = np.zeros(len(grid), dtype=bool)
    for first in range(0, len(grid)-16, 8):
        section = slice(first, first+17)
        start, end = candidate[first], candidate[first+16]
        if start < -.05 or end > times[-1] or np.max(shift[section]) > .58*score_period:
            continue
        left, right = np.searchsorted(times, [start, end])
        local = flux[left:right]
        # Reject silent breaks and blocks whose strongest transients are syncopated
        # or split across phases; a loud snare alone cannot move a measure.
        if any(np.max(chunk) < .075 for chunk in np.array_split(local, 12)):
            continue
        peaks, contrast = _pulse_phase(times[left:right], local, period)
        agreeing = (abs(_offset(peaks, phase, period)) < .045) & (contrast > 1.35)
        if agreeing.sum() < 2:
            continue
        if tracking is not None:
            local_beats = beats[(beats >= start-.05) & (beats <= end+.05)]
            local_bars = bars[(bars >= start-.05) & (bars <= end+.05)]
            aligned = local_beats[abs(_offset(local_beats, phase, period)) < .045]
            if (len(aligned) < .82*(end-start)/period or np.max(np.diff(np.r_[start, aligned, end])) > 2.2*period
                    or len(local_bars) < 3 or np.mean(abs(_offset(local_bars, anchor, bar_period)) < .055) < .75):
                continue
        elif max(shift[first], shift[first+16]) > .045:
            continue
        supported[section] = True
    if not np.any(supported & (shift > .055)):
        return {}
    result = np.where(supported, candidate, grid)
    if np.min(np.diff(result)) <= .35*score_period:
        return {}
    return {'beats': np.round(result, 4).tolist(), 't0': round(float(result[0]), 4),
            'bpm': round(60/score_period, 2), 'step_seconds': score_period/4,
            'audio_grid': {'method': 'audio-pulse-and-downbeats' if tracking is not None else 'audio-pulse-and-score',
                           'pulse_bpm': round(60/period, 2), 'supported_beats': int(supported.sum()),
                           'changed_beats': int(np.sum(supported & (shift > .055)))}}


def calibrate_grid(audio_path, analysis, *, allow_model=True):
    """Return score grid updates for strongly supported stable sections, else an empty dict.
    allow_model=False works from onset strength alone, without loading the beat model on this computer."""
    import soundfile as sf

    grid = np.asarray(analysis.get('beats', ()), dtype=float)
    bpm = analysis.get('bpm', 0)
    if len(grid) < 17 or bpm <= 0 or not np.all(np.isfinite(grid)) or np.any(np.diff(grid) <= 0):
        return {}
    wave, rate = sf.read(audio_path, dtype='float32')
    if len(wave) < 10*rate:
        return {}
    times, flux = _onsets(wave, rate)
    return _calibrate(grid, 60/bpm, times, flux, _recording_beats(wave, rate) if allow_model else None)
