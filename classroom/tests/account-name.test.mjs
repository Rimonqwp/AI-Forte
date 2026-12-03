import assert from 'node:assert/strict';
import test from 'node:test';
import { publicAccountName, publisherLabel } from '../src/account-name.js';

test('an account is shown by its chosen name, then its provider name, never an email address', () => {
  assert.equal(publicAccountName({displayName: '小雨', providerData: [{displayName: 'Rain'}]}), '小雨');
  assert.equal(publicAccountName({displayName: null, providerData: [{displayName: null}, {displayName: ' Rain '}]}), 'Rain');
  assert.equal(publicAccountName({displayName: 'someone@example.com', email: 'someone@example.com'}), '');
  assert.equal(publicAccountName(null), '');
});

test('publishers see their own name and everyone else sees the recorded publisher', () => {
  const version = {owned: true, author: '音乐同学', publisherName: '谱友 1234abcd'};
  assert.equal(publisherLabel(version, {displayName: '小雨'}), '小雨');
  assert.equal(publisherLabel(version, {displayName: ''}), '谱友 1234abcd');
  assert.equal(publisherLabel({...version, owned: false}, {displayName: '小雨'}), '谱友 1234abcd');
  assert.equal(publisherLabel({author: '阿泽'}, null), '阿泽');
});
