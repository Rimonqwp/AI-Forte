import test from 'node:test';
import assert from 'node:assert/strict';
import { confirmedPublications, findVersion, groupStatus, linkDestination, publicationMap, publicationsFrom, publishedScore, reviewable, statusOf } from '../src/score-versions.js';

const items = [
  {label: 'A', state: 'ready', version_id: 'piano-a', places: [{job_id: 'j', mode: 'solo', level: 'easy'}, {job_id: 'k', mode: 'solo', level: 'easy'}]},
  {label: 'B', state: 'ready', version_id: 'piano-b', places: [{job_id: 'j', mode: 'solo', level: 'hard'}]},
  {label: 'C', state: 'missing', version_id: null, places: [{job_id: 'j', mode: 'original', level: 'none'}]},
  {label: 'D', state: 'running', version_id: null, places: [{job_id: 'r', variant: 'final'}]},
  {label: 'E', state: 'failed', version_id: null, places: [{job_id: 'f', variant: 'final'}]},
];
const published = publicationMap([{id: 'ws-1', version_id: 'piano-a'}, {id: 'ws-old', version_id: null}]);

test('a status comes from the catalogue, and is not claimed before it answers', () => {
  assert.deepEqual(items.map(item => statusOf(item, published)), ['published', 'unpublished', 'missing', 'active', 'failed']);
  assert.equal(statusOf(items[0], null), 'unknown');
  assert.equal(published.size, 1);
});

test('only made, unpublished, other versions are offered for review', () => {
  assert.deepEqual(reviewable(items, published).map(item => item.label), ['B']);
  assert.deepEqual(reviewable(items, published, 'piano-b'), []);
  assert.deepEqual(reviewable(items, null), []);
});

test('a version is found at every place it can be opened', () => {
  assert.equal(findVersion(items, {job_id: 'k', mode: 'solo', level: 'easy'}).label, 'A');
  assert.equal(findVersion(items, {job_id: 'k', mode: 'solo', level: 'hard'}), null);
  assert.deepEqual(groupStatus(items, published, {job_id: 'j', mode: 'solo'}), {status: 'published', published: 1, total: 2});
  assert.equal(groupStatus(items, published, {job_id: 'r'}).status, 'active');
});

test('an accompaniment style is not the tab it is based on', () => {
  const guitar = [{version_id: 'guitar-t', places: [{job_id: 'g', variant: 'final'}]}, {version_id: 'guitar-s', places: [{job_id: 'g', variant: 'final', style: 'strum'}]}];
  assert.equal(findVersion(guitar, {job_id: 'g', variant: 'final', style: null}).version_id, 'guitar-t');
  assert.equal(findVersion(guitar, {job_id: 'g', variant: 'final', style: 'strum'}).version_id, 'guitar-s');
});

test('a link goes to published scores, then a finished job, then one under way, then a new one', () => {
  const song = {id: 'yt-x'};
  assert.equal(linkDestination({song, versions: [{}]}, {done: 'd', active: 'a'}).kind, 'published');
  assert.equal(linkDestination({song: null, versions: []}, {done: 'd', active: 'a'}).hash, 'workbench?job=d');
  assert.equal(linkDestination({song, versions: []}, {done: null, active: 'a'}).hash, 'workbench?job=a');
  assert.equal(linkDestination({song: null, versions: []}, null).kind, 'new');
});

test('the published score keeps the notes and drops page-only fields', () => {
  const tab = {capo: 2, events: [{step: 0, string: 1, fret: 2, pitch: 68, gain: .9, marker: 'x'}]};
  assert.deepEqual(publishedScore(tab).events, [{step: 0, string: 1, fret: 2, pitch: 68, gain: .9}]);
});

test('a content service without version records still says whether the song is public', async () => {
  const gone = async () => { throw Object.assign(new Error('Not Found'), {status: 404}); };
  const none = await publicationsFrom(gone, async () => null);
  assert.equal(linkDestination(none, {done: 'j1'}).hash, 'workbench?job=j1');
  assert.equal(linkDestination(none, {active: 'j2'}).hash, 'workbench?job=j2');
  assert.equal(linkDestination(none, null).kind, 'new');
  assert.equal(confirmedPublications(none).size, 0);

  const some = await publicationsFrom(gone, async () => ({song: {id: 'yt-x'}, versions: [{id: 'ws-1'}]}));
  assert.equal(linkDestination(some, {done: 'j1'}).kind, 'published');
  assert.throws(() => confirmedPublications(some), /无法核对是哪一版/);

  const down = async () => { throw Object.assign(new Error('down'), {status: 503}); };
  await assert.rejects(publicationsFrom(down, async () => null), /down/);
  await assert.rejects(publicationsFrom(gone, down), /down/);
  await assert.rejects(publicationsFrom(gone, null), /Not Found/);
});
