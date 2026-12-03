import assert from 'node:assert/strict';
import test from 'node:test';
import { archiveVersionTitle, guitarDetails, versionDetails } from '../src/version-copy.js';

const song = {title: '至少還有你'};
const tab = (subtitle, description = '用户写的介绍') => ({sheet: 'workbench-tab', subtitle, description});

test('a guitar title names only the song and the kind of arrangement', () => {
  assert.equal(archiveVersionTitle(song, tab('Dettato · 混音直转（优化） 指弹版（Gemini 4 Carbon加花）')), '至少還有你 · 指弹版');
  assert.equal(archiveVersionTitle(song, tab('MuScriptor Large 弹唱版（轻扫弦）')), '至少還有你 · 弹唱版');
  assert.equal(archiveVersionTitle(song, tab('我自己起的名字')), '至少還有你 · AI 转译');
  assert.equal(archiveVersionTitle(song, {sheet: 'workbench-piano', subtitle: '钢琴谱（独奏改编 · 简单）'}), '至少還有你 · 钢琴谱（独奏改编 · 简单）');
  assert.equal(archiveVersionTitle(song, {sheet: 'a', subtitle: '弹唱'}), '《至少還有你》弹唱');
});

test('details are one short line about how the score was made and replace what a publisher typed', () => {
  assert.equal(versionDetails(tab('Dettato · 混音直转（优化） 指弹版（Gemini 4 Carbon加花）')), '主旋律：Dettato · 混音直转（优化） · 加花：Carbon');
  assert.equal(guitarDetails('MuScriptor Large 指弹版（Claude Opus 5.5加花）'), '主旋律：MuScriptor Large · 加花：Opus');
  assert.equal(guitarDetails('MuScriptor Large 指弹版（不加花）'), '主旋律：MuScriptor Large · 加花：无');
  assert.equal(guitarDetails('MuScriptor Large 指弹版（规则加花）'), '主旋律：MuScriptor Large · 加花：规则');
  assert.equal(guitarDetails('指弹版（AI 加花）'), '加花：AI');
  assert.equal(guitarDetails('MuScriptor Large 弹唱版（轻扫弦）'), '主旋律：MuScriptor Large · 伴奏：轻扫弦');
  for (const version of [tab('随便写'), {sheet: 'workbench-piano', subtitle: '钢琴谱（原曲钢琴）', description: '用户写的介绍'}]) {
    assert.ok(!versionDetails(version).includes('用户写的介绍'));
  }
  assert.equal(versionDetails({sheet: 'a', description: '编配说明'}), '编配说明');
});
