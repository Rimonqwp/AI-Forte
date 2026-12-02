// Grand-staff notation of a piano score: full bars, the right notes after reading the accidentals back, and playback ends.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {abcKey, chordMarks, measures, rowAbc, speller, splitLength} from '../classroom/src/piano-abc.js';

const NATURAL = {C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11};
const SHARPS = 'FCGDAEB', FLATS = 'BEADGCF';

function readVoice(text, fifths) {
  const out = [];
  let tied = new Set();
  text.replace(/\|\]?\s*$/, '').split('|').forEach((bar, index) => {
    const signature = letter => fifths > 0 && SHARPS.slice(0, fifths).includes(letter) ? 1
      : fifths < 0 && FLATS.slice(0, -fifths).includes(letter) ? -1 : 0;
    const state = new Map();
    let at = 0;
    const token = /\[((?:[_^=]?[A-Ga-g][,']*-?)+)\](\d*)|([_^=]?)([A-Ga-g])([,']*)(\d*)(-?)|z(\d*)/g;
    for (const match of bar.matchAll(token)) {
      if (match[0][0] === 'z') { at += Number(match[8] || 1); continue; }
      const names = match[1] ? [...match[1].matchAll(/([_^=]?)([A-Ga-g])([,']*)(-?)/g)].map(m => m.slice(1))
        : [[match[3], match[4], match[5], match[7]]];
      const steps = Number((match[1] ? match[2] : match[6]) || 1), next = new Set();
      for (const [accidental, letter, marks, dash] of names) {
        const upper = letter.toUpperCase();
        const octave = (letter === upper ? 4 : 5) + [...marks].reduce((sum, mark) => sum + (mark === ',' ? -1 : 1), 0);
        const key = upper + octave;
        if (accidental) state.set(key, {'_': -1, '=': 0, '^': 1}[accidental]);
        const plain = 12 * (octave + 1) + NATURAL[upper];
        const continued = [...tied].find(pitch => at === 0 && Math.abs(pitch - plain) <= 1 && !accidental);
        const pitch = continued ?? plain + (state.get(key) ?? signature(upper));
        if (!tied.has(pitch)) out.push([index * 16 + at, pitch]);
        if (dash) next.add(pitch);
      }
      tied = next;
      at += steps;
    }
    assert.equal(at, 16, `bar ${index + 1} of "${bar}" has ${at} sixteenths`);
  });
  return out.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
}

function randomScore(fifths, seed) {
  let x = seed;
  const random = n => { x = (x * 1103515245 + 12345) % 2147483648; return Math.floor(x / 65536) % n; };
  const notes = [], bars = 6;
  for (const hand of 'RL') {
    for (let step = random(3); step < bars * 16;) {
      const gap = 1 + random(9), root = (hand === 'R' ? 64 : 40) + random(14);
      for (const pitch of new Set([root, root + random(3) * 4])) {
        notes.push({step, steps: Math.min(gap + random(4), bars * 16 - step), pitch, hand, role: 'melody', velocity: 70});
      }
      step += gap;
    }
  }
  return {fifths, bars, notes, chords: []};
}

for (let fifths = -7; fifths <= 7; fifths++) {
  const spell = speller(fifths);
  for (let pitch = 21; pitch <= 108; pitch++) {
    const {letter, alter, octave} = spell(pitch);
    assert.equal(12 * (octave + 1) + NATURAL['CDEFGAB'[letter]] + alter, pitch);
  }
  assert.match(abcKey(fifths), /^[A-G][#b]?$/);
  for (let seed = 1; seed < 12; seed++) {
    const score = randomScore(fifths, seed * 97 + fifths);
    const hands = {R: measures(score, 'R'), L: measures(score, 'L')};
    for (const hand of 'RL') {
      assert.equal(hands[hand].length, score.bars);
      for (const bar of hands[hand]) assert.equal(bar.reduce((sum, item) => { assert.equal(item.start, sum); return sum + item.steps; }, 0), 16);
      const line = rowAbc(score, hands, 0, score.bars).split('\n').find(text => text.startsWith(`[V:${hand}]`)).slice(6);
      assert.deepEqual(readVoice(line, fifths), score.notes.filter(note => note.hand === hand).map(note => [note.step, note.pitch])
        .sort((a, b) => a[0] - b[0] || a[1] - b[1]));
    }
    // Rows cover the song without gaps and only the first writes the meter.
    assert.match(rowAbc(score, hands, 0, 2), /M:4\/4/);
    assert.match(rowAbc(score, hands, 2, 2), /M:none/);
    assert.match(rowAbc(score, hands, 4, 2), /\|\]\n/);
  }
}

assert.deepEqual(splitLength(1, 7), [3, 4]);
assert.deepEqual(splitLength(3, 3), [1, 2]);
assert.deepEqual(splitLength(0, 14), [12, 2]);
assert.deepEqual(chordMarks({bars: 2, chords: ['C', 'C', 'G', 'Am']}), [[{offset: 0, name: 'C'}], [{offset: 0, name: 'G'}, {offset: 8, name: 'Am'}]]);

// The player file needs Vite's import.meta.env, so its pure parts are read with that replaced.
const source = (await readFile(new URL('../classroom/src/piano-player.js', import.meta.url), 'utf8')).replace('import.meta.env.BASE_URL', "'/'")
  .replace('./piano-expression.js', new URL('../classroom/src/piano-expression.js', import.meta.url).href);
const player = await import('data:text/javascript,' + encodeURIComponent(source));
assert.deepEqual([21, 22, 23, 60, 108].map(player.nearestSample), [21, 21, 24, 60, 108]);
assert.deepEqual([21, 60, 63, 66, 108].map(player.sampleName), ['A0.mp3', 'C4.mp3', 'Ds4.mp3', 'Fs4.mp3', 'C8.mp3']);
for (const pitch of player.SAMPLE_PITCHES) {
  await readFile(new URL('../classroom/public/assets/piano/' + player.sampleName(pitch), import.meta.url));
}
const held = {step: 0, steps: 2, pitch: 60}, short = {step: 8, steps: 2, pitch: 60}, dry = {step: 20, steps: 2, pitch: 64};
const ends = player.soundingEnds({notes: [held, short, dry], pedals: [{step: 0, steps: 16}]});
assert.deepEqual([held, short, dry].map(note => ends.get(note)), [8, 16, 22]);
console.log('piano notation: ok');

// Expression: marks stand on the right items, small notes lead in, and the clock can be read both ways.
const {performanceClock, ornaments, soundingPitches} = await import('../classroom/src/piano-expression.js');
const level = {fifths: 0, bars: 2, chords: [], notes: [
  {step: 0, steps: 4, pitch: 60, hand: 'R', role: 'melody', velocity: 80}, {step: 4, steps: 8, pitch: 72, hand: 'R', role: 'melody', velocity: 90},
  {step: 16, steps: 16, pitch: 64, hand: 'R', role: 'melody', velocity: 80}, ...[36, 43, 48].map(pitch => ({step: 0, steps: 16, pitch, hand: 'L', role: 'bass', velocity: 60}))],
expression: {dynamics: [{step: 0, mark: 'mp'}], hairpins: [{step: 0, steps: 16, kind: 'crescendo'}], graces: [{step: 4, hand: 'R', into: 72, pitches: [69, 71], kind: 'slide'}],
  rolls: [{step: 0, hand: 'L'}], fermatas: [{step: 16, hand: 'R'}], stops: [{step: 12, steps: 4}], texts: [{step: 16, text: 'rit.'}],
  stretches: [{step: 12, steps: 4, seconds: .3}, {step: 16, steps: 4, seconds: .1}]}};
const abc = rowAbc(level, {R: measures(level, 'R'), L: measures(level, 'L')}, 0, 2);
const upper = abc.split('\n').find(text => text.startsWith('[V:R]')), lower = abc.split('\n').find(text => text.startsWith('[V:L]'));
for (const part of ['!mp!', '!<(!', '!<)!', '{AB}c8', '"^//"', '"^rit."', '!fermata!E16']) assert.ok(upper.includes(part), `${part} in ${upper}`);
assert.ok(lower.includes('!arpeggio![') && !lower.includes('!mp!'));
assert.ok(!rowAbc({...level, expression: undefined}, {R: measures(level, 'R'), L: measures(level, 'L')}, 0, 2).includes('!'));
const plain = {time: step => step * .2, step: time => time / .2}, clock = performanceClock(level, plain);
assert.equal(performanceClock({notes: []}, plain), plain);
assert.ok(Math.abs(clock.time(12) - 2.4) < 1e-9 && Math.abs(clock.time(32) - 6.8) < 1e-9);
for (const step of [-2, 0, 5.5, 13, 16, 18.25, 31, 40]) assert.ok(Math.abs(clock.step(clock.time(step)) - step) < 1e-6);
const {small, delays} = ornaments(level);
assert.deepEqual(small.map(n => n.pitch), [69, 71]);
assert.ok(small[0].before > small[1].before && small.every(n => n.velocity < 90));
assert.deepEqual([...delays.values()], [0, .035, .07]);
assert.ok(soundingPitches(level).includes(71));
