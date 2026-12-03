import { useEffect, useState } from 'react';
import { contentRequest } from './content-api.js';

const pendingTabs = new Map();
const roots = ['C', 'C♯', 'D', 'E♭', 'E', 'F', 'F♯', 'G', 'A♭', 'A', 'B♭', 'B'];
const natural = {C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11};
const rootPattern = /^([A-G])([#♯b♭]?)/;

function readTab(path) {
  if (!pendingTabs.has(path)) {
    pendingTabs.set(path, contentRequest(path).catch(error => {
      pendingTabs.delete(path);
      throw error;
    }));
    if (pendingTabs.size > 16) pendingTabs.delete(pendingTabs.keys().next().value);
  }
  return pendingTabs.get(path);
}

export function usePublishedTab(songId, versionId) {
  const path = `/scores/${encodeURIComponent(songId)}/${encodeURIComponent(versionId)}`;
  const [result, setResult] = useState(null);
  useEffect(() => {
    let active = true;
    readTab(path).then(score => {
      if (active) setResult({path, score, error: ''});
    }).catch(error => {
      if (active) setResult({path, score: null, error: error.message});
    });
    return () => { active = false; };
  }, [path]);
  return result?.path === path ? result : {score: null, error: ''};
}

function shiftRoot(label, offset) {
  return label.replace(rootPattern, (_, letter, accidental) => {
    const adjustment = accidental ? ('#♯'.includes(accidental) ? 1 : -1) : 0;
    return roots[(natural[letter] + adjustment + offset + 24) % 12];
  });
}

export function tabKeys(key, tab) {
  const original = {key, offset: 0, capo: tab?.capo};
  // A capo moves a guitar tab to other keys; a piano score stays in its own.
  if (!tab?.events || !rootPattern.test(key)) return [original];
  // Keep the published fingerings and the highest note within the guitar's fretboard.
  const highestFret = tab.events.reduce((max, event) => Math.max(max, event.fret), 0);
  const highestCapo = Math.min(7, 24 - highestFret);
  const options = Array.from({length: highestCapo + 1}, (_, capo) => capo)
    .filter(capo => capo !== tab.capo)
    .map(capo => ({key: shiftRoot(key, capo - tab.capo), offset: capo - tab.capo, capo}));
  options.sort((a, b) => Math.abs(a.offset) - Math.abs(b.offset) || b.offset - a.offset);
  return [original, ...options];
}

export function transposePublishedTab(tab, option) {
  if (!option.offset) return tab;
  const shiftChord = chord => chord.split('/').map(part => shiftRoot(part, option.offset)).join('/');
  return {
    ...tab,
    capo: option.capo,
    chords: tab.chords.map(shiftChord),
    ...(tab.beat_chords && {beat_chords: tab.beat_chords.map(mark => ({...mark, chord: shiftChord(mark.chord)}))}),
    events: tab.events.map(event => ({...event, pitch: event.pitch + option.offset})),
  };
}

export const isPublishedPiano = version => version.sheet === 'workbench-piano';
export const isPublishedAiTab = version => version.sheet === 'workbench-tab' || isPublishedPiano(version);
export const archiveVersionTitle = (song, version) => isPublishedPiano(version) ? `${song.title} · ${version.subtitle}`
  : isPublishedAiTab(version) ? `${song.title} · ${version.subtitle || 'AI 转译'}` : `《${song.title}》${version.subtitle}`;
