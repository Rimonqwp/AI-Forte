import test from 'node:test';
import assert from 'node:assert/strict';
import {notePlaybackWindow, strumDelaySteps, strumGroups} from '../classroom/src/tab-strum.js';

const timing = {time: step => step * 0.1875};
const stroke = (direction, strings) => strings.map((string, order) => ({
  step: 8, steps: 4, string, strum: direction, strum_order: order, strum_steps: 0.12,
}));
const near = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-10, `${actual} != ${expected}`);

test('downstrokes start bass first and upstrokes start treble first, with the same release', () => {
  for (const [direction, strings] of [['down', [6, 5, 4]], ['up', [1, 2, 3]]]) {
    const events = stroke(direction, strings);
    const windows = events.map(event => notePlaybackWindow(event, timing));
    windows.forEach((window, index) => {
      near(window.start, timing.time(8) + index * 0.0225);
      near(window.end, timing.time(12));
      near(window.duration, timing.time(4) - index * 0.0225);
    });
    assert.ok(windows[0].start < windows[1].start && windows[1].start < windows[2].start);
  }
});

test('slower playback scales both the sweep and note length', () => {
  const event = stroke('down', [6, 5, 4])[2];
  const normal = notePlaybackWindow(event, timing);
  const slow = notePlaybackWindow(event, timing, 0.5);
  for (const key of ['start', 'end', 'duration']) near(slow[key], normal[key] * 2);
});

test('sweep follows local tracked tempo including a beat boundary', () => {
  const drifting = {time: step => step <= 8 ? step * 0.2 : 1.6 + (step - 8) * 0.3};
  const event = {...stroke('down', [6, 5, 4])[2], step: 7.9};
  const window = notePlaybackWindow(event, drifting);
  near(window.start, 1.6 + 0.14 * 0.3);
  near(window.end, 1.6 + 3.9 * 0.3);
});

test('legacy notes and incomplete strum metadata keep their original timing', () => {
  const plain = {step: 8, steps: 4, string: 1};
  for (const extra of [{}, {strum: 'down'}, {strum: 'other', strum_order: 2, strum_steps: 0.12},
    {strum: 'down', strum_order: -1, strum_steps: 0.12}, {strum: 'up', strum_order: 2, strum_steps: NaN}]) {
    const event = {...plain, ...extra};
    assert.equal(strumDelaySteps(event), 0);
    assert.deepEqual(notePlaybackWindow(event, timing), {start: 1.5, end: 2.25, duration: 0.75});
  }
});

test('an oversized sweep cannot move the note beyond its original release', () => {
  const event = {...stroke('down', [6, 5, 4])[2], steps: 1, strum_steps: 2};
  const window = notePlaybackWindow(event, timing);
  assert.ok(window.start < window.end && window.duration > 0);
  near(window.end, timing.time(9));
});

test('one arrow represents at least three distinct adjacent strings', () => {
  assert.deepEqual(strumGroups(stroke('down', [6, 5, 4])), [{step: 8, direction: 'down', count: 3}]);
  assert.deepEqual(strumGroups(stroke('up', [1, 2, 3])), [{step: 8, direction: 'up', count: 3}]);
  for (const strings of [[6, 4, 2], [6, 5], [6, 6, 5], [7, 6, 5]]) {
    assert.deepEqual(strumGroups(stroke('down', strings)), []);
  }
  assert.deepEqual(strumGroups([{step: 0, string: 1}, {step: 0, string: 2}, {step: 0, string: 3}]), []);
});
