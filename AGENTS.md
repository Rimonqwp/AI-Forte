# AI Collaboration Guidelines

This file is for AI assistants working in this repository and applies to the repository root and all subdirectories. Before making changes, read this file and any `AGENTS.md` in the target directory.

## Changes and Git commits

- After completing each independent change, including code, styles, configuration, documentation or assets, and finishing the necessary verification, you must create a Git commit automatically, without waiting for the user to remind you or confirm. Changes to several files for the same purpose may share one commit; changes with different purposes must be committed separately.
- Git commit messages must be written in Chinese and briefly describe the specific change. You may use Chinese prefixes such as "功能：", "修复：", "样式：", "重构：" and "文档：", for example "修复：搜索面板展开时背景跳动".
- Check `git status` and the relevant diffs before making changes and before committing, and stage only the changes produced by the current task. If a file already contains user changes, separate them by hunk; never include existing staged, unstaged or untracked content in your commit.
- Stage explicit file paths or individual hunks; avoid `git add .` or `git add -A`, which can pull unrelated content into a commit. Do not overwrite or revert the user's existing changes in order to commit, and do not amend, reset or force push on your own initiative.
- Create commits locally by default; run `git push` only when the user explicitly asks to push.
- After committing, check the latest commit and the working tree status, then report the commit hash, the Chinese commit message, and whether it was pushed.
- If the user explicitly asks not to commit yet, follow that request. If a commit fails because of Git identity, commit hooks or any other problem, keep the changes and explain the actual reason; never claim that a commit was made. Do not create empty commits for read-only tasks or when no files changed.

## Production copy rules (no "example / demo" labels)

- The site is intended for official launch. Do not add any user-facing notices or disclaimers such as "示例", "演示", "示意", "原型", "测试数据", "UI example", "demo" or "sample" to page copy, footers, badges, card labels, dialog footnotes, tooltips, `aria-label`s, terms of service or translation tables.
- Write all new features, interface descriptions and terms directly as a production product, without adding demo or example labels.

## Hover submenu prediction cone

- Any menu or submenu that opens or switches on hover must use the shared prediction cone implementation in `classroom/src/submenu-aim.js` (pure geometry/controller) and `classroom/src/useSubmenuAim.js` (React hook) rather than switching immediately on raw `mouseenter`/`pointerenter`.
- While a submenu is open, form a triangle from the mouse's recent previous position and the two corners of the submenu's near edge. If the current mouse position is inside the triangle, keep the current submenu open and do not switch on hovered sibling items along the path; if the mouse leaves the triangle, switch immediately; if the mouse stops inside the triangle, switch after 300 ms (`DEFAULT_HOLD_DELAY_MS`).
- Apply the prediction cone only to mouse pointer input (`pointerType === 'mouse'`). Keep keyboard navigation and touch/click interactions unchanged (use `activateImmediately` / `activateNow` to cancel pending hover timers and switch immediately).
