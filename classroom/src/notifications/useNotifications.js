import { useSyncExternalStore } from 'react';
import { notificationCenter } from './store.js';

const empty = { items: [], unread: 0 };
const idle = { getSnapshot: () => empty, subscribe: () => () => {} };

// 只对已登录（非匿名）账号返回通知；未登录时始终为空。
export function useNotifications(user) {
  const uid = user && !user.isAnonymous ? user.uid : null;
  const store = uid ? notificationCenter.forUser(uid) : idle;
  const snapshot = useSyncExternalStore(store.subscribe, store.getSnapshot, store.getSnapshot);
  return { ...snapshot, markRead: id => store.markRead?.(id), markAllRead: () => store.markAllRead?.(), dismiss: id => store.dismiss?.(id), dismissAll: () => store.dismissAll?.() };
}
