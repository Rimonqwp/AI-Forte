import assert from 'node:assert/strict';
import test from 'node:test';
import { resolveUserAvatar } from '../src/user-avatar.js';

test('resolveUserAvatar prefers explicit photoURL for Google or custom-uploaded avatars', () => {
  const google = resolveUserAvatar({
    email: 'user@gmail.com',
    photoURL: 'https://example.com/google.jpg',
    providerData: [{ providerId: 'google.com', photoURL: 'https://example.com/google.jpg' }],
  }, '/assets/');
  assert.equal(google.photo, 'https://example.com/google.jpg');

  const custom = resolveUserAvatar({
    email: '119313a@163.com',
    photoURL: 'data:image/jpeg;base64,abc',
    providerData: [{ providerId: 'password', photoURL: null }],
  }, '/assets/');
  assert.equal(custom.photo, 'data:image/jpeg;base64,abc');
  assert.equal(custom.fallbackType, 'email');
});

test('resolveUserAvatar returns email fallback for email/password login without photoURL', () => {
  const emailUser = resolveUserAvatar({
    email: '119313a@163.com',
    photoURL: null,
    providerData: [{ providerId: 'password', photoURL: null }],
  }, '/assets/');
  assert.equal(emailUser.photo, '');
  assert.equal(emailUser.fallbackType, 'email');

  const emailOnlyField = resolveUserAvatar({
    email: '119313a@163.com',
    photoURL: '',
    providerData: [],
  }, '/assets/');
  assert.equal(emailOnlyField.fallbackType, 'email');
});

test('resolveUserAvatar returns phone fallback for phone-only accounts and default otherwise', () => {
  const phoneUser = resolveUserAvatar({
    phoneNumber: '+85212345678',
    photoURL: null,
    providerData: [{ providerId: 'phone', photoURL: null }],
  }, '/assets/');
  assert.equal(phoneUser.fallbackType, 'phone');

  const googleNoPhoto = resolveUserAvatar({
    email: 'user@gmail.com',
    photoURL: null,
    providerData: [{ providerId: 'google.com', photoURL: null }],
  }, '/assets/');
  assert.equal(googleNoPhoto.fallbackType, 'default');
  assert.equal(googleNoPhoto.fallbackSrc, '/assets/avatar-musician.png');
});
