import { useCallback, useEffect, useRef } from 'react';
import { createSubmenuAimController, DEFAULT_HOLD_DELAY_MS } from './submenu-aim.js';

function isMousePointer(event) {
  return event?.pointerType === 'mouse';
}

function pointFromEvent(event) {
  if (typeof event?.clientX !== 'number' || typeof event?.clientY !== 'number') return null;
  return { x: event.clientX, y: event.clientY };
}

/**
 * Prediction cone (safe triangle) hook for hover-triggered submenus.
 * Applies only to mouse pointer input; keyboard and touch interactions remain unchanged.
 */
export function useSubmenuAim({
  activeId,
  onActiveChange,
  submenuRef,
  placement = 'auto',
  holdDelayMs = DEFAULT_HOLD_DELAY_MS,
  enabled = true,
}) {
  const onActiveChangeRef = useRef(onActiveChange);
  onActiveChangeRef.current = onActiveChange;

  const submenuRefLatest = useRef(submenuRef);
  submenuRefLatest.current = submenuRef;

  const activeIdRef = useRef(activeId);
  activeIdRef.current = activeId;

  const controllerRef = useRef(null);

  useEffect(() => {
    const controller = createSubmenuAimController({
      getSubmenuRect: () => submenuRefLatest.current?.current?.getBoundingClientRect?.() ?? null,
      onActivate: nextId => onActiveChangeRef.current?.(nextId),
      holdDelayMs,
      placement,
    });
    controller.setActive(activeIdRef.current);
    controllerRef.current = controller;
    return () => controller.dispose();
  }, [holdDelayMs, placement]);

  useEffect(() => {
    controllerRef.current?.setActive(activeId);
  }, [activeId]);

  useEffect(() => {
    if (!enabled || activeId == null) return undefined;
    const handlePointerMove = event => {
      if (!isMousePointer(event)) return;
      controllerRef.current?.recordPoint(pointFromEvent(event));
    };
    window.addEventListener('pointermove', handlePointerMove, { passive: true });
    return () => window.removeEventListener('pointermove', handlePointerMove);
  }, [enabled, activeId]);

  const getItemProps = useCallback(
    id => ({
      onPointerEnter: event => {
        if (!enabled || !isMousePointer(event)) return;
        controllerRef.current?.requestSwitch(id, pointFromEvent(event));
      },
    }),
    [enabled]
  );

  const getSubmenuProps = useCallback(
    () => ({
      onPointerEnter: event => {
        if (!enabled || !isMousePointer(event)) return;
        controllerRef.current?.cancelPending();
      },
    }),
    [enabled]
  );

  const handleMenuPointerLeave = useCallback(
    event => {
      if (!enabled || !isMousePointer(event)) return;
      controllerRef.current?.requestSwitch(null, pointFromEvent(event));
    },
    [enabled]
  );

  const activateImmediately = useCallback(id => {
    controllerRef.current?.activateNow(id);
  }, []);

  const cancelPending = useCallback(() => {
    controllerRef.current?.cancelPending();
  }, []);

  return {
    getItemProps,
    getSubmenuProps,
    handleMenuPointerLeave,
    activateImmediately,
    cancelPending,
  };
}
