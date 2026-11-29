import test from 'node:test';
import assert from 'node:assert/strict';
import {familyVersions, versionInfo} from '../classroom/src/workbench-versions.js';

const family = 'ni-hao-bu-hao-20261111';
const job = (version, extra = {}) => ({id: `job-${version}`, version, version_family: family, state: 'done', ...extra});

test('versions are ordered V1/V2/V3/V4 independently of recency or label', () => {
  const versions = familyVersions(job('v4'), [job('v3'), job('v1'), job('v4'), job('v2')]);
  assert.deepEqual(versions.map(item => item.id), ['job-v1', 'job-v2', 'job-v3', 'job-v4']);
});

test('switching only offers versions from the selected family', () => {
  const versions = familyVersions(job('v2'), [job('v1'), job('v3', {version_family: 'another-song'}),
    {id: 'legacy', version: 'v3'}, job('invalid')]);
  assert.deepEqual(versions.map(item => item.id), ['job-v1', 'job-v2']);
  assert.deepEqual(familyVersions({id: 'legacy'}, [job('v1')]), []);
});

test('the current job is retained when absent from recent results and replaces stale metadata', () => {
  const current = job('v2', {state: 'done', version_label: '仅修节奏'});
  assert.deepEqual(familyVersions(current, [job('v1')]).map(item => item.id), ['job-v1', 'job-v2']);
  const versions = familyVersions(current, [job('v2', {state: 'running'}), job('v1')]);
  assert.equal(versions.length, 2);
  assert.equal(versions[1], current);
});

test('metadata labels are kept and legacy jobs receive no fabricated version', () => {
  assert.equal(versionInfo(job('V1', {version_label: '原始备份'})).label, '原始备份');
  assert.equal(versionInfo(job(2)).name, 'V2');
  assert.match(versionInfo(job('v3')).detail, /V2.*钢琴/);
  assert.equal(versionInfo(job('v4')).name, 'V4');
  assert.match(versionInfo(job('v4')).label, /模型复核.*人工参考/);
  assert.match(versionInfo(job('v4')).detail, /人工参考.*人声音高.*换音/);
  for (const value of [null, {}, {version: 0}, {version: 'v5'}, {version: 'v2junk'}]) assert.equal(versionInfo(value), null);
});

test('reading version options never mutates cached jobs', () => {
  const recent = [job('v3'), job('v1')];
  const before = structuredClone(recent);
  familyVersions(job('v2'), recent);
  assert.deepEqual(recent, before);
});
