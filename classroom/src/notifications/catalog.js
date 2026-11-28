// 站内通知目录：在这里新增一条记录，已登录用户的铃铛就会自动显示，不需要再改头部组件。
// 字段说明与规则见同目录的 AGENTS.md。
//
// 文案可以是：
//   - 字符串：走 language.js 的 tr() 翻译表；
//   - 对象：{ 'zh-CN': '…', 'zh-TW': '…', en: '…' }，直接内联三种语言（推荐）。
//
// action.type 可选值：'scores' | 'community' | 'home' | 'check-in' | 'settings'（可带 section）| 'link'（带 href）。

export const notificationCatalog = [
  {
    id: 'welcome-2026-11',
    publishedAt: '2026-11-29T00:00:00+08:00',
    icon: 'music',
    title: {
      'zh-CN': '欢迎来到谱芽岛',
      'zh-TW': '歡迎來到譜芽島',
      en: 'Welcome to Puya Island',
    },
    body: {
      'zh-CN': '你的音乐旅程从这里开始。试试收藏一首喜欢的曲子，完成今天的第一段练习吧。',
      'zh-TW': '你的音樂旅程從這裡開始。試試收藏一首喜歡的曲子，完成今天的第一段練習吧。',
      en: 'Start your music journey here. Save a favorite score and try your first practice.',
    },
    action: {
      type: 'scores',
      label: { 'zh-CN': '发现我的第一首乐谱', 'zh-TW': '發現我的第一首樂譜', en: 'Find my first score' },
    },
  },
];
