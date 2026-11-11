import assert from 'node:assert/strict';
import test from 'node:test';
import { authenticateProvider, registerPasswordAccount } from '../src/account-auth-flow.js';

const used = () => Object.assign(new Error('already used'), { code: 'auth/credential-already-in-use' });
function setup(overrides = {}) {
  const calls = [];
  return { calls, options: {
    user: { uid: 'guest', isAnonymous: true },
    prepareGuest: async uid => { calls.push(`read:${uid}`); return [{ key: 'favorites', value: ['star'] }]; },
    openPopup: async guest => { calls.push(`popup:${guest?.uid}`); return { user: { uid: 'guest', isAnonymous: false } }; },
    credentialFromError: () => 'google-credential',
    signInCredential: async () => { calls.push('switch'); return { user: { uid: 'member' } }; },
    rememberMerge: (uid, records) => { calls.push(`backup:${uid}`); assert.deepEqual(records[0].value, ['star']); },
    resumeData: async user => { calls.push(`resume:${user.uid}`); }, ...overrides,
  } };
}
test('first sign-in links the guest UID without moving its records', async () => {
  const f = setup(); const result = await authenticateProvider(f.options);
  assert.equal(result.changedUid, false); assert.equal(result.user.uid, 'guest');
  assert.deepEqual(f.calls, ['read:guest', 'popup:guest', 'resume:guest']);
});
test('returning-account sign-in backs up guest records before merging', async () => {
  const f = setup({ openPopup: async () => { throw used(); } });
  const result = await authenticateProvider(f.options);
  assert.equal(result.changedUid, true);
  assert.deepEqual(f.calls, ['read:guest', 'switch', 'backup:member', 'resume:member']);
});
test('failed guest export prevents switching to an existing account', async () => {
  const offline = new Error('offline');
  const f = setup({ prepareGuest: async () => { throw offline; }, openPopup: async () => { throw used(); } });
  await assert.rejects(authenticateProvider(f.options), offline);
  assert.deepEqual(f.calls, []);
});
test('popup starts without waiting for a slow guest export', async () => {
  let popup = false;
  const f = setup({ prepareGuest: () => new Promise(() => {}), openPopup: async () => { popup = true; return { user: { uid: 'guest' } }; } });
  const result = authenticateProvider(f.options); assert.equal(popup, true); await result;
});
test('cancellation does not change identities or attempt a merge', async () => {
  const cancelled = Object.assign(new Error(), { code: 'auth/popup-closed-by-user' });
  const f = setup({ openPopup: async () => { throw cancelled; } });
  await assert.rejects(authenticateProvider(f.options), cancelled);
  assert.deepEqual(f.calls, ['read:guest']);
});
test('switching a member account never exports that member’s data', async () => {
  const f = setup({ user: { uid: 'old-member', isAnonymous: false } });
  await authenticateProvider(f.options);
  assert.deepEqual(f.calls, ['popup:undefined', 'resume:guest']);
});
test('failed merge leaves a backup for a later retry', async () => {
  const failed = new Error('merge offline');
  const f = setup({ openPopup: async () => { throw used(); }, resumeData: async () => { throw failed; } });
  await assert.rejects(authenticateProvider(f.options), failed);
  assert.deepEqual(f.calls, ['read:guest', 'switch', 'backup:member']);
});

function registrationSetup(overrides = {}) {
  const calls = [];
  const guest = { uid: 'guest', isAnonymous: true };
  return { calls, options: {
    user: guest, email: 'new@example.com', password: '  Example pass 2026!  ',
    prepareGuest: async uid => { calls.push(`flush:${uid}`); },
    link: async (user, email, password) => {
      assert.equal(user, guest);
      assert.equal(email, 'new@example.com');
      assert.equal(password, '  Example pass 2026!  ');
      calls.push(`link:${user.uid}`);
      return { user: { uid: user.uid, isAnonymous: false, emailVerified: false } };
    },
    resumeData: async user => { calls.push(`resume:${user.uid}`); },
    ...overrides,
  } };
}
test('registration flushes guest writes and upgrades the same UID without claiming email verification', async () => {
  const f = registrationSetup();
  const result = await registerPasswordAccount(f.options);
  assert.equal(result.user.uid, 'guest');
  assert.equal(result.user.emailVerified, false);
  assert.equal(result.changedUid, false);
  assert.deepEqual(f.calls, ['flush:guest', 'link:guest', 'resume:guest']);
});
test('failed guest synchronization prevents account registration', async () => {
  const pending = Object.assign(new Error(), { code: 'auth/guest-sync-pending' });
  const f = registrationSetup({ prepareGuest: async () => { throw pending; } });
  await assert.rejects(registerPasswordAccount(f.options), pending);
  assert.deepEqual(f.calls, []);
});
test('duplicate registration does not fall back to login, merge records or resume another account', async () => {
  const duplicate = Object.assign(new Error(), { code: 'auth/email-already-in-use' });
  const f = registrationSetup({ link: async () => { throw duplicate; } });
  await assert.rejects(registerPasswordAccount(f.options), duplicate);
  assert.deepEqual(f.calls, ['flush:guest']);
});
test('registration preview cannot replace or add a password to an existing member', async () => {
  const f = registrationSetup({ user: { uid: 'member', isAnonymous: false } });
  await assert.rejects(registerPasswordAccount(f.options), { code: 'auth/already-signed-in' });
  assert.deepEqual(f.calls, []);
});
test('registration waits for an anonymous identity instead of creating a separate account', async () => {
  const f = registrationSetup({ user: null });
  await assert.rejects(registerPasswordAccount(f.options), { code: 'auth/guest-sync-pending' });
  assert.deepEqual(f.calls, []);
});
test('profile synchronization failure propagates after one successful registration for account retry', async () => {
  const failed = new Error('profile offline');
  const f = registrationSetup({ resumeData: async () => { throw failed; } });
  await assert.rejects(registerPasswordAccount(f.options), failed);
  assert.deepEqual(f.calls, ['flush:guest', 'link:guest']);
});
