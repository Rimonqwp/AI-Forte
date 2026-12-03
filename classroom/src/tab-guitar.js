import {notePlaybackWindow} from './tab-strum.js';

const OPEN = {1: 64, 2: 59, 3: 55, 4: 50, 5: 45, 6: 40};
const HARMONIC = {12: 12, 7: 19, 5: 24};
const frequency = pitch => 440 * 2 ** ((pitch - 69) / 12);
export const soundingPitch = (event, capo = 0) => OPEN[event.string] + capo
  + (event.tech === 'harmonic' ? HARMONIC[event.fret] || 0 : event.fret);

// The shared Meta Nylon Guitar bank is mono, signed 16-bit little-endian PCM.
// Decode only the samples used by a score; AudioBuffers can be reused across contexts.
export function createGuitarBank(meta, bytes) {
  if (!bytes.byteLength || bytes.byteLength % 2 || !Number.isFinite(meta.sampleRate)
      || meta.sampleRate < 8000 || !Array.isArray(meta.samples) || !meta.samples.length) {
    throw new Error('吉他采样数据无效');
  }
  const pcm = new DataView(bytes), strings = new Map(), buffers = new Map();
  for (const sample of meta.samples) {
    if (!OPEN[sample.string] || !Number.isFinite(sample.pitch) || !Number.isFinite(sample.frequency)
        || sample.frequency <= 0 || !Number.isInteger(sample.offset) || sample.offset < 0
        || !Number.isInteger(sample.length) || sample.length < 2
        || (sample.offset + sample.length) * 2 > bytes.byteLength) throw new Error('吉他采样索引无效');
    if (!strings.has(sample.string)) strings.set(sample.string, []);
    strings.get(sample.string).push(sample);
  }
  if (strings.size !== 6) throw new Error('吉他采样缺少琴弦');
  return {
    get(ctx, string, pitch) {
      const choices = strings.get(string);
      if (!choices || !Number.isFinite(pitch)) throw new Error('吉他音符无效');
      // Keep the recorded string's character, including above the sampled fret range.
      const sample = choices.reduce((best, candidate) => Math.abs(candidate.pitch - pitch)
        < Math.abs(best.pitch - pitch) ? candidate : best);
      if (!buffers.has(sample)) {
        const buffer = ctx.createBuffer(1, sample.length, meta.sampleRate);
        const channel = buffer.getChannelData(0);
        for (let i = 0; i < sample.length; i++) channel[i] = pcm.getInt16((sample.offset + i) * 2, true) / 32768;
        buffers.set(sample, buffer);
      }
      return {buffer: buffers.get(sample), frequency: sample.frequency};
    },
  };
}

export function createGuitarPlayer(ctx, output, bank, tab, timing) {
  const active = new Set(), neighbors = new Map(), byString = new Map();
  for (const event of tab.events) {
    if (!byString.has(event.string)) byString.set(event.string, []);
    byString.get(event.string).push(event);
  }
  for (const events of byString.values()) {
    events.sort((a, b) => a.step - b.step);
    events.forEach((event, i) => neighbors.set(event, {previous: events[i - 1], next: events[i + 1]}));
  }
  const connectedSlide = (a, b) => a && b?.tech === 'slide' && b.step === a.step + a.steps;

  return {
    schedule(fromStep, toStep, startAt, originStep, rate) {
      const seconds = (a, b) => (timing.time(b) - timing.time(a)) / rate;
      const origin = timing.time(originStep) / rate;
      for (const event of tab.events) {
        if (event.step >= toStep) continue;
        if (event.step < fromStep && (fromStep !== originStep || event.step + event.steps <= originStep)) continue;
        const previous = neighbors.get(event).previous;
        if (connectedSlide(previous, event) && event.step > originStep) continue;
        const window = notePlaybackWindow(event, timing, rate);
        const elapsed = Math.max(0, origin - window.start);
        const time = Math.max(ctx.currentTime, startAt + Math.max(0, window.start - origin));
        let length = window.duration - elapsed;
        const sample = bank.get(ctx, event.string, soundingPitch(event, tab.capo));
        const soft = ['hammer', 'pull', 'slide'].includes(event.tech);
        const initialRate = frequency(soundingPitch(event, tab.capo)) / sample.frequency;
        // A seek into a ringing string must start inside its recorded decay, after the pluck.
        const sampleOffset = (soft ? 0.018 : 0) + elapsed * initialRate;
        if (sampleOffset >= sample.buffer.duration) continue;
        const source = ctx.createBufferSource(), gain = ctx.createGain();
        const nodes = [source, gain];
        source.buffer = sample.buffer;
        let pitch = soundingPitch(event, tab.capo);
        source.playbackRate.setValueAtTime(initialRate, time);
        let tail = event, next = neighbors.get(tail).next;
        while (connectedSlide(tail, next)) {
          const glideAt = time + length - Math.min(seconds(tail.step, tail.step + 1), length / 2);
          source.playbackRate.setValueAtTime(frequency(pitch) / sample.frequency, glideAt);
          pitch = soundingPitch(next, tab.capo);
          source.playbackRate.exponentialRampToValueAtTime(frequency(pitch) / sample.frequency, time + length);
          length += seconds(next.step, next.step + Math.max(next.steps, 1));
          tail = next;
          next = neighbors.get(tail).next;
        }
        let lfo;
        if (event.vibrato) {
          lfo = ctx.createOscillator();
          const depth = ctx.createGain();
          lfo.frequency.value = 5.5;
          depth.gain.value = 10; // cents, independent of pitch and listening speed
          lfo.connect(depth); depth.connect(source.detune);
          lfo.start(time + Math.max(0, (length + elapsed) * 0.25 - elapsed)); lfo.stop(time + length + 0.06);
          nodes.push(lfo, depth);
        }
        const dynamics = Number.isFinite(event.gain) ? Math.max(0, Math.min(event.gain, 1)) : 1;
        const level = (event.role === 'melody' ? 0.7 : event.role === 'bass' ? 0.5 : 0.42) * (soft ? 0.75 : 1) * dynamics;
        // Preserve the recording's pluck and natural decay, fading only at release.
        const attack = Math.min(elapsed > 0 ? 0.008 : soft ? 0.018 : 0.002, length / 4);
        gain.gain.setValueAtTime(0, time);
        gain.gain.linearRampToValueAtTime(level, time + attack);
        gain.gain.setValueAtTime(level, time + length);
        gain.gain.linearRampToValueAtTime(0, time + length + 0.045);
        if (event.tech === 'harmonic') {
          const filter = ctx.createBiquadFilter();
          filter.type = 'lowpass'; filter.frequency.value = frequency(pitch) * 1.6;
          source.connect(filter); filter.connect(gain); nodes.push(filter);
        } else source.connect(gain);
        gain.connect(output);
        const cleanup = () => {
          if (!active.delete(voice)) return;
          try { lfo?.stop(); } catch { /* already ended */ }
          nodes.forEach(node => node.disconnect());
        };
        const voice = {stop() { try { source.stop(); } catch { /* already ended */ } cleanup(); }};
        active.add(voice);
        source.onended = cleanup;
        source.start(time, sampleOffset);
        source.stop(time + length + 0.05);
      }
    },
    stop() { for (const voice of active) voice.stop(); },
  };
}
