export const SEARCH_HISTORY_KEY = 'little-score.search-history.v1';
export const SEARCH_HISTORY_EVENT = 'classroom:search-history-change';

const MAX_HISTORY_ITEMS = 8;
const MAX_TERM_LENGTH = 120;

export const normalizeSearchTerm = value => value.normalize('NFKC').toLocaleLowerCase().replace(/\s+/g, '');

export function readSearchHistory(storage = globalThis.localStorage) {
  try {
    const saved = JSON.parse(storage?.getItem(SEARCH_HISTORY_KEY) || '[]');
    if (!Array.isArray(saved)) return [];
    const seen = new Set();
    const items = [];
    for (const raw of saved) {
      if (typeof raw !== 'string') continue;
      const term = raw.trim();
      if (!term || term.length > MAX_TERM_LENGTH) continue;
      const key = normalizeSearchTerm(term);
      if (seen.has(key)) continue;
      seen.add(key);
      items.push(term);
      if (items.length >= MAX_HISTORY_ITEMS) break;
    }
    return items;
  } catch {
    return [];
  }
}

function writeSearchHistory(items, storage = globalThis.localStorage) {
  try {
    storage?.setItem(SEARCH_HISTORY_KEY, JSON.stringify(items));
  } catch {
    // Search still works when browser storage is unavailable.
  }
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent(SEARCH_HISTORY_EVENT, { detail: items }));
  }
  return items;
}

export function recordSearchHistory(term, storage = globalThis.localStorage) {
  const next = typeof term === 'string' ? term.trim() : '';
  const current = readSearchHistory(storage);
  if (!next || next.length > MAX_TERM_LENGTH) return current;
  const key = normalizeSearchTerm(next);
  const updated = [next, ...current.filter(item => normalizeSearchTerm(item) !== key)].slice(0, MAX_HISTORY_ITEMS);
  return writeSearchHistory(updated, storage);
}

export function removeSearchHistory(term, storage = globalThis.localStorage) {
  const updated = readSearchHistory(storage).filter(item => item !== term);
  return writeSearchHistory(updated, storage);
}

export function clearSearchHistory(storage = globalThis.localStorage) {
  return writeSearchHistory([], storage);
}
