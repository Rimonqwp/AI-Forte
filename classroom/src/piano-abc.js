// A piano score (format piano-score-v1) as grand-staff notation. The same rules as workbench/piano_arrange.py:
// one voice per hand, sixteen sixteenths per bar, an attack lasts to the hand's next one at most.
const LETTERS = 'CDEFGAB';
const NATURAL = [0, 2, 4, 5, 7, 9, 11];
const KEYS = ['Cb', 'Gb', 'Db', 'Ab', 'Eb', 'Bb', 'F', 'C', 'G', 'D', 'A', 'E', 'B', 'F#', 'C#'];
const VALUES = [16, 12, 8, 6, 4, 3, 2, 1];
const ACCIDENTAL = {'-1': '_', 0: '=', 1: '^'};
export const HAND_LABEL = {R: '右手', L: '左手'};
export const MODE_LABEL = {solo: '独奏改编', original: '原曲钢琴'};
export const abcKey = fifths => KEYS[fifths + 7];

function keyAlterations(fifths) {
  const altered = Array(7).fill(0);
  const order = fifths > 0 ? [3, 0, 4, 1, 5, 2, 6] : [6, 2, 5, 1, 4, 0, 3];
  for (const letter of order.slice(0, Math.abs(fifths))) altered[letter] = Math.sign(fifths);
  return altered;
}

// pitch -> {letter (0 = C), alter, octave}, spelled the way the key signature writes it.
export function speller(fifths) {
  const altered = keyAlterations(fifths), names = new Map(), outside = fifths >= 0 ? 1 : -1;
  const add = (pitchClass, letter, alter) => { const pc = (pitchClass + 12) % 12; if (!names.has(pc)) names.set(pc, {letter, alter}); };
  NATURAL.forEach((base, i) => add(base + altered[i], i, altered[i]));
  NATURAL.forEach((base, i) => add(base, i, 0));
  NATURAL.forEach((base, i) => add(base + outside, i, outside));
  return pitch => {
    const {letter, alter} = names.get(pitch % 12);
    return {letter, alter, octave: Math.floor((pitch - NATURAL[letter] - alter) / 12) - 1};
  };
}

export function splitLength(position, length) {
  const out = [];
  while (length > 0) {
    // Anything shorter than a beat stays inside its beat, so every beat can be seen.
    const steps = VALUES.find(value => value <= length && (value >= 4 ? position % 4 === 0 : position % 4 + value <= 4));
    out.push(steps); position += steps; length -= steps;
  }
  return out;
}

// Per bar [{start, steps, pitches, onward}] for one hand; a rest has no pitches, onward means tied to the next.
export function measures(score, hand) {
  const total = score.bars * 16, groups = new Map();
  for (const note of score.notes) {
    if (note.hand !== hand) continue;
    if (!groups.has(note.step)) groups.set(note.step, []);
    groups.get(note.step).push(note);
  }
  const steps = [...groups.keys()].sort((a, b) => a - b), spans = [];
  let at = 0;
  steps.forEach((step, i) => {
    const after = steps[i + 1] ?? total, notes = groups.get(step);
    if (step > at) spans.push([at, step, []]);
    let end = Math.min(after, step + Math.max(...notes.map(note => note.steps)));
    if (after - end < 2) end = after;
    spans.push([step, end, [...new Set(notes.map(note => note.pitch))].sort((a, b) => a - b)]);
    at = end;
  });
  if (at < total) spans.push([at, total, []]);
  const bars = Array.from({length: score.bars}, () => []);
  for (let [start, end, pitches] of spans) {
    while (start < end) {
      const bar = Math.floor(start / 16), stop = Math.min(end, (bar + 1) * 16);
      for (const length of splitLength(start - bar * 16, stop - start)) {
        bars[bar].push({start: start - bar * 16, steps: length, pitches, onward: pitches.length > 0 && start + length < end});
        start += length;
      }
    }
  }
  return bars;
}

function abcPitch({letter, alter, octave}, state, altered, silent) {
  const key = `${letter}/${octave}`, current = state.get(key) ?? altered[letter];
  let text = '';
  // A note tied over the bar line keeps its accidental without writing it again.
  if (current !== alter && !silent) { text = ACCIDENTAL[alter]; state.set(key, alter); }
  const name = LETTERS[letter];
  if (octave >= 5) return text + name.toLowerCase() + "'".repeat(octave - 5);
  return text + name + ','.repeat(Math.max(0, 4 - octave));
}

// The bars first..first+count-1 as one ABC tune of two staves on a single line.
export function rowAbc(score, hands, first, count, {meter = first === 0} = {}) {
  const spell = speller(score.fifths), altered = keyAlterations(score.fifths);
  const voice = hand => {
    let tied = first > 0 ? tiedInto(hands[hand][first - 1]) : [];
    const bars = [], marks = expressionMarks(score, hands, hand, first, count);
    for (let bar = first; bar < Math.min(first + count, score.bars); bar++) {
      const state = new Map();
      let text = '';
      for (const {start, steps, pitches, onward} of hands[hand][bar]) {
        if (start && start % 4 === 0) text += ' ';
        const length = steps === 1 ? '' : String(steps);
        const {before = '', grace} = marks.get(bar * 16 + start) || {};
        text += before;
        // A chord tied over from the bar before is not struck again.
        if (grace && !(start === 0 && tied.length)) text += `{${grace.map(pitch => abcPitch(spell(pitch), state, altered)).join('')}}`;
        if (!pitches.length) text += ' z' + length + ' ';
        else {
          const names = pitches.map(pitch => abcPitch(spell(pitch), state, altered, start === 0 && tied.includes(pitch))
            + (onward ? '-' : ''));
          text += names.length > 1 ? `[${names.join('')}]${length}` : names[0].replace(/-?$/, dash => length + dash);
        }
        tied = onward ? pitches : [];
      }
      bars.push(text.trim().replace(/ +/g, ' '));
    }
    return bars.join(' | ') + (first + count >= score.bars ? ' |]' : ' |');
  };
  return ['X:1', '%%dynamic below', '%%volume below', `M:${meter ? '4/4' : 'none'}`, 'L:1/16', '%%score {R L}', `K:${abcKey(score.fifths)}`,
    'V:R clef=treble', 'V:L clef=bass', `[V:R] ${voice('R')}`, `[V:L] ${voice('L')}`].join('\n');
}

// What is written over or before an item: {item's step: {before, grace}}. The dynamics stand between the staves.
function expressionMarks(score, hands, hand, first, count) {
  const marks = new Map(), expression = score.expression;
  if (!expression) return marks;
  const from = first * 16, to = Math.min(first + count, score.bars) * 16;
  const items = hands[hand].slice(first, first + count).flatMap((bar, i) => bar.map(item => ({...item, at: (first + i) * 16 + item.start})));
  const add = (at, text) => marks.set(at, {...marks.get(at), before: (marks.get(at)?.before || '') + text});
  const onOrAfter = step => items.find(item => item.at >= step)?.at, sounding = step => items.findLast(item => item.at <= step)?.at;
  if (hand === 'R') {
    for (const {step, text} of expression.texts || []) if (step >= from && step < to) add(onOrAfter(step) ?? sounding(step), `"^${text}"`);
    for (const {step} of expression.stops || []) if (step >= from && step < to) add(onOrAfter(step) ?? sounding(step), '"^//"');
    for (const {step, mark} of expression.dynamics || []) if (step >= from && step < to) add(onOrAfter(step) ?? sounding(step), `!${mark}!`);
    for (const {step, steps, kind} of expression.hairpins || []) {
      const start = Math.max(step, from), end = Math.min(step + steps, to);
      const a = onOrAfter(start), b = sounding(end - 1);
      if (end <= start || a === undefined || b <= a) continue;
      const sign = kind === 'crescendo' ? '<' : '>';
      add(a, `!${sign}(!`);
      add(b, `!${sign})!`);
    }
  }
  const struck = at => items.some(item => item.at === at && item.pitches.length);
  for (const spot of expression.fermatas || []) if (spot.hand === hand && struck(spot.step)) add(spot.step, '!fermata!');
  for (const spot of expression.rolls || []) if (spot.hand === hand && struck(spot.step)) add(spot.step, '!arpeggio!');
  for (const {step, hand: own, pitches} of expression.graces || []) if (own === hand && struck(step)) marks.set(step, {...marks.get(step), grace: pitches});
  return marks;
}

function tiedInto(bar) {
  const last = bar[bar.length - 1];
  return last?.onward ? last.pitches : [];
}

// Chord names where they change: per bar [{offset, name}].
export function chordMarks(score) {
  let previous;
  return Array.from({length: score.bars}, (_, bar) => [0, 8].flatMap(offset => {
    const name = score.chords[bar * 2 + offset / 8];
    if (!name || name === previous) return [];
    previous = name;
    return [{offset, name}];
  }));
}
