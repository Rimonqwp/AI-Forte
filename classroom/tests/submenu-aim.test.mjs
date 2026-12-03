import test from 'node:test';
import assert from 'node:assert/strict';
import {
  DEFAULT_HOLD_DELAY_MS,
  getSubmenuNearEdge,
  isPointInRect,
  isPointInTriangle,
  isMovingTowardSubmenu,
  createSubmenuAimController,
} from '../src/submenu-aim.js';

function createFakeClock() {
  let now = 0;
  let nextId = 1;
  const timers = new Map();
  return {
    schedule(fn, ms) {
      const id = nextId++;
      timers.set(id, { fn, runAt: now + ms });
      return id;
    },
    cancel(id) {
      timers.delete(id);
    },
    advance(ms) {
      now += ms;
      while (true) {
        let readyId = null;
        let readyAt = Infinity;
        for (const [id, entry] of timers.entries()) {
          if (entry.runAt <= now && entry.runAt < readyAt) {
            readyId = id;
            readyAt = entry.runAt;
          }
        }
        if (readyId === null) break;
        const entry = timers.get(readyId);
        timers.delete(readyId);
        entry.fn();
      }
    },
    pendingCount() {
      return timers.size;
    },
  };
}

const rightSubmenu = { left: 200, right: 400, top: 0, bottom: 200 };
const leftSubmenu = { left: 0, right: 180, top: 0, bottom: 200 };
const bottomSubmenu = { left: 100, right: 300, top: 120, bottom: 280 };
const topSubmenu = { left: 100, right: 300, top: 0, bottom: 120 };

test('default hold delay is 300ms', () => {
  assert.equal(DEFAULT_HOLD_DELAY_MS, 300);
});

test('getSubmenuNearEdge selects the two corners on the near edge for all placements', () => {
  assert.deepEqual(getSubmenuNearEdge({ x: 100, y: 80 }, rightSubmenu), [
    { x: 200, y: 0 },
    { x: 200, y: 200 },
  ]);
  assert.deepEqual(getSubmenuNearEdge({ x: 240, y: 80 }, leftSubmenu), [
    { x: 180, y: 0 },
    { x: 180, y: 200 },
  ]);
  assert.deepEqual(getSubmenuNearEdge({ x: 180, y: 60 }, bottomSubmenu), [
    { x: 100, y: 120 },
    { x: 300, y: 120 },
  ]);
  assert.deepEqual(getSubmenuNearEdge({ x: 180, y: 180 }, topSubmenu), [
    { x: 100, y: 120 },
    { x: 300, y: 120 },
  ]);
  assert.equal(getSubmenuNearEdge({ x: 250, y: 50 }, rightSubmenu), null);
});

test('isPointInTriangle distinguishes interior, exterior and degenerate triangles', () => {
  const a = { x: 100, y: 50 };
  const b = { x: 200, y: 0 };
  const c = { x: 200, y: 200 };

  assert.equal(isPointInTriangle({ x: 150, y: 80 }, a, b, c), true);
  assert.equal(isPointInTriangle({ x: 150, y: 150 }, a, b, c), false);
  assert.equal(isPointInTriangle({ x: 90, y: 50 }, a, b, c), false);
  assert.equal(isPointInTriangle({ x: 150, y: 125 }, a, b, c), true); // on lower edge
  assert.equal(
    isPointInTriangle({ x: 50, y: 50 }, { x: 0, y: 0 }, { x: 100, y: 100 }, { x: 200, y: 200 }),
    false
  );
});

test('isPointInRect and isMovingTowardSubmenu work for diagonal and away paths', () => {
  assert.equal(isPointInRect({ x: 220, y: 100 }, rightSubmenu), true);
  assert.equal(isPointInRect({ x: 199, y: 100 }, rightSubmenu), false);

  // Moving diagonally from (100, 40) toward rightSubmenu
  assert.equal(isMovingTowardSubmenu({ x: 100, y: 40 }, { x: 140, y: 80 }, rightSubmenu), true);
  // Moving straight down from (100, 40) to (100, 90) -> outside triangle
  assert.equal(isMovingTowardSubmenu({ x: 100, y: 40 }, { x: 100, y: 90 }, rightSubmenu), false);
  // Moving away (left) from submenu -> outside triangle
  assert.equal(isMovingTowardSubmenu({ x: 100, y: 40 }, { x: 80, y: 40 }, rightSubmenu), false);
});

test('controller holds open while moving toward submenu and switches immediately on exit from cone', () => {
  const clock = createFakeClock();
  const activated = [];
  const controller = createSubmenuAimController({
    getSubmenuRect: () => rightSubmenu,
    onActivate: id => activated.push(id),
    schedule: clock.schedule,
    cancel: clock.cancel,
  });

  // First hover opens item A immediately
  controller.requestSwitch('A', { x: 100, y: 40 });
  assert.deepEqual(activated, ['A']);

  // Diagonal movement across item B toward submenu A stays inside triangle -> holds A open
  controller.requestSwitch('B', { x: 140, y: 80 });
  assert.deepEqual(activated, ['A']);
  assert.equal(clock.pendingCount(), 1);

  // Moving vertically downward exits the triangle -> switches to B immediately
  controller.recordPoint({ x: 140, y: 180 });
  assert.deepEqual(activated, ['A', 'B']);
  assert.equal(clock.pendingCount(), 0);
});

test('controller switches after 300ms when pointer stops inside the triangle', () => {
  const clock = createFakeClock();
  const activated = [];
  const controller = createSubmenuAimController({
    getSubmenuRect: () => rightSubmenu,
    onActivate: id => activated.push(id),
    schedule: clock.schedule,
    cancel: clock.cancel,
  });

  controller.requestSwitch('A', { x: 100, y: 40 });
  controller.requestSwitch('B', { x: 140, y: 80 });
  assert.deepEqual(activated, ['A']);

  clock.advance(299);
  assert.deepEqual(activated, ['A']);

  // Sub-pixel jitter must not reset the 300ms hold timer
  controller.recordPoint({ x: 140.2, y: 80.1 });
  clock.advance(1);
  assert.deepEqual(activated, ['A', 'B']);
});

test('controller resets 300ms timer while continuing toward submenu and cancels on entering submenu', () => {
  const clock = createFakeClock();
  const activated = [];
  const controller = createSubmenuAimController({
    getSubmenuRect: () => rightSubmenu,
    onActivate: id => activated.push(id),
    schedule: clock.schedule,
    cancel: clock.cancel,
  });

  controller.requestSwitch('A', { x: 100, y: 40 });
  controller.requestSwitch('B', { x: 130, y: 70 });

  clock.advance(200);
  // Still moving toward submenu inside triangle -> resets timer
  controller.recordPoint({ x: 165, y: 95 });
  clock.advance(200);
  assert.deepEqual(activated, ['A']);

  // Pointer reaches the open submenu -> cancels pending switch
  controller.recordPoint({ x: 210, y: 110 });
  clock.advance(500);
  assert.deepEqual(activated, ['A']);
  assert.equal(clock.pendingCount(), 0);
});

test('activateNow (keyboard/touch/click) bypasses prediction cone and cancels pending timers', () => {
  const clock = createFakeClock();
  const activated = [];
  const controller = createSubmenuAimController({
    getSubmenuRect: () => rightSubmenu,
    onActivate: id => activated.push(id),
    schedule: clock.schedule,
    cancel: clock.cancel,
  });

  controller.requestSwitch('A', { x: 100, y: 40 });
  controller.requestSwitch('B', { x: 140, y: 80 });
  assert.equal(clock.pendingCount(), 1);

  controller.activateNow('C');
  assert.deepEqual(activated, ['A', 'C']);
  assert.equal(clock.pendingCount(), 0);

  clock.advance(500);
  assert.deepEqual(activated, ['A', 'C']);
});

test('dispose clears pending timers so no switch fires after unmount', () => {
  const clock = createFakeClock();
  const activated = [];
  const controller = createSubmenuAimController({
    getSubmenuRect: () => rightSubmenu,
    onActivate: id => activated.push(id),
    schedule: clock.schedule,
    cancel: clock.cancel,
  });

  controller.requestSwitch('A', { x: 100, y: 40 });
  controller.requestSwitch('B', { x: 140, y: 80 });
  controller.dispose();

  clock.advance(500);
  assert.deepEqual(activated, ['A']);
  assert.equal(clock.pendingCount(), 0);
});
