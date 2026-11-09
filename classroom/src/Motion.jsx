import React, { createContext, useContext, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react';
import { useDisplayPreferences } from './display-preferences.js';

const MotionContext = createContext(null);
const reducedQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
const compactQuery = window.matchMedia('(max-width: 900px)');
const subscribeReduced = listener => { reducedQuery.addEventListener('change', listener); return () => reducedQuery.removeEventListener('change', listener); };
const subscribeCompact = listener => { compactQuery.addEventListener('change', listener); return () => compactQuery.removeEventListener('change', listener); };

export function useReducedMotion() {
  const { reducedMotion } = useDisplayPreferences();
  const systemReduced = useSyncExternalStore(subscribeReduced, () => reducedQuery.matches);
  return reducedMotion || systemReduced;
}

export function useCompactNavigation() {
  return useSyncExternalStore(subscribeCompact, () => compactQuery.matches);
}

// Keep the real subtree alive through its exit, including portal content. Closing
// surfaces become inert immediately; timers are cancelled on reversal/unmount.
export function useMotionPresence(open, duration = 160) {
  const reduced = useReducedMotion();
  const [retained, setRetained] = useState(open);
  useLayoutEffect(() => {
    if (open) { setRetained(true); return; }
    if (!retained) return;
    if (reduced) { setRetained(false); return; }
    const timer = window.setTimeout(() => setRetained(false), duration);
    return () => window.clearTimeout(timer);
  }, [open, retained, reduced, duration]);
  return { present: open || retained, phase: open ? 'enter' : 'exit', reduced };
}

function surfaceProps(phase, preset) {
  return { 'data-motion': preset, 'data-motion-state': phase, ...(phase === 'exit' ? { inert: true, 'aria-hidden': true } : {}) };
}

// Portal-owning components put these attributes on their actual DOM root.
export function useMotionSurface(preset) {
  return surfaceProps(useContext(MotionContext) || 'enter', preset);
}

export function MotionPresence({ show, preset = 'menu', children }) {
  const parentPhase = useContext(MotionContext);
  const { present, phase: ownPhase } = useMotionPresence(!!show);
  const phase = parentPhase === 'exit' ? 'exit' : ownPhase;
  const last = useRef(children);
  useLayoutEffect(() => { if (show) last.current = children; }, [show, children]);
  if (!present) return null;
  const child = show ? children : last.current;
  const content = React.isValidElement(child) && typeof child.type === 'string'
    ? React.cloneElement(child, surfaceProps(phase, preset)) : child;
  return <MotionContext.Provider value={phase}>{content}</MotionContext.Provider>;
}

// Out, then in: there is only one interactive page at a time, without stacking
// duplicate forms, ids or focus traps. A quick second selection replaces the target.
export function MotionSwap({ motionKey, preset = 'page', children, onReady }) {
  const elements = React.Children.toArray(children).filter(React.isValidElement);
  const incoming = React.Children.only(elements.length === 1 ? elements[0] : children);
  const parentPhase = useContext(MotionContext);
  const reduced = useReducedMotion();
  const [displayed, setDisplayed] = useState(motionKey);
  const last = useRef(incoming);
  const readyKey = useRef(Symbol());
  const changing = displayed !== motionKey;
  const exitDuration = preset === 'dialog' ? 160 : 120;
  useLayoutEffect(() => {
    if (!changing) return;
    if (reduced) { setDisplayed(motionKey); return; }
    const timer = window.setTimeout(() => setDisplayed(motionKey), exitDuration);
    return () => window.clearTimeout(timer);
  }, [changing, motionKey, reduced, exitDuration]);
  useLayoutEffect(() => {
    if (!changing) {
      last.current = incoming;
      if (readyKey.current !== motionKey) { readyKey.current = motionKey; onReady?.(); }
    }
  }, [changing, children, motionKey, onReady]);
  const child = changing ? last.current : incoming;
  const phase = parentPhase === 'exit' || changing ? 'exit' : 'enter';
  return <MotionContext.Provider value={phase}>{React.cloneElement(child, { ...surfaceProps(phase, preset), key: displayed })}</MotionContext.Provider>;
}
