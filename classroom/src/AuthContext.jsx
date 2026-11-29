import { MotionPresence } from './Motion.jsx';
import React, { useEffect, useRef, useState } from 'react';
import { onIdTokenChanged, updateProfile } from 'firebase/auth';
import { auth, ensureVisitor, readGuestState, signInProvider, signOutAccount, resumeAccountData, saveAccountProfile, accountBindingService, signInPassword, registerPassword, resetLoginPassword, setLoginPersistence } from './firebase.js';
import { flushCloudStates } from './cloud-stores.js';
import { AuthDialog } from './AuthDialog.jsx';
import { AccountSettings } from './AccountSettings.jsx';
import './auth.css';

import { readProfileAvatar, saveProfileEdits } from './profile-editor.js';
import { loadCatalog } from './useCatalog.js';
import { AccountContext } from './account-context.js';
export { useAccount } from './account-context.js';

export function AuthProvider({ children }) {
  const [, refreshProfile] = useState(0);
  const [user, setUser] = useState(null), [ready, setReady] = useState(false);
  const [mode, setMode] = useState(() => new URLSearchParams(window.location.search).get('register') === '1' ? 'register' : 'login');
  const [opened, setOpened] = useState(() => {
    const params = new URLSearchParams(window.location.search);
    return params.get('login') === '1' || params.get('register') === '1';
  }), [busy, setBusy] = useState(false), [error, setError] = useState(null);
  const changeMode = nextMode => {
    if (busy) return;
    const next = nextMode === 'register' ? 'register' : 'login';
    setMode(next); setError(null);
    const url = new URL(window.location.href);
    url.searchParams.delete('login'); url.searchParams.delete('register');
    url.searchParams.set(next, '1');
    window.history.replaceState(window.history.state, '', url);
  };
  const closeLogin = () => {
    setOpened(false);
    const url = new URL(window.location.href);
    if (url.searchParams.has('login') || url.searchParams.has('register')) {
      url.searchParams.delete('login'); url.searchParams.delete('register');
      window.history.replaceState(window.history.state, '', url);
    }
  };
  const [settingsSection, setSettingsSection] = useState(null), settingsTrigger = useRef(null);
  const openSettings = (section = 'profile') => {
    settingsTrigger.current = document.activeElement?.closest('.dropdown-wrap')?.querySelector('.profile');
    setSettingsSection(section);
  };
  useEffect(() => onIdTokenChanged(auth, value => {
    setUser(value); setReady(!!value);
    if (!value) ensureVisitor().catch(() => setReady(true));
  }), []);

  const lastCatalogIdentity = useRef(null);
  useEffect(() => {
    const key = user ? `${user.uid}:${Boolean(user.isAnonymous)}` : '';
    if (!key) return;
    if (lastCatalogIdentity.current && lastCatalogIdentity.current !== key) void loadCatalog();
    lastCatalogIdentity.current = key;
  }, [user?.uid, user?.isAnonymous]);

  useEffect(() => {
    if (user && !user.isAnonymous) resumeAccountData(user).catch(value => { setError(value); setOpened(true); });
  }, [user?.uid, user?.isAnonymous]);

  const login = async (provider, remember = true) => {
    setBusy(true); setError(null);
    try {
      if (mode === 'register' && auth.currentUser && !auth.currentUser.isAnonymous) throw Object.assign(new Error(), { code: 'auth/already-signed-in' });
      // Queue the storage choice first and open the popup in the original click.
      const persistence = setLoginPersistence(remember);
      const signIn = signInProvider(provider, async uid => {
        if (!await flushCloudStates(uid)) throw Object.assign(new Error(), { code: 'auth/guest-sync-pending' });
        return readGuestState(uid);
      });
      const [result] = await Promise.all([signIn, persistence]);
      setUser(result.user); closeLogin();
      if (result.changedUid) window.location.reload();
    } catch (value) { setUser(auth.currentUser); setError(value); }
    finally { setBusy(false); }
  };
  const loginPassword = async (email, password, remember = true) => {
    setBusy(true); setError(null);
    try {
      await setLoginPersistence(remember);
      const result = await signInPassword(email, password, async uid => {
        if (!await flushCloudStates(uid)) throw Object.assign(new Error(), {code:'auth/guest-sync-pending'});
        return readGuestState(uid);
      });
      setUser(result.user); closeLogin();
      if (result.changedUid) window.location.reload();
    } catch (value) { setUser(auth.currentUser); setError(value); }
    finally { setBusy(false); }
  };
  const registerWithPassword = async (email, password, remember = true) => {
    setBusy(true); setError(null);
    try {
      const result = await registerPassword(email, password, async uid => {
        if (!await flushCloudStates(uid)) throw Object.assign(new Error(), { code: 'auth/guest-sync-pending' });
        await setLoginPersistence(remember);
      });
      setUser(result.user); closeLogin();
    } catch (value) { setUser(auth.currentUser); setError(value); }
    finally { setBusy(false); }
  };
  const requestPasswordReset = async email => {
    setBusy(true); setError(null);
    try { await resetLoginPassword(email); return true; }
    catch (value) { setError(value); return false; }
    finally { setBusy(false); }
  };
  const logout = async () => {
    setBusy(true); setError(null);
    try {
      await resumeAccountData(auth.currentUser);
      if (!await flushCloudStates(auth.currentUser.uid)) throw Object.assign(new Error(), { code: 'auth/guest-sync-pending' });
      setUser(await signOutAccount());
    } catch (value) { setError(value); setOpened(true); }
    finally { setBusy(false); }
  };
  const retry = async () => {
    setBusy(true); setError(null);
    try { await resumeAccountData(auth.currentUser); closeLogin(); window.location.reload(); }
    catch (value) { setError(value); }
    finally { setBusy(false); }
  };
  const bindings = accountBindingService(() => refreshProfile(value => value + 1));
  useEffect(() => {
    if (!user || user.isAnonymous) return;
    const url = new URL(window.location.href);
    if (url.searchParams.get('accountSettings') !== 'profile') return;
    url.searchParams.delete('accountSettings');
    window.history.replaceState(window.history.state, '', url);
    setSettingsSection('profile');
    bindings.refresh(user.uid).catch(() => {});
  }, [user?.uid, user?.isAnonymous]);
  const displayedUser = user ? { ...user, photoURL: readProfileAvatar(user.uid) || user.photoURL } : null;
  const saveProfile = changes => saveProfileEdits({ ...changes, uid: user.uid }, {
    currentUser: () => auth.currentUser,
    updateName: (member, displayName) => updateProfile(member, { displayName }),
    syncProfile: saveAccountProfile,
    changed: () => refreshProfile(value => value + 1),
  });
  useEffect(() => {
    const refresh = () => refreshProfile(value => value + 1);
    window.addEventListener('storage', refresh);
    return () => window.removeEventListener('storage', refresh);
  }, []);
  return <AccountContext.Provider value={{ user: displayedUser, ready, busy, login, logout, openSettings, openLogin: () => { setMode('login'); setError(null); setOpened(true); } }}>
    {ready ? <React.Fragment key={user?.uid || 'offline'}>{children}</React.Fragment> : <div className="account-bootstrap" role="status">正在打开谱芽岛…</div>}
    <MotionPresence show={!!settingsSection && !!user && !user.isAnonymous}>{settingsSection && user && !user.isAnonymous && <AccountSettings key={`settings-${user.uid}-${settingsSection}`} initialSection={settingsSection} user={displayedUser} onSaveProfile={saveProfile} bindings={bindings} returnFocus={settingsTrigger.current} onClose={() => setSettingsSection(null)}/>}</MotionPresence>
    <MotionPresence show={opened}>{opened && <AuthDialog user={user} busy={busy} error={error} initialMode={mode} onModeChange={changeMode} onPasswordRegister={registerWithPassword} onLogin={login} onPasswordLogin={loginPassword} onPasswordReset={requestPasswordReset} onRetry={retry} onClose={() => { if (!busy) closeLogin(); }}/>}</MotionPresence>
  </AccountContext.Provider>;
}
