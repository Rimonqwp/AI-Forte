import test from 'node:test';
import assert from 'node:assert/strict';
import {
  SEARCH_HISTORY_KEY,
  clearSearchHistory,
  readSearchHistory,
  recordSearchHistory,
  removeSearchHistory,
} from '../src/search-history.js';

function createStorage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    getItem: key => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => { map.set(key, String(value)); },
  };
}

test('records, deduplicates, limits, removes, and clears search history', () => {
  const storage = createStorage();
  assert.deepEqual(readSearchHistory(storage), []);

  assert.deepEqual(recordSearchHistory('  晴天  ', storage), ['晴天']);
  assert.deepEqual(recordSearchHistory('稻香', storage), ['稻香', '晴天']);
  assert.deepEqual(recordSearchHistory('晴 天', storage), ['晴 天', '稻香']);

  for (let i = 1; i <= 10; i += 1) {
    recordSearchHistory(`歌曲 ${i}`, storage);
  }
  const items = readSearchHistory(storage);
  assert.equal(items.length, 8);
  assert.equal(items[0], '歌曲 10');

  assert.deepEqual(removeSearchHistory('歌曲 10', storage).includes('歌曲 10'), false);
  assert.deepEqual(clearSearchHistory(storage), []);
  assert.deepEqual(JSON.parse(storage.getItem(SEARCH_HISTORY_KEY)), []);
});

test('ignores empty or overly long terms', () => {
  const storage = createStorage();
  assert.deepEqual(recordSearchHistory('', storage), []);
  assert.deepEqual(recordSearchHistory('   ', storage), []);
  assert.deepEqual(recordSearchHistory('a'.repeat(121), storage), []);
});
