# 站内通知系统

本目录负责头部铃铛里的「通知」。在本目录或任何需要「通知用户」的功能里工作前，先读本文件。

## 基本规则

- 只有已登录的非匿名账号才显示铃铛和通知。未登录、匿名或停留在登录/注册页时，铃铛完全隐藏。不要绕过这条规则。
- 未读数量显示在铃铛角标上，超过 9 条时显示 `9+`；没有未读时不显示角标。打开通知弹层再关闭后，当前列表自动标记为已读，也可以点「全部已读」。用户可以逐条移除通知，或点击「删除全部」清空当前通知。
- 已读、已移除状态和事件通知都按账号 UID 隔离，保存在浏览器的 `localStorage`（键名 `puyadao.notifications.<uid>`），最多保留 50 条。这里不接云端，也不要声称通知会跨设备同步。
- 通知文案按正式上线产品口径书写，禁止出现「示例」「演示」「demo」「sample」等标注（见仓库根目录 `AGENTS.md`）。
- 不要编造用户没有发生过的事件、数据或奖励。只有在真实事件发生后才推送事件通知。

## 两种通知

### 1. 公告类通知：只改 `catalog.js`

适用于面向所有已登录用户的固定内容，例如欢迎语、新功能上线、活动公告、维护提醒。

在 `notificationCatalog` 数组里加一条，铃铛会自动显示，不需要改头部组件：

```js
{
  id: 'feature-workbench-2026-12',          // 必填，唯一，≤80 字符；上线后不要修改，否则所有人会重新看到未读
  publishedAt: '2026-12-01T00:00:00+08:00', // 必填，到这个时间才显示
  expiresAt: '2026-12-31T23:59:59+08:00',   // 可选，过期后自动隐藏
  icon: 'sparkle',                          // 可选，默认 bell
  title: { 'zh-CN': '…', 'zh-TW': '…', en: '…' }, // 必填，至少要有 zh-CN
  body:  { 'zh-CN': '…', 'zh-TW': '…', en: '…' }, // 可选
  action: {                                 // 可选，通知里的按钮
    type: 'scores',
    label: { 'zh-CN': '…', 'zh-TW': '…', en: '…' },
  },
}
```

### 2. 事件类通知：调用 `notify()`

适用于由用户自己的操作或后台任务触发的通知，例如转谱完成、收藏夹有更新、账号绑定成功。

```js
import { notify } from './notifications/store.js';
import { useAccount } from './account-context.js';

const account = useAccount();
notify(account.user, {
  id: `transcribe-done-${jobId}`, // 同一 id 再次推送会覆盖原内容；加 renotify: true 会重新标为未读
  icon: 'guitar',
  title: { 'zh-CN': '转谱完成', 'zh-TW': '轉譜完成', en: 'Transcription ready' },
  body: { 'zh-CN': `《${songTitle}》的吉他谱已经生成。`, 'zh-TW': `《${songTitle}》的吉他譜已經生成。`, en: `Guitar tab for “${songTitle}” is ready.` },
  action: { type: 'link', href: `#workbench?job=${jobId}`, label: { 'zh-CN': '查看吉他谱', 'zh-TW': '查看吉他譜', en: 'Open tab' } },
});
```

- `publishedAt` 不填时使用当前时间。
- 未登录或匿名用户调用 `notify()` 会直接返回 `false`，不需要在调用方额外判断。
- 内容不合法（缺少 id/标题、未知图标、不安全链接等）时返回 `false`，不会写入。

## 字段参考

| 字段 | 说明 |
| --- | --- |
| `icon` | `music` `bell` `heart` `sparkle` `guitar` `chat` `gift` `info` |
| `action.type` | `scores` 打开乐谱库；`community` 社区问答；`home` 首页；`check-in` 每日打卡；`settings` 账号设定（可加 `section`，如 `favorites`）；`link` 跳转 `href` |
| `action.href` | 仅 `link` 使用，只允许 `#…` 站内路由、`/…` 站内路径或 `https://…` 外链（外链在新标签页打开） |
| 文案 | 推荐 `{ 'zh-CN', 'zh-TW', en }` 三语对象；也可以写纯字符串，此时会走 `language.js` 的 `tr()` 翻译表，需要同时补翻译 |

## 文件

- `catalog.js`：公告类通知目录，新增公告只改这里。
- `store.js`：通知中心（校验、合并、排序、已读/移除、UID 隔离存储）和 `notify()`。
- `useNotifications.js`：React hook，头部组件通过它读取通知。
- 头部 UI 在 `src/ClassroomHeader.jsx`，样式在 `src/classroom-header.css`。
- 测试：`node --test tests/notifications.test.mjs`。修改 `catalog.js` 后也要运行，测试会检查每条目录通知是否合法、id 是否唯一。

## 待接入的通知

在下面列出需要通知用户的事情，写清楚「什么时候触发 / 通知说什么 / 点按钮去哪里」。AI 助手处理时：公告类直接加进 `catalog.js`；事件类在对应功能触发成功的地方调用 `notify()`。接入完成后，把该项移到「已接入」并注明位置。

<!-- 在这里按格式追加，例如：
- [ ] 转谱工作台任务完成：转谱成功时通知「《歌名》的吉他谱已经生成」，按钮「查看吉他谱」跳到对应结果。
-->

### 已接入

- [x] 欢迎通知：所有已登录用户可见，按钮「发现我的第一首乐谱」打开乐谱库。位置：`catalog.js` 的 `welcome-2026-11`。
