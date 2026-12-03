// Hover submenu prediction cone (safe triangle).
// Keeps an open submenu alive while a mouse cursor moves toward its near edge,
// switches immediately once the cursor leaves the triangle, and switches after
// 300 ms if the cursor stops inside the triangle.

export const DEFAULT_HOLD_DELAY_MS = 300;
const MIN_MOVE_DISTANCE_SQ = 1;

function cross(origin, a, b) {
  return (a.x - origin.x) * (b.y - origin.y) - (a.y - origin.y) * (b.x - origin.x);
}

export function isPointInRect(point, rect) {
  if (!point || !rect) return false;
  return (
    point.x >= rect.left &&
    point.x <= rect.right &&
    point.y >= rect.top &&
    point.y <= rect.bottom
  );
}

export function getSubmenuNearEdge(point, rect, placement = 'auto') {
  if (!point || !rect) return null;
  if (rect.right <= rect.left || rect.bottom <= rect.top) return null;

  let side = placement;
  if (side === 'auto') {
    const dx = point.x < rect.left ? rect.left - point.x : point.x > rect.right ? point.x - rect.right : 0;
    const dy = point.y < rect.top ? rect.top - point.y : point.y > rect.bottom ? point.y - rect.bottom : 0;
    if (dx === 0 && dy === 0) return null;
    if (dx >= dy) {
      side = point.x < rect.left ? 'right' : 'left';
    } else {
      side = point.y < rect.top ? 'bottom' : 'top';
    }
  }

  switch (side) {
    case 'right':
      return [
        { x: rect.left, y: rect.top },
        { x: rect.left, y: rect.bottom },
      ];
    case 'left':
      return [
        { x: rect.right, y: rect.top },
        { x: rect.right, y: rect.bottom },
      ];
    case 'bottom':
      return [
        { x: rect.left, y: rect.top },
        { x: rect.right, y: rect.top },
      ];
    case 'top':
      return [
        { x: rect.left, y: rect.bottom },
        { x: rect.right, y: rect.bottom },
      ];
    default:
      return null;
  }
}

export function isPointInTriangle(point, a, b, c) {
  if (!point || !a || !b || !c) return false;
  if (cross(a, b, c) === 0) return false;
  const d1 = cross(point, a, b);
  const d2 = cross(point, b, c);
  const d3 = cross(point, c, a);
  const hasNeg = d1 < 0 || d2 < 0 || d3 < 0;
  const hasPos = d1 > 0 || d2 > 0 || d3 > 0;
  return !(hasNeg && hasPos);
}

export function isMovingTowardSubmenu(prevPoint, currentPoint, submenuRect, placement = 'auto') {
  if (!currentPoint || !submenuRect) return false;
  if (isPointInRect(currentPoint, submenuRect)) return true;
  if (!prevPoint) return false;
  const edge = getSubmenuNearEdge(prevPoint, submenuRect, placement);
  if (!edge) return false;
  return isPointInTriangle(currentPoint, prevPoint, edge[0], edge[1]);
}

function movedEnough(a, b) {
  if (!a || !b) return true;
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  return dx * dx + dy * dy >= MIN_MOVE_DISTANCE_SQ;
}

export function createSubmenuAimController({
  getSubmenuRect,
  onActivate,
  holdDelayMs = DEFAULT_HOLD_DELAY_MS,
  placement = 'auto',
  historySize = 3,
  schedule = (fn, ms) => setTimeout(fn, ms),
  cancel = id => clearTimeout(id),
}) {
  const maxHistory = Math.max(1, historySize);
  let activeId = null;
  let pendingId;
  let hasPending = false;
  let timerId = null;
  let history = [];

  const clearTimer = () => {
    if (timerId !== null) {
      cancel(timerId);
      timerId = null;
    }
  };

  const clearPending = () => {
    clearTimer();
    hasPending = false;
    pendingId = undefined;
  };

  const pushPoint = point => {
    if (!point || typeof point.x !== 'number' || typeof point.y !== 'number') return false;
    const last = history[history.length - 1];
    if (!movedEnough(last, point)) return false;
    history.push({ x: point.x, y: point.y });
    if (history.length > maxHistory) history.shift();
    return true;
  };

  const getPreviousPoint = () => (history.length > 0 ? history[0] : null);

  const commit = nextId => {
    clearPending();
    if (nextId === activeId) return;
    activeId = nextId;
    onActivate?.(nextId);
  };

  const armHoldTimer = () => {
    clearTimer();
    timerId = schedule(() => {
      timerId = null;
      if (!hasPending) return;
      const target = pendingId;
      commit(target);
    }, holdDelayMs);
  };

  return {
    setActive(id, point) {
      if (id !== activeId) {
        clearPending();
        activeId = id;
      }
      if (id == null) {
        history = [];
      } else if (point) {
        pushPoint(point);
      }
    },

    recordPoint(point) {
      if (!point || typeof point.x !== 'number' || typeof point.y !== 'number') return;
      const prevPoint = getPreviousPoint();
      const moved = pushPoint(point);
      if (!moved || activeId == null || !hasPending) return;

      const rect = getSubmenuRect?.();
      if (!rect) {
        commit(pendingId);
        return;
      }
      if (isPointInRect(point, rect)) {
        clearPending();
        return;
      }
      if (isMovingTowardSubmenu(prevPoint, point, rect, placement)) {
        armHoldTimer();
      } else {
        commit(pendingId);
      }
    },

    requestSwitch(nextId, point) {
      if (nextId === activeId) {
        clearPending();
        if (point) pushPoint(point);
        return;
      }

      if (activeId == null) {
        if (point) pushPoint(point);
        commit(nextId);
        return;
      }

      const prevPoint = getPreviousPoint();
      const rect = getSubmenuRect?.();
      if (point) pushPoint(point);

      if (rect && point && isMovingTowardSubmenu(prevPoint, point, rect, placement)) {
        pendingId = nextId;
        hasPending = true;
        armHoldTimer();
        return;
      }

      commit(nextId);
    },

    cancelPending() {
      clearPending();
    },

    activateNow(id) {
      clearPending();
      if (id === activeId) return;
      activeId = id;
      onActivate?.(id);
    },

    dispose() {
      clearPending();
      history = [];
    },
  };
}
