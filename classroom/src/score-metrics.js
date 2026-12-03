import { useSyncExternalStore } from 'react';
import { contentRequest } from './content-api.js';

const changes = new Map();
const listeners = new Set();
const empty = {};
const subscribe = listener => { listeners.add(listener); return () => listeners.delete(listener); };
const songPath = songId => `/songs/${encodeURIComponent(songId)}`;

export function useScoreMetrics(songId) {
  return useSyncExternalStore(subscribe, () => changes.get(songId) || empty);
}

function update(songId, change) {
  changes.set(songId, change(changes.get(songId) || empty));
  listeners.forEach(listener => listener());
}

export function newPracticeEventId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, '0')).join('');
}

export async function recordPracticeOpening(songId, versionId, id = newPracticeEventId()) {
  const path = `${songPath(songId)}/versions/${encodeURIComponent(versionId)}/practice`;
  const options = {method: 'POST', body: JSON.stringify({event_id: id}), publicOnly: true, keepalive: true};
  const counts = await contentRequest(path, options).catch(error => {
    if (error.status && error.status < 500) throw error;
    return contentRequest(path, options);
  });
  update(songId, previous => ({
    ...previous,
    count: Math.max(previous.count || 0, counts.totalPracticeCount),
    versions: {...previous.versions, [versionId]: Math.max(previous.versions?.[versionId] || 0, counts.practiceCount)},
  }));
}

export function ratingPath(songId, versionId) {
  return `${songPath(songId)}/rating${versionId === undefined ? '' : `?version_id=${encodeURIComponent(versionId)}`}`;
}

export async function refreshScoreMetrics(songId, signal) {
  const initial = changes.get(songId) || empty;
  const {song, versions} = await contentRequest(songPath(songId), {signal, publicOnly: true});
  if (signal.aborted || song.totalPracticeCount == null) return;
  update(songId, previous => {
    const versionCounts = {...previous.versions};
    const ratings = {...previous.ratings};
    for (const version of versions) {
      versionCounts[version.id] = Math.max(versionCounts[version.id] || 0, version.practiceCount);
      if (initial.ratings?.[version.id] === previous.ratings?.[version.id]) {
        ratings[version.id] = {rating: version.rating, ratingCount: version.ratingCount};
      }
    }
    if (initial.ratings?.[''] === previous.ratings?.['']) {
      ratings[''] = {rating: song.rating, ratingCount: song.ratingCount};
    }
    return {count: Math.max(previous.count || 0, song.totalPracticeCount), versions: versionCounts, ratings};
  });
}

export function updateScoreRating(songId, versionId, {rating, ratingCount}) {
  update(songId, previous => ({...previous, ratings: {...previous.ratings, [versionId ?? '']: {rating, ratingCount}}}));
}

export function withScoreMetrics(metrics, song, version) {
  const record = version || song;
  const field = version ? 'practiceCount' : 'totalPracticeCount';
  const rating = metrics.ratings?.[version?.id ?? ''];
  const count = version ? metrics.versions?.[version.id] : metrics.count;
  const combined = count === undefined ? record[field] : Math.max(record[field] ?? 0, count);
  return {...record, ...rating, [field]: combined};
}
