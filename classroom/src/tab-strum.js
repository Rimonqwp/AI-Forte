const DIRECTIONS = new Set(['down', 'up']);

export const STRUM_LABEL = {down: '下扫（低音弦到高音弦）', up: '上扫（高音弦到低音弦）'};

// The arranger numbers strings in the order they are struck, starting at zero.
// Missing or invalid optional metadata keeps legacy tabs' simultaneous attacks.
export function strumDelaySteps(event) {
  if (!DIRECTIONS.has(event.strum) || !Number.isInteger(event.strum_order)
      || event.strum_order < 0 || event.strum_order > 5
      || !Number.isFinite(event.strum_steps) || event.strum_steps <= 0) return 0;
  const length = Math.max(event.steps, 1);
  return Math.min(event.strum_order * event.strum_steps, Math.max(0, length - 0.01));
}

// All values are seconds from the first downbeat, scaled by the playback rate.
// Delay the attack within the original note span; never move its release later.
export function notePlaybackWindow(event, timing, rate = 1) {
  const start = timing.time(event.step + strumDelaySteps(event)) / rate;
  const end = timing.time(event.step + Math.max(event.steps, 1)) / rate;
  return {start, end, duration: end - start};
}

export function strumGroups(events) {
  const groups = new Map();
  for (const event of events) {
    if (!DIRECTIONS.has(event.strum)) continue;
    const key = `${event.step}:${event.strum}`;
    if (!groups.has(key)) groups.set(key, {step: event.step, direction: event.strum, strings: new Set()});
    groups.get(key).strings.add(event.string);
  }
  return [...groups.values()].flatMap(group => {
    const strings = [...group.strings].sort((a, b) => a - b);
    if (strings.length < 3 || strings.some((string, i) => !Number.isInteger(string)
        || string < 1 || string > 6 || (i && string !== strings[i - 1] + 1))) return [];
    return [{step: group.step, direction: group.direction, count: strings.length}];
  });
}
