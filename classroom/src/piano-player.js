// Plays a piano score with recorded grand piano samples (Salamander, CC BY 3.0; see public/assets/piano/LICENSE).
import { ornaments } from './piano-expression.js';

const base = import.meta.env.BASE_URL + 'assets/piano/';
const NAMES = ['C', 'Ds', 'Fs', 'A'];
export const SAMPLE_PITCHES = Array.from({length: 30}, (_, i) => 21 + i * 3);
export const sampleName = pitch => `${NAMES[pitch % 12 / 3]}${Math.floor(pitch / 12) - 1}.mp3`;
export const nearestSample = pitch => Math.max(21, Math.min(108, 21 + Math.round((pitch - 21) / 3) * 3));

const buffers = new Map();
function loadSample(ctx, pitch) {
  if (!buffers.has(pitch)) {
    buffers.set(pitch, fetch(base + sampleName(pitch)).then(async response => {
      if (!response.ok) throw new Error('钢琴采样加载失败');
      return ctx.decodeAudioData(await response.arrayBuffer());
    }).catch(error => {
      buffers.delete(pitch); // The next click can retry after a network failure.
      throw error;
    }));
  }
  return buffers.get(pitch);
}

export async function loadPianoBank(ctx, pitches) {
  const wanted = [...new Set([...pitches].map(nearestSample))];
  const loaded = await Promise.all(wanted.map(pitch => loadSample(ctx, pitch)));
  return new Map(wanted.map((pitch, i) => [pitch, loaded[i]]));
}

// The step at which a key's sound is damped: the sustain pedal carries it past its release, until the pedal
// lifts or the same key is struck again.
export function soundingEnds(score) {
  const pedals = [...(score.pedals || [])].sort((a, b) => a.step - b.step);
  const strikes = new Map();
  for (const note of score.notes) {
    if (!strikes.has(note.pitch)) strikes.set(note.pitch, []);
    strikes.get(note.pitch).push(note.step);
  }
  strikes.forEach(steps => steps.sort((a, b) => a - b));
  return new Map(score.notes.map(note => {
    let end = note.step + note.steps;
    const pedal = pedals.find(p => p.step < end && p.step + p.steps > end);
    if (pedal) end = pedal.step + pedal.steps;
    const again = strikes.get(note.pitch).find(step => step > note.step);
    return [note, again === undefined ? end : Math.min(end, Math.max(again, note.step + 1))];
  }));
}

export function createPianoPlayer(ctx, output, bank, score, timing, hands = 'RL') {
  const active = new Set(), ends = soundingEnds(score), {small, delays} = ornaments(score);
  const sound = (note, at, elapsed, length) => {
    const time = Math.max(ctx.currentTime, at);
    const sampled = nearestSample(note.pitch), buffer = bank.get(sampled);
    const speed = 2 ** ((note.pitch - sampled) / 12);
    if (!buffer || elapsed * speed >= buffer.duration) return;
    const source = ctx.createBufferSource(), gain = ctx.createGain(), tone = ctx.createBiquadFilter();
    source.buffer = buffer;
    source.playbackRate.value = speed;
    const force = Math.max(1, Math.min(127, note.velocity || 64)) / 127;
    // One recorded layer: soft notes are quieter and darker, as on the instrument.
    tone.type = 'lowpass';
    tone.frequency.value = 900 + 13000 * force ** 1.5;
    const level = .08 + .75 * force ** 1.7;
    gain.gain.setValueAtTime(elapsed ? 0 : level, time);
    if (elapsed) gain.gain.linearRampToValueAtTime(level, time + .01);
    gain.gain.setValueAtTime(level, time + length);
    gain.gain.setTargetAtTime(0, time + length, note.pitch < 48 ? .12 : .07);
    source.connect(tone); tone.connect(gain); gain.connect(output);
    const cleanup = () => {
      if (!active.delete(voice)) return;
      source.disconnect(); tone.disconnect(); gain.disconnect();
    };
    const voice = {stop() { try { source.stop(); } catch { /* already ended */ } cleanup(); }};
    active.add(voice);
    source.onended = cleanup;
    source.start(time, elapsed * speed);
    source.stop(time + length + .6);
  };
  return {
    // Starts every note from fromStep up to toStep; originStep sounds at startAt. Notes already ringing at the
    // origin are joined part-way through their decay.
    schedule(fromStep, toStep, startAt, originStep, rate) {
      const origin = timing.time(originStep);
      for (const note of small) {
        // A small note leads into its note, so it is left out where playing starts on that note.
        const start = timing.time(note.step) - note.before;
        if (!hands.includes(note.hand) || note.step < fromStep || note.step >= toStep || start < origin) continue;
        sound(note, startAt + (start - origin) / rate, 0, note.seconds / rate);
      }
      for (const note of score.notes) {
        if (!hands.includes(note.hand) || note.step >= toStep) continue;
        const end = ends.get(note);
        if (note.step < fromStep && (fromStep !== originStep || end <= originStep)) continue;
        const start = timing.time(note.step) + (delays.get(note) || 0);
        const elapsed = Math.max(0, origin - start) / rate;
        const length = Math.max(.05, (timing.time(end) - Math.max(start, origin)) / rate);
        sound(note, startAt + Math.max(0, start - origin) / rate, elapsed, length);
      }
    },
    stop() { for (const voice of active) voice.stop(); },
  };
}
