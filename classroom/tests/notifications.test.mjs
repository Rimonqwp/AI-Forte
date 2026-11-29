import test from 'node:test';
import assert from 'node:assert/strict';
import { createNotificationCenter, normalizeNotification, localize } from '../src/notifications/store.js';
import { notificationCatalog } from '../src/notifications/catalog.js';

const at = Date.parse('2026-11-29T00:00:00Z');
function fixture(catalog = [], current = at + 1000) {
  const data = new Map();
  const storage = { getItem: key => data.get(key) ?? null, setItem: (key, value) => data.set(key, value) };
  let now = current;
  const center = createNotificationCenter({ catalog, getStorage: () => storage, now: () => now });
  return { data, center, setNow: value => { now = value; } };
}
const entry = (id, extra = {}) => ({ id, publishedAt: at, title: { 'zh-CN': id }, ...extra });

test('every catalog entry is valid with a unique id', () => {
  const ids = notificationCatalog.map(item => item.id);
  assert.equal(new Set(ids).size, ids.length);
  for (const item of notificationCatalog) assert.ok(normalizeNotification(item), `invalid catalog entry: ${item.id}`);
});

test('rejects malformed entries and unsafe links', () => {
  assert.equal(normalizeNotification({ id: 'x', publishedAt: at }), null);
  assert.equal(normalizeNotification(entry('x', { icon: 'rocket' })), null);
  assert.equal(normalizeNotification(entry('x', { action: { type: 'link', href: 'javascript:alert(1)', label: 'Go' } })), null);
  assert.equal(normalizeNotification(entry('x', { action: { type: 'link', href: '//evil.example', label: 'Go' } })), null);
  assert.ok(normalizeNotification(entry('x', { action: { type: 'link', href: '#song?id=1', label: 'Go' } })));
});

test('catalog notifications respect publish and expiry windows', () => {
  const { center, setNow } = fixture([entry('soon', { publishedAt: at + 5000 }), entry('old', { expiresAt: at + 500 }), entry('live')]);
  assert.deepEqual(center.forUser('alice').getSnapshot().items.map(item => item.id), ['live']);
  setNow(at + 6000); center.forUser('alice').refresh();
  assert.deepEqual(center.forUser('alice').getSnapshot().items.map(item => item.id), ['soon', 'live']);
});

test('read and dismissed state is isolated per account and persisted', () => {
  const { center, data } = fixture([entry('welcome')]);
  const alice = center.forUser('alice');
  assert.equal(alice.getSnapshot().unread, 1);
  alice.markAllRead();
  assert.equal(alice.getSnapshot().unread, 0);
  assert.equal(center.forUser('bob').getSnapshot().unread, 1);
  alice.dismiss('welcome');
  assert.equal(alice.getSnapshot().items.length, 0);
  assert.match(data.get('puyadao.notifications.alice'), /welcome/);
});

test('dismissAll clears all visible notifications while preserving future scheduled ones', () => {
  const { center, data } = fixture([entry('welcome'), entry('future', { publishedAt: at + 60000 })]);
  const alice = center.forUser('alice');
  alice.push(entry('job-1', { publishedAt: at + 10 }));
  assert.deepEqual(alice.getSnapshot().items.map(item => item.id), ['job-1', 'welcome']);
  alice.dismissAll();
  assert.equal(alice.getSnapshot().items.length, 0);
  assert.equal(alice.getSnapshot().unread, 0);
  assert.match(data.get('puyadao.notifications.alice'), /job-1/);
  assert.match(data.get('puyadao.notifications.alice'), /welcome/);
  assert.equal(center.forUser('bob').getSnapshot().items.length, 1);
});

test('pushed notifications dedupe by id, sort newest first and are capped', () => {
  const { center } = fixture([entry('welcome')], at + 100000);
  const alice = center.forUser('alice');
  alice.push(entry('job-1', { publishedAt: at + 10 }));
  alice.push(entry('job-1', { publishedAt: at + 20, body: { 'zh-CN': 'updated' } }));
  const ids = alice.getSnapshot().items.map(item => item.id);
  assert.deepEqual(ids, ['job-1', 'welcome']);
  assert.equal(alice.getSnapshot().items[0].body['zh-CN'], 'updated');
  for (let i = 0; i < 70; i++) alice.push(entry(`n-${i}`, { publishedAt: at + 1000 + i }));
  assert.equal(alice.getSnapshot().items.length, 50);
  assert.equal(alice.push({ id: 'bad' }), false);
});

test('localize picks the language and falls back to Simplified Chinese', () => {
  const value = { 'zh-CN': '你好', en: 'Hi' };
  assert.equal(localize(value, 'en'), 'Hi');
  assert.equal(localize(value, 'zh-TW'), '你好');
  assert.equal(localize('学习通知', 'en', text => `t:${text}`), 't:学习通知');
});
