// How a level of a piano score is played: where time is added, and the small notes before a note.
// The same rules as workbench/piano_levels.py.
export const LEVEL_LABEL = {none: '无', easy: '简单', medium: '中等', hard: '困难'};
const GRACE_SECONDS = {grace: .08, slide: .055};
const ROLL_SECONDS = .035;

const extraAt = (stretches, step) => stretches.reduce((sum, s) => sum + s.seconds * Math.min(1, Math.max(0, (step - s.step) / s.steps)), 0);

// The score's clock with its pauses and slowing down. Beside the recording the plain clock is used instead.
export function performanceClock(score, base) {
  const stretches = score.expression?.stretches || [];
  if (!stretches.length) return base;
  const total = stretches.reduce((sum, s) => sum + s.seconds, 0);
  const time = step => base.time(step) + extraAt(stretches, step);
  const step = t => {
    let low = base.step(t - total), high = base.step(t);
    for (let i = 0; i < 40; i++) {
      const mid = (low + high) / 2;
      if (time(mid) <= t) low = mid; else high = mid;
    }
    return low;
  };
  return {time, step};
}

// {small: notes played just before their note, delays: how long a rolled chord's notes wait}.
export function ornaments(score) {
  const {graces = [], rolls = []} = score.expression || {};
  const at = new Map();
  for (const note of graces.length || rolls.length ? score.notes : []) {
    const key = note.step + note.hand;
    if (!at.has(key)) at.set(key, []);
    at.get(key).push(note);
  }
  const small = graces.flatMap(({step, hand, into, pitches, kind}) => {
    const main = at.get(step + hand)?.find(note => note.pitch === into);
    const unit = GRACE_SECONDS[kind], count = pitches.length;
    return main ? pitches.map((pitch, i) => ({step, hand, pitch, before: (count - i) * unit, seconds: unit,
      velocity: Math.max(18, Math.round(main.velocity * (.62 + .2 * i / count)))})) : [];
  });
  const delays = new Map();
  for (const {step, hand} of rolls) {
    [...(at.get(step + hand) || [])].sort((a, b) => a.pitch - b.pitch).forEach((note, i) => delays.set(note, i * ROLL_SECONDS));
  }
  return {small, delays};
}

export const soundingPitches = score => [...score.notes.map(note => note.pitch), ...(score.expression?.graces || []).flatMap(grace => grace.pitches)];
