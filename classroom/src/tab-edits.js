import {useCallback, useEffect, useRef, useState} from 'react';
import {soundingPitch} from './tab-guitar.js';
import {workbenchRequest} from './workbench-api.js';

// Hand corrections to a generated tab, kept apart from it: generated notes removed by their
// "step:string" slot, and notes added in their place. A corrected note is a removal plus an addition.
export const EMPTY_EDITS = Object.freeze({remove: [], add: []});
export const slotKey = event => `${event.step}:${event.string}`;
export const editCount = edits => new Set([...edits.remove, ...edits.add.map(slotKey)]).size;
export const HARMONIC_FRETS = [5, 7, 12];

export function applyEdits(tab, edits) {
  if (!tab || !edits || (!edits.remove.length && !edits.add.length)) return tab;
  const removed = new Set(edits.remove), added = new Set(edits.add.map(slotKey));
  const events = tab.events.filter(event => !removed.has(slotKey(event)) && !added.has(slotKey(event)))
    .concat(edits.add.map(event => ({...event})));
  events.sort((a, b) => a.step - b.step || a.string - b.string);
  return {...tab, events, edited: true};
}

// The note as saved: whole numbers in range, a sounding pitch that matches string, fret and capo,
// and strum timing only while it still sits where its strum was.
export function normalizeNote(note, tab, original) {
  const step = Math.max(0, Math.min(tab.bars * 16 - 1, Math.round(note.step)));
  const string = Math.max(1, Math.min(6, Math.round(note.string)));
  const fret = Math.max(0, Math.min(24, Math.round(note.fret)));
  const steps = Math.max(1, Math.min(64, tab.bars * 16 - step, Math.round(note.steps || 2)));
  const tech = note.tech === 'harmonic' && !HARMONIC_FRETS.includes(fret) ? null : note.tech || null;
  const out = {step, string, fret, steps, role: note.role || 'melody', source: note.source ?? null, tech,
    vibrato: !!note.vibrato, manual: true};
  out.pitch = soundingPitch(out, tab.capo);
  const strummed = original?.strum && original.step === step && original.string === string;
  if (strummed) Object.assign(out, {strum: original.strum, strum_order: original.strum_order, strum_steps: original.strum_steps});
  return out;
}

// Put `note` in place of the note at `fromKey` (null for a new note), replacing whatever was in its slot.
export function placeNote(edits, tab, fromKey, note) {
  const to = slotKey(note);
  const current = new Map(tab.events.map(event => [slotKey(event), event]));
  const remove = new Set(edits.remove);
  for (const key of [fromKey, to]) {
    if (key && current.get(key) && !current.get(key).manual) remove.add(key);
  }
  const add = edits.add.filter(event => ![fromKey, to].includes(slotKey(event)));
  add.push(note);
  return {remove: [...remove], add};
}

export function deleteNote(edits, tab, key) {
  const event = tab.events.find(item => slotKey(item) === key);
  if (!event) return edits;
  if (event.manual) return {remove: edits.remove, add: edits.add.filter(item => slotKey(item) !== key)};
  return {remove: [...new Set([...edits.remove, key])], add: edits.add};
}

const sameEdits = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// Loads, saves (shortly after each change) and undoes the corrections for one job's version.
export function useTabEdits(jobId, variant) {
  const key = jobId ? `${jobId}/${variant}` : null;
  const [state, setState] = useState({key: null, edits: EMPTY_EDITS, past: [], future: [], status: 'idle', error: ''});
  const pending = useRef(null);

  const save = useCallback(async (target, edits, revision) => {
    try {
      await workbenchRequest(`/jobs/${encodeURIComponent(target.jobId)}/edits/${encodeURIComponent(target.variant)}`,
        {method: 'PUT', body: JSON.stringify(edits), keepalive: true});
      setState(current => current.key === target.key && current.revision === revision ? {...current, status: 'saved', error: ''} : current);
    } catch (error) {
      setState(current => current.key === target.key && current.revision === revision ? {...current, status: 'save-error', error: error.message} : current);
    }
  }, []);
  const flush = useCallback(() => {
    const job = pending.current;
    if (!job) return;
    pending.current = null;
    clearTimeout(job.timer);
    save(job.target, job.edits, job.revision);
  }, [save]);

  useEffect(() => {
    if (!key) return undefined;
    const controller = new AbortController();
    setState({key, edits: EMPTY_EDITS, past: [], future: [], status: 'loading', error: '', revision: 0});
    workbenchRequest(`/jobs/${encodeURIComponent(jobId)}/edits/${encodeURIComponent(variant)}`, {signal: controller.signal})
      .then(data => setState(current => current.key === key
        ? {...current, edits: {remove: data.remove || [], add: data.add || []}, status: 'saved'} : current))
      .catch(error => {
        if (!controller.signal.aborted) setState(current => current.key === key ? {...current, status: 'load-error', error: error.message} : current);
      });
    return () => { controller.abort(); flush(); };
  }, [key, jobId, variant, flush]);
  useEffect(() => {
    window.addEventListener('pagehide', flush);
    return () => window.removeEventListener('pagehide', flush);
  }, [flush]);

  // kind: 'change' records history, 'undo'/'redo' walk it, 'retry' saves the same corrections again.
  const update = useCallback((kind, next) => {
    setState(current => {
      if (current.key !== key || current.status === 'loading' || current.status === 'load-error') return current;
      let edits = current.edits, past = current.past, future = current.future;
      if (kind === 'change') {
        edits = typeof next === 'function' ? next(current.edits) : next;
        if (sameEdits(edits, current.edits)) return current;
        past = [...past, current.edits].slice(-200);
        future = [];
      } else if (kind === 'undo') {
        if (!past.length) return current;
        edits = past[past.length - 1];
        past = past.slice(0, -1);
        future = [current.edits, ...future];
      } else if (kind === 'redo') {
        if (!future.length) return current;
        edits = future[0];
        future = future.slice(1);
        past = [...past, current.edits];
      }
      const revision = (current.revision || 0) + 1;
      clearTimeout(pending.current?.timer);
      pending.current = {target: {key, jobId, variant}, edits, revision, timer: setTimeout(flush, kind === 'retry' ? 0 : 500)};
      return {...current, edits, past, future, revision, status: 'saving', error: ''};
    });
  }, [key, jobId, variant, flush]);

  const mine = state.key === key;
  const ready = mine && ['saved', 'saving', 'save-error'].includes(state.status);
  return {
    edits: mine ? state.edits : EMPTY_EDITS,
    status: mine ? state.status : 'idle',
    error: mine ? state.error : '',
    ready,
    canUndo: ready && state.past.length > 0,
    canRedo: ready && state.future.length > 0,
    change: next => update('change', next),
    undo: () => update('undo'),
    redo: () => update('redo'),
    retry: () => update('retry'),
  };
}
