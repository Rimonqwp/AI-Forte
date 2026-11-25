import assert from 'node:assert/strict';
import test from 'node:test';
import { buildMyScores } from '../src/my-scores.js';

const songs = [
  { id: 'yt-abc12345678', title: '用户自制曲目', artist: '某歌手' },
  { id: 'rice', title: '稻香', artist: '周杰伦' },
];

const versions = [
  { id: 'ws-1', song_id: 'yt-abc12345678', subtitle: 'AI 指弹版', author: '小雨', owned: true, created_at: 200 },
  { id: 'v1', song_id: 'rice', subtitle: '原版编配', author: '吉他社', owned: false, created_at: 100 },
];

test('buildMyScores puts user-created scores into created and deduplicates all', () => {
  const result = buildMyScores({
    songs,
    versions,
    arrangements: ['yt-abc12345678:ws-1', 'rice:v1'],
    practiced: [{ songId: 'rice', versionId: 'v1', viewedAt: 500 }],
  });

  assert.equal(result.created.length, 1);
  assert.equal(result.created[0].id, 'yt-abc12345678:ws-1');
  assert.equal(result.saved.length, 2);
  assert.equal(result.practiced.length, 1);
  assert.equal(result.all.length, 2);
  assert.equal(result.all[1].viewedAt, 500);
});
