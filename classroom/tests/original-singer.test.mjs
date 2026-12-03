import test from 'node:test';
import assert from 'node:assert/strict';
import { originalSinger, singerCredits } from '../src/original-singer.js';

test('only a cover has another original singer', () => {
  assert.equal(originalSinger('藍心羽', ' 菲道爾 '), '菲道爾');
  assert.equal(originalSinger('Sandy Lam', 'sandy  lam'), '');
  assert.equal(originalSinger('藍心羽', undefined), '');
});

test('a published cover credits both singers', () => {
  assert.deepEqual(singerCredits({artist: '藍心羽', source: {original_artist: '菲道爾'}}), [['演唱', '藍心羽'], ['原唱', '菲道爾']]);
  assert.deepEqual(singerCredits({artist: '林憶蓮', source: {}}), [['原唱', '林憶蓮']]);
  assert.deepEqual(singerCredits({artist: '林憶蓮'}), [['原唱', '林憶蓮']]);
});
