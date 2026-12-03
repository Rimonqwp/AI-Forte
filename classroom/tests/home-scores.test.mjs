import assert from 'node:assert/strict';
import test from 'node:test';
import { hotSearches, hotSongs, songBadge, matchesScoreFilter, popularSongs } from '../src/home-scores.js';

test('only published songs are listed, most practised first and newest on a tie', () => {
  const songs = [
    {id: 'seed', demo: true, totalPracticeCount: 999, position: 0},
    {id: 'old', demo: false, position: 1},
    {id: 'new', demo: false, totalPracticeCount: 0, position: 3},
    {id: 'hit', demo: false, totalPracticeCount: 67, position: 2},
  ];
  assert.deepEqual(popularSongs(songs).map(song => song.id), ['hit', 'new', 'old']);
  assert.equal(songs[0].id, 'seed');
  songs[1].favoriteCount = 70;
  assert.equal(popularSongs(songs)[0].id, 'old');
});

test('filters follow the types a song really has', () => {
  const song = {instrument: '吉他', types: ['吉他谱', '钢琴谱']};
  for (const filter of ['全部', '吉他', '钢琴']) assert.ok(matchesScoreFilter(song, filter));
  for (const filter of ['五线谱', '简谱', '和弦谱', '尤克里里']) assert.ok(!matchesScoreFilter(song, filter));
});

test('trending searches need ten published songs and rank by practice plus saves', () => {
  const songs = Array.from({length: 10}, (_, index) => ({id: `s${index}`, title: `歌${index}`, demo: false, position: index}));
  songs[2].totalPracticeCount = 5;
  songs[4].totalPracticeCount = 3; songs[4].favoriteCount = 4;
  songs[7].favoriteCount = 5;
  assert.deepEqual(hotSearches(songs), ['歌4', '歌7', '歌2']);
  assert.deepEqual(hotSearches(songs.slice(0, 9)), []);
  assert.deepEqual(hotSearches([...songs.slice(0, 9), {id: 'seed', title: '预置', demo: true, totalPracticeCount: 99}]), []);
  const busy = songs.map((song, index) => ({...song, totalPracticeCount: index + 1, favoriteCount: 0}));
  assert.deepEqual(hotSearches(busy), ['歌9', '歌8', '歌7', '歌6', '歌5']);
});

test('only the songs listed as trending carry the trending tag', () => {
  const songs = Array.from({length: 10}, (_, index) => ({id: `s${index}`, title: `歌${index}`, demo: false, position: index, badge: '新上架', color: 'purple', totalPracticeCount: index}));
  const hot = hotSongs(songs);
  assert.deepEqual(hot.map(song => song.id), ['s9', 's8', 's7', 's6', 's5']);
  assert.deepEqual(songBadge(songs[9], hot), {label: '热门', color: 'coral'});
  assert.deepEqual(songBadge(songs[1], hot), {label: '新上架', color: 'purple'});
  assert.equal(songBadge({id: 'x', badge: '热门', color: 'coral'}, hot), null);
  assert.equal(songBadge({id: 'x'}, []), null);
});
