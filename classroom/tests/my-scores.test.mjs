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
  assert.equal(result.created[0].isCreated, true);
  assert.equal(result.created[0].published, true);
  assert.equal(result.saved.length, 2);
  assert.equal(result.practiced.length, 1);
  assert.equal(result.all.length, 2);
  assert.equal(result.all[1].viewedAt, 500);
});

test('buildMyScores groups workbench jobs by song and deduplicates published creations', () => {
  const workbenchJobs = [
    {
      id: 'job-draft-vocal',
      state: 'done',
      created_at: 1700000100,
      updated_at: 1700000200,
      published: null,
      video: { video_id: 'newVid12345', title: '晴天 - 周杰伦', suggestion: { title: '晴天', artist: '周杰伦' }, thumbnail: 'https://i.ytimg.com/vi/newVid12345/hqdefault.jpg' },
    },
    {
      id: 'job-draft-mix',
      comparison_parent: 'job-draft-vocal',
      state: 'running',
      created_at: 1700000105,
      updated_at: 1700000250,
      published: null,
      video: { video_id: 'newVid12345', title: '晴天 - 周杰伦', suggestion: { title: '晴天', artist: '周杰伦' }, thumbnail: 'https://i.ytimg.com/vi/newVid12345/hqdefault.jpg' },
    },
    {
      id: 'job-published-1',
      state: 'done',
      created_at: 1700000000,
      updated_at: 1700000050,
      published: { song_id: 'yt-abc12345678', arrangement_id: 'ws-1' },
      video: { video_id: 'abc12345678', title: '用户自制曲目' },
    },
  ];

  const result = buildMyScores({ songs, versions, arrangements: [], practiced: [], workbenchJobs });
  assert.equal(result.created.length, 2);
  const draft = result.created.find(entry => entry.id === 'workbench:newVid12345');
  assert.ok(draft);
  assert.equal(draft.song.title, '晴天');
  assert.equal(draft.song.artist, '周杰伦');
  assert.equal(draft.isCreated, true);
  assert.equal(draft.published, false);
  assert.equal(draft.workbench.jobId, 'job-draft-vocal');
  assert.equal(draft.workbench.doneCount, 1);
  assert.equal(draft.workbench.activeCount, 1);
  assert.equal(draft.workbench.totalCount, 2);

  const pub = result.created.find(entry => entry.id === 'yt-abc12345678:ws-1');
  assert.ok(pub);
  assert.equal(pub.isCreated, true);
  assert.equal(pub.published, true);
});
