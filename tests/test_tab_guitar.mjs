import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createGuitarBank, createGuitarPlayer, soundingPitch} from '../classroom/src/tab-guitar.js';

const metadata = JSON.parse(readFileSync(new URL('../app/static/guitar/samples.json', import.meta.url)));
const file = readFileSync(new URL('../app/static/guitar/samples.pcm', import.meta.url));
const bytes = file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength);
const timing = {time: step => step * 0.1875};
const near = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-9, `${actual} != ${expected}`);
const hz = pitch => 440 * 2 ** ((pitch - 69) / 12);

function audioContext() {
  const nodes = [], buffers = [];
  const param = () => ({
    value: 0, events: [],
    setValueAtTime(value, time) { this.events.push({type: 'set', value, time}); },
    linearRampToValueAtTime(value, time) { this.events.push({type: 'linear', value, time}); },
    exponentialRampToValueAtTime(value, time) { this.events.push({type: 'exponential', value, time}); },
  });
  const node = kind => {
    const result = {
      kind, connections: [], disconnects: 0, starts: [], stops: [],
      connect(target) { this.connections.push(target); return target; },
      disconnect() { this.disconnects += 1; },
      start(...args) { this.starts.push(args); },
      stop(...args) { this.stops.push(args); },
    };
    nodes.push(result);
    return result;
  };
  return {
    currentTime: 1, nodes, buffers,
    createBuffer(channels, length, sampleRate) {
      const data = new Float32Array(length);
      const buffer = {numberOfChannels: channels, length, sampleRate, duration: length / sampleRate,
        getChannelData(channel) { assert.equal(channel, 0); return data; }};
      buffers.push(buffer);
      return buffer;
    },
    createBufferSource() { return Object.assign(node('source'), {playbackRate: param(), detune: param()}); },
    createGain() { return Object.assign(node('gain'), {gain: param()}); },
    createOscillator() { return Object.assign(node('oscillator'), {frequency: param()}); },
    createBiquadFilter() { return Object.assign(node('filter'), {frequency: param()}); },
  };
}

const bank = createGuitarBank(metadata, bytes);
const note = overrides => ({step: 8, steps: 4, string: 1, fret: 5, role: 'melody', ...overrides});
function player(events, {capo = 0, clock = timing} = {}) {
  const ctx = audioContext();
  const output = {kind: 'output'};
  return {ctx, output, engine: createGuitarPlayer(ctx, output, bank, {events, capo}, clock)};
}
const sources = ctx => ctx.nodes.filter(node => node.kind === 'source');
const envelope = ctx => ctx.nodes.find(node => node.kind === 'gain').gain.events;
const releaseStart = ctx => envelope(ctx).filter(event => event.type === 'set' && event.value > 0).at(-1).time;

test('the bundled recordings have complete valid indexes and decode audible PCM on all six strings', () => {
  const ctx = audioContext(), pcm = new DataView(bytes);
  const strings = new Set();
  let end = 0;
  for (const sample of metadata.samples) {
    assert.equal(sample.offset, end, 'the bank contains no missing or overlapping samples');
    end += sample.length;
    strings.add(sample.string);
    const decoded = bank.get(ctx, sample.string, sample.pitch);
    assert.equal(decoded.frequency, sample.frequency);
    assert.equal(decoded.buffer.sampleRate, metadata.sampleRate);
    assert.equal(decoded.buffer.length, sample.length);
    const data = decoded.buffer.getChannelData(0);
    let peak = 0;
    for (const value of data) {
      assert.ok(Number.isFinite(value) && Math.abs(value) <= 1);
      peak = Math.max(peak, Math.abs(value));
    }
    assert.ok(peak > 0.01, `${sample.file} is not silent`);
    for (const index of [0, 1, Math.floor(sample.length / 2), sample.length - 1]) {
      assert.equal(data[index], pcm.getInt16((sample.offset + index) * 2, true) / 32768);
    }
    assert.equal(bank.get(ctx, sample.string, sample.pitch).buffer, decoded.buffer, 'reuse decoded recordings');
  }
  assert.deepEqual([...strings].sort(), [1, 2, 3, 4, 5, 6]);
  assert.equal(end * 2, bytes.byteLength);
});

test('malformed or incomplete banks fail before playback', () => {
  assert.throws(() => createGuitarBank(metadata, bytes.slice(0, -1)), /数据无效/);
  assert.throws(() => createGuitarBank({...metadata, sampleRate: 0}, bytes), /数据无效/);
  assert.throws(() => createGuitarBank({...metadata, samples: metadata.samples.filter(sample => sample.string !== 6)}, bytes), /缺少琴弦/);
  for (const invalid of [{offset: -1}, {length: bytes.byteLength}, {frequency: NaN}, {string: 7}]) {
    const samples = [{...metadata.samples[0], ...invalid}, ...metadata.samples.slice(1)];
    assert.throws(() => createGuitarBank({...metadata, samples}, bytes), /索引无效/);
  }
});

test('all strings retain a real recording at high capo positions and natural harmonic pitches', () => {
  const open = [0, 64, 59, 55, 50, 45, 40], intervals = {5: 24, 7: 19, 12: 12};
  const ctx = audioContext();
  for (let string = 1; string <= 6; string++) {
    for (const capo of [0, 3, 12]) {
      for (const fret of [0, 15, 24]) {
        const pitch = soundingPitch(note({string, fret}), capo);
        assert.equal(pitch, open[string] + capo + fret);
        assert.ok(bank.get(ctx, string, pitch).buffer.length > 0);
      }
      for (const [fret, interval] of Object.entries(intervals)) {
        const pitch = soundingPitch(note({string, fret: Number(fret), tech: 'harmonic'}), capo);
        assert.equal(pitch, open[string] + capo + interval, 'harmonic fret is a node, not a semitone interval');
        const sample = bank.get(ctx, string, pitch);
        const choices = metadata.samples.filter(candidate => candidate.string === string);
        const nearest = choices.reduce((best, candidate) => Math.abs(candidate.pitch - pitch) < Math.abs(best.pitch - pitch) ? candidate : best);
        assert.equal(sample.frequency, nearest.frequency);
      }
    }
  }
});

test('slower playback stretches note timing without changing the calibrated guitar pitch', () => {
  const event = note();
  const normal = player([event]), slow = player([event]);
  normal.engine.schedule(0, 16, 10, 0, 1);
  slow.engine.schedule(0, 16, 10, 0, 0.5);
  const a = sources(normal.ctx)[0], b = sources(slow.ctx)[0];
  const sample = bank.get(normal.ctx, event.string, soundingPitch(event));
  near(a.playbackRate.events[0].value, hz(soundingPitch(event)) / sample.frequency);
  near(b.playbackRate.events[0].value, a.playbackRate.events[0].value);
  near(b.starts[0][0] - 10, (a.starts[0][0] - 10) * 2);
  near(releaseStart(slow.ctx) - b.starts[0][0], (releaseStart(normal.ctx) - a.starts[0][0]) * 2);
  assert.equal(a.buffer, b.buffer);
  assert.equal(normal.ctx.nodes.filter(node => node.kind === 'oscillator').length, 0, 'ordinary notes use only recorded audio');
});

test('upstrokes and downstrokes preserve their order and shared release when scheduling samples', () => {
  for (const [direction, strings] of [['down', [6, 5, 4]], ['up', [1, 2, 3]]]) {
    const events = strings.map((string, order) => note({string, fret: 0, strum: direction, strum_order: order, strum_steps: 0.12}));
    for (const rate of [1, 0.5]) {
      const {ctx, engine} = player(events);
      engine.schedule(8, 12, 10, 8, rate);
      const recorded = sources(ctx);
      assert.equal(recorded.length, 3);
      recorded.forEach((source, order) => near(source.starts[0][0], 10 + order * 0.0225 / rate));
      for (const gain of ctx.nodes.filter(node => node.kind === 'gain')) {
        const hold = gain.gain.events.filter(event => event.type === 'set' && event.value > 0).at(-1);
        near(hold.time, 10 + 0.75 / rate);
      }
    }
  }
});

test('light sing-along brushes change the recorded guitar envelope without changing pitch or timing', () => {
  const full = player([note()]), soft = player([note({gain: 0.55})]);
  for (const p of [full, soft]) p.engine.schedule(0, 16, 10, 0, 1);
  const peak = ctx => Math.max(...envelope(ctx).map(event => event.value));
  near(peak(soft.ctx), peak(full.ctx) * 0.55);
  assert.deepEqual(sources(soft.ctx)[0].starts, sources(full.ctx)[0].starts);
  assert.deepEqual(sources(soft.ctx)[0].playbackRate.events, sources(full.ctx)[0].playbackRate.events);
});

test('a connected slide crossing scheduling windows stays one continuous recorded voice', () => {
  const events = [note({step: 12}), note({step: 16, fret: 7, tech: 'slide'}), note({step: 20, fret: 9, tech: 'slide'})];
  const {ctx, engine} = player(events);
  engine.schedule(0, 16, 10, 0, 1);
  engine.schedule(16, 20, 10, 0, 1);
  engine.schedule(20, 24, 10, 0, 1);
  assert.equal(sources(ctx).length, 1);
  const source = sources(ctx)[0], bends = source.playbackRate.events.filter(event => event.type === 'exponential');
  assert.equal(bends.length, 2);
  const sample = bank.get(ctx, 1, soundingPitch(events[0]));
  bends.forEach((bend, index) => {
    near(bend.value, hz(soundingPitch(events[index + 1])) / sample.frequency);
    near(bend.time, 10 + timing.time(events[index + 1].step));
  });
  near(releaseStart(ctx), 10 + timing.time(24));
});

test('starting on a slide target plays that note instead of skipping an offscreen predecessor', () => {
  const events = [note({step: 12}), note({step: 16, fret: 7, tech: 'slide'})];
  const {ctx, engine} = player(events);
  engine.schedule(16, 20, 10, 16, 1);
  assert.equal(sources(ctx).length, 1);
  const source = sources(ctx)[0], sample = bank.get(ctx, 1, soundingPitch(events[1]));
  near(source.starts[0][0], 10);
  near(source.playbackRate.events[0].value, hz(soundingPitch(events[1])) / sample.frequency);
  assert.equal(source.playbackRate.events.filter(event => event.type === 'exponential').length, 0);
});

test('seeking inside a tied note plays its decay once across scheduling windows', () => {
  const held = note({step: 15, steps: 6, string: 3, fret: 0});
  for (const rate of [1, 0.75]) {
    const {ctx, engine} = player([held]);
    engine.schedule(16, 19, 10, 16, rate);
    engine.schedule(19, 24, 10, 16, rate);
    const [source] = sources(ctx);
    assert.equal(sources(ctx).length, 1);
    const factor = hz(soundingPitch(held)) / bank.get(ctx, held.string, soundingPitch(held)).frequency;
    near(source.starts[0][0], 10);
    near(source.starts[0][1], (timing.time(16) - timing.time(15)) * factor / rate);
    near(releaseStart(ctx), 10 + (timing.time(21) - timing.time(16)) / rate);
  }
});

test('ending and stopping voices disconnects sources, envelopes, harmonic filters and vibrato', () => {
  const {ctx, output, engine} = player([
    note({tech: 'harmonic', fret: 12, vibrato: true}),
    note({string: 6, fret: 0, role: 'bass'}),
  ]);
  engine.schedule(0, 16, 10, 0, 1);
  const recorded = sources(ctx), firstVoiceNodes = ctx.nodes.slice(0, ctx.nodes.indexOf(recorded[1]));
  assert.equal(recorded.length, 2);
  assert.ok(ctx.nodes.some(node => node.kind === 'filter'));
  assert.ok(ctx.nodes.some(node => node.kind === 'oscillator'));
  assert.ok(ctx.nodes.some(node => node.connections.includes(output)));
  recorded[0].onended();
  assert.ok(firstVoiceNodes.every(node => node.disconnects === 1));
  assert.equal(recorded[1].disconnects, 0, 'another sounding string remains connected');
  engine.stop();
  assert.ok(ctx.nodes.every(node => node.disconnects === 1));
  assert.equal(recorded[0].stops.length, 1, 'a naturally ended voice is no longer active');
  assert.equal(recorded[1].stops.length, 2, 'stop cancels the still-scheduled source');
  engine.stop();
  recorded.forEach(source => source.onended());
  assert.ok(ctx.nodes.every(node => node.disconnects === 1), 'cleanup is idempotent');
});
