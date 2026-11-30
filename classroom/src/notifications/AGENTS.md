# In-site Notification System

This directory powers the notifications in the header bell. Read this file before working in this directory or on any feature that needs to notify users.

## Basic rules

- Only signed-in, non-anonymous accounts see the bell and notifications. When the user is signed out, anonymous, or on the login/registration page, hide the bell entirely. Do not bypass this rule.
- The unread count appears as a badge on the bell, showing `9+` above 9; with no unread notifications, no badge is shown. Opening and then closing the notification popover marks the current list as read automatically; users can also click "全部已读" (Mark All Read). Users can remove notifications one by one or click "删除全部" (Delete All) to clear the current notifications.
- Read and removed states and event notifications are isolated per account UID and stored in the browser's `localStorage` (key `puyadao.notifications.<uid>`), keeping at most 50 entries. There is no cloud backend here; do not claim that notifications sync across devices.
- Write notification copy as a production product. Labels such as "示例", "演示", "demo" or "sample" are forbidden (see the repository root `AGENTS.md`).
- Do not invent events, data or rewards that never happened to the user. Push event notifications only after a real event occurs.

## Two kinds of notifications

### 1. Announcements: edit `catalog.js` only

Use for fixed content shown to all signed-in users, such as welcome messages, new feature launches, event announcements and maintenance notices.

Add an entry to the `notificationCatalog` array. The bell picks it up automatically; no header component changes are needed:

```js
{
  id: 'feature-workbench-2026-12',          // Required, unique, ≤80 characters; never change it after launch, or everyone sees it as unread again
  publishedAt: '2026-12-01T00:00:00+08:00', // Required; shown only from this time
  expiresAt: '2026-12-31T23:59:59+08:00',   // Optional; hidden automatically after expiry
  icon: 'sparkle',                          // Optional; defaults to bell
  title: { 'zh-CN': '…', 'zh-TW': '…', en: '…' }, // Required; must include at least zh-CN
  body:  { 'zh-CN': '…', 'zh-TW': '…', en: '…' }, // Optional
  action: {                                 // Optional; the button inside the notification
    type: 'scores',
    label: { 'zh-CN': '…', 'zh-TW': '…', en: '…' },
  },
}
```

### 2. Event notifications: call `notify()`

Use for notifications triggered by the user's own actions or background jobs, such as a finished transcription, an updated favorites folder or a successful account binding.

```js
import { notify } from './notifications/store.js';
import { useAccount } from './account-context.js';

const account = useAccount();
notify(account.user, {
  id: `transcribe-done-${jobId}`, // Pushing the same id again overwrites the content; add renotify: true to mark it unread again
  icon: 'guitar',
  title: { 'zh-CN': '转谱完成', 'zh-TW': '轉譜完成', en: 'Transcription ready' },
  body: { 'zh-CN': `《${songTitle}》的吉他谱已经生成。`, 'zh-TW': `《${songTitle}》的吉他譜已經生成。`, en: `Guitar tab for “${songTitle}” is ready.` },
  action: { type: 'link', href: `#workbench?job=${jobId}`, label: { 'zh-CN': '查看吉他谱', 'zh-TW': '查看吉他譜', en: 'Open tab' } },
});
```

- When `publishedAt` is omitted, the current time is used.
- Calling `notify()` for a signed-out or anonymous user returns `false` immediately; callers do not need an extra check.
- Invalid content (missing id/title, unknown icon, unsafe link, etc.) returns `false` and is not stored.

## Field reference

| Field | Description |
| --- | --- |
| `icon` | `music` `bell` `heart` `sparkle` `guitar` `chat` `gift` `info` |
| `action.type` | `scores` opens the score library; `community` community Q&A; `home` homepage; `check-in` daily check-in; `settings` account settings (may add `section`, e.g. `favorites`); `link` navigates to `href` |
| `action.href` | Used only by `link`; allows only `#…` in-site routes, `/…` in-site paths or `https://…` external links (external links open in a new tab) |
| Copy | A three-language `{ 'zh-CN', 'zh-TW', en }` object is recommended; a plain string also works, in which case it goes through the `tr()` translation table in `language.js`, and the translations must be added as well |

## Files

- `catalog.js`: the announcement catalog; add new announcements here only.
- `store.js`: the notification center (validation, merging, sorting, read/removed state, UID-isolated storage) and `notify()`.
- `useNotifications.js`: the React hook the header component uses to read notifications.
- The header UI lives in `src/ClassroomHeader.jsx`, with styles in `src/classroom-header.css`.
- Tests: `node --test tests/notifications.test.mjs`. Run them after changing `catalog.js` too; they check that every catalog notification is valid and that ids are unique.

## Pending notifications

List things that need to notify users below, stating clearly "when it triggers / what the notification says / where the button goes". When an AI assistant handles them: add announcements directly to `catalog.js`; for events, call `notify()` where the corresponding feature succeeds. Once wired up, move the item to "Implemented" and note its location.

<!-- Append entries here in this format, for example:
- [ ] Transcription workbench job finished: on successful transcription, notify "《Song title》的吉他谱已经生成" with a "查看吉他谱" button that opens the matching result.
-->

### Implemented

- [x] Welcome notification: visible to all signed-in users, with a "发现我的第一首乐谱" (Discover My First Score) button that opens the score library. Location: `welcome-2026-11` in `catalog.js`.
