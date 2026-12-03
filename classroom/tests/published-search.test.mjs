import assert from 'node:assert/strict';
import test from 'node:test';
import { searchPublished } from '../src/published-search.js';

const catalogue = Array.from({length: 250}, (_, id) => ({id, demo: id % 2 === 0}));

test('a service that filters is read once and trusted', async () => {
  const calls = [];
  const request = async page => { calls.push(page); return {items: [{id: 1, demo: false}], total: 40, published: true}; };
  assert.deepEqual(await searchPublished(request, {limit: 30, offset: 30}), {items: [{id: 1, demo: false}], total: 40});
  assert.deepEqual(calls, [{limit: 30, offset: 30}]);
});

test('an older service is filtered here with the right total and pages', async () => {
  const request = async ({limit, offset}) => ({items: catalogue.slice(offset, offset + limit), total: catalogue.length});
  const page = await searchPublished(request, {limit: 30, offset: 120});
  assert.equal(page.total, 125);
  assert.deepEqual(page.items.map(song => song.id), [241, 243, 245, 247, 249]);
});

test('nothing published is an empty result', async () => {
  const request = async ({offset}) => ({items: offset ? [] : [{id: 'seed', demo: true}], total: 1});
  assert.deepEqual(await searchPublished(request, {limit: 30, offset: 0}), {items: [], total: 0});
});
