import {useEffect, useRef, useState} from 'react';

function barAt(target, sheet) {
  const button = target?.closest('[data-bar]');
  return button && sheet.contains(button) ? Number(button.dataset.bar) : null;
}

function stopTracking(press) {
  if (!press) return;
  clearTimeout(press.hold);
  cancelAnimationFrame(press.scrollFrame);
}

export function useTabRangeGesture(onSelect) {
  const sheet = useRef(null), gesture = useRef(null), suppressClick = useRef(false);
  const [draft, setDraft] = useState(null);

  useEffect(() => {
    const element = sheet.current;
    // Let a swipe scroll normally. After a long press, vertical movement extends the range.
    const touchMove = event => {
      if (gesture.current?.dragging && event.touches.length === 1 && event.cancelable) event.preventDefault();
    };
    element.addEventListener('touchmove', touchMove, {passive: false});
    return () => {
      element.removeEventListener('touchmove', touchMove);
      stopTracking(gesture.current);
      gesture.current = null;
    };
  }, []);

  function preview(press, bar) {
    if (press.dragging && press.last === bar) return;
    press.dragging = true;
    press.last = bar;
    setDraft({first: Math.min(press.anchor, bar), last: Math.max(press.anchor, bar)});
  }

  function track(press, x, y, scroll) {
    cancelAnimationFrame(press.scrollFrame);
    const pane = press.pane, rect = pane.getBoundingClientRect();
    const top = Math.max(0, rect.top), bottom = Math.min(window.innerHeight, rect.bottom);
    const hitY = Math.max(top + 2, Math.min(bottom - 2, y));
    const bar = barAt(document.elementFromPoint(x, hitY), sheet.current);
    if (bar !== null) preview(press, bar);
    if (!scroll) return;
    const edge = 30;
    const distance = hitY < top + edge ? hitY - top - edge : Math.max(0, hitY - bottom + edge);
    const before = pane.scrollTop;
    pane.scrollTop += Math.round(distance / 2);
    if (pane.scrollTop !== before) press.scrollFrame = requestAnimationFrame(() => track(press, x, y, true));
  }

  function cancel() {
    stopTracking(gesture.current);
    gesture.current = null;
    suppressClick.current = true;
    setDraft(null);
  }

  function pointerDown(event) {
    if (gesture.current) {
      if (event.pointerType === 'touch' && !event.isPrimary) cancel();
      return;
    }
    if (!event.isPrimary || event.button !== 0) return;
    const anchor = barAt(event.target, sheet.current);
    if (anchor === null) return;
    suppressClick.current = false;
    const press = {id: event.pointerId, anchor, last: anchor, x: event.clientX, y: event.clientY,
      pane: sheet.current.closest('.tab-practice-paper') || sheet.current};
    gesture.current = press;
    event.target.closest('[data-bar]').setPointerCapture(event.pointerId);
    press.hold = setTimeout(() => preview(press, anchor), 350);
  }

  function pointerMove(event) {
    const press = gesture.current;
    if (!press || press.id !== event.pointerId) return;
    if (!press.dragging) {
      if (Math.hypot(event.clientX - press.x, event.clientY - press.y) < 6) return;
      if (event.pointerType === 'touch') { cancel(); return; }
      clearTimeout(press.hold);
      preview(press, press.anchor);
    }
    track(press, event.clientX, event.clientY, true);
  }

  function pointerUp(event) {
    const press = gesture.current;
    if (!press || press.id !== event.pointerId) return;
    stopTracking(press);
    gesture.current = null;
    if (!press.dragging) return;
    track(press, event.clientX, event.clientY, false);
    suppressClick.current = true;
    setDraft(null);
    onSelect(Math.min(press.anchor, press.last), Math.max(press.anchor, press.last));
  }

  function pointerCancel(event) {
    if (gesture.current?.id === event.pointerId) cancel();
  }

  const cancelGesture = () => {
    if (!gesture.current) return false;
    cancel();
    return true;
  };

  return {draft, cancelGesture, sheetProps: {
    ref: sheet,
    onPointerDown: pointerDown,
    onPointerMove: pointerMove,
    onPointerUp: pointerUp,
    onPointerCancel: pointerCancel,
    onLostPointerCapture: pointerCancel,
    onContextMenu: event => { if (gesture.current) event.preventDefault(); },
    onClickCapture: event => {
      if (suppressClick.current && event.detail !== 0) { event.preventDefault(); event.stopPropagation(); }
    },
  }};
}
