import { notificationCatalog } from './catalog.js';

// 通知中心：目录通知（catalog.js）+ 事件通知（notify()）合并，按账号 UID 隔离保存已读/移除状态。
export const notificationIcons = ['music', 'bell', 'heart', 'sparkle', 'guitar', 'chat', 'gift', 'info'];
export const notificationActions = ['scores', 'community', 'home', 'check-in', 'settings', 'link'];
const LIMIT = 50, MARK_LIMIT = 300, MAX_ID = 80, MAX_TEXT = 400;
const icons = new Set(notificationIcons), actions = new Set(notificationActions);
const languageCodes = ['zh-CN', 'zh-TW', 'en'];

function validText(value, required) {
  if (value == null || value === '') return !required;
  if (typeof value === 'string') return value.length <= MAX_TEXT;
  if (typeof value !== 'object' || Array.isArray(value)) return false;
  const entries = Object.entries(value);
  return entries.length > 0 && entries.every(([code, text]) => languageCodes.includes(code) && typeof text === 'string' && text.length <= MAX_TEXT)
    && (!required || typeof value['zh-CN'] === 'string');
}
function cleanText(value) {
  if (value == null || value === '') return undefined;
  return typeof value === 'string' ? value : Object.fromEntries(languageCodes.filter(code => typeof value[code] === 'string').map(code => [code, value[code]]));
}
function time(value) {
  const at = typeof value === 'number' ? value : Date.parse(value);
  return Number.isFinite(at) && at > 0 ? at : null;
}

// 返回规范化后的通知；不合法时返回 null，避免坏数据弄坏整个铃铛菜单。
export function normalizeNotification(raw, fallbackAt) {
  if (!raw || typeof raw !== 'object') return null;
  const { id, title, body, icon = 'bell', action } = raw;
  if (typeof id !== 'string' || !id || id.length > MAX_ID) return null;
  if (!validText(title, true) || !validText(body, false) || !icons.has(icon)) return null;
  const at = time(raw.publishedAt ?? raw.at) ?? fallbackAt;
  if (!at) return null;
  const expiresAt = raw.expiresAt == null ? null : time(raw.expiresAt);
  if (raw.expiresAt != null && !expiresAt) return null;
  let cleanAction;
  if (action != null) {
    if (typeof action !== 'object' || !actions.has(action.type) || !validText(action.label, true)) return null;
    if (action.type === 'link' && (typeof action.href !== 'string' || !/^(#|\/(?!\/)|https:\/\/)/.test(action.href))) return null;
    cleanAction = { type: action.type, label: cleanText(action.label) };
    if (action.type === 'link') cleanAction.href = action.href;
    if (action.type === 'settings' && typeof action.section === 'string') cleanAction.section = action.section;
  }
  return { id, at, expiresAt, icon, title: cleanText(title), body: cleanText(body), action: cleanAction };
}

// 按当前语言取文案；字符串交给 translate（tr）处理。
export function localize(value, language, translate = text => text) {
  if (value == null) return '';
  if (typeof value === 'string') return translate(value);
  return value[language] ?? value['zh-CN'] ?? Object.values(value)[0] ?? '';
}

export function createNotificationCenter({ catalog = notificationCatalog, getStorage = () => localStorage, now = () => Date.now() } = {}) {
  const definitions = catalog.map(item => normalizeNotification(item)).filter(Boolean);
  const stores = new Map();
  const keyFor = uid => `puyadao.notifications.${uid}`;
  const marks = list => [...new Set((Array.isArray(list) ? list : []).filter(id => typeof id === 'string' && id.length <= MAX_ID))].slice(-MARK_LIMIT);

  const forUser = uid => {
    if (!uid) throw new Error('notifications/missing-uid');
    if (stores.has(uid)) return stores.get(uid);
    const key = keyFor(uid), listeners = new Set();
    let state, snapshot;
    const read = () => {
      try {
        const saved = JSON.parse(getStorage().getItem(key) || '{}');
        return {
          read: marks(saved.read),
          dismissed: marks(saved.dismissed),
          items: (Array.isArray(saved.items) ? saved.items : []).map(item => normalizeNotification(item)).filter(Boolean).slice(0, LIMIT),
        };
      } catch { return { read: [], dismissed: [], items: [] }; }
    };
    const build = () => {
      const current = now(), readSet = new Set(state.read), hidden = new Set(state.dismissed), seen = new Set();
      const items = [...state.items, ...definitions]
        .filter(item => !seen.has(item.id) && seen.add(item.id))
        .filter(item => !hidden.has(item.id) && item.at <= current && (!item.expiresAt || item.expiresAt > current))
        .sort((a, b) => b.at - a.at)
        .slice(0, LIMIT)
        .map(item => ({ ...item, read: readSet.has(item.id) }));
      snapshot = { items, unread: items.filter(item => !item.read).length };
    };
    const save = () => {
      const stored = { read: state.read, dismissed: state.dismissed, items: state.items.map(({ id, at, expiresAt, icon, title, body, action }) => ({ id, at, expiresAt, icon, title, body, action })) };
      try { getStorage().setItem(key, JSON.stringify(stored)); } catch { /* 存储不可用时本次会话内仍然有效。 */ }
    };
    const publish = () => { build(); listeners.forEach(listener => listener()); };
    const change = mutate => { state = read(); mutate(state); save(); publish(); };
    state = read(); build();
    const store = {
      getSnapshot: () => snapshot,
      subscribe: listener => { listeners.add(listener); return () => listeners.delete(listener); },
      push: raw => {
        const item = normalizeNotification(raw, now());
        if (!item) return false;
        change(next => {
          next.items = [item, ...next.items.filter(existing => existing.id !== item.id)].slice(0, LIMIT);
          next.dismissed = next.dismissed.filter(id => id !== item.id);
          if (raw.renotify) next.read = next.read.filter(id => id !== item.id);
        });
        return true;
      },
      markRead: id => change(next => { next.read = marks([...next.read, id]); }),
      markAllRead: () => change(next => { next.read = marks([...next.read, ...snapshot.items.map(item => item.id)]); }),
      dismiss: id => change(next => { next.dismissed = marks([...next.dismissed, id]); next.items = next.items.filter(item => item.id !== id); }),
      dismissAll: () => change(next => {
        const current = now();
        const ids = new Set([
          ...snapshot.items.map(item => item.id),
          ...next.items.filter(item => item.at <= current && (!item.expiresAt || item.expiresAt > current)).map(item => item.id),
        ]);
        next.dismissed = marks([...next.dismissed, ...ids]);
        next.items = next.items.filter(item => !ids.has(item.id));
      }),
      refresh: () => { state = read(); publish(); },
    };
    stores.set(uid, store);
    return store;
  };
  return {
    forUser,
    refresh: key => stores.forEach((store, uid) => { if (!key || key === keyFor(uid)) store.refresh(); }),
  };
}

export const notificationCenter = createNotificationCenter();
if (typeof window !== 'undefined') window.addEventListener('storage', event => notificationCenter.refresh(event.key));

// 业务代码推送事件通知的统一入口：notify(account.user, { id, title, body, icon, action })。
// 未登录或匿名用户不接收通知，调用会直接返回 false。
export function notify(user, item) {
  if (!user?.uid || user.isAnonymous) return false;
  return notificationCenter.forUser(user.uid).push(item);
}
