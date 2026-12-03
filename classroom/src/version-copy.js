// Titles and details of published scores. A score made by AI carries how it was made in its stored subtitle,
// e.g. "Dettato · 混音直转（优化） 指弹版（Gemini 4 Carbon加花）". The title keeps the kind of arrangement only;
// the rest is listed in the details, which the system always writes itself.
export const isPublishedPiano = version => version.sheet === 'workbench-piano';
export const isPublishedAiTab = version => version.sheet === 'workbench-tab' || isPublishedPiano(version);

function guitarSubtitle(subtitle = '') {
  const match = /^(.*?)\s*(指弹版|弹唱版)(?:（(.*?)）?)?$/.exec(subtitle.trim());
  return match && {source: match[1], kind: match[2], making: match[3] || ''};
}

export function archiveVersionTitle(song, version) {
  if (isPublishedPiano(version)) return `${song.title} · ${version.subtitle}`;
  if (isPublishedAiTab(version)) return `${song.title} · ${guitarSubtitle(version.subtitle)?.kind || 'AI 转译'}`;
  return `《${song.title}》${version.subtitle}`;
}

export function pianoDetails(subtitle = '') {
  return subtitle.includes('独奏改编') ? '右手弹旋律与和音，左手弹低音和伴奏。' : '还原录音里的钢琴，分左右手。';
}

// "Gemini 4 Carbon" is shown as "Carbon", "Claude Opus 5.5" as "Opus".
const shortModel = name => name.replace(/^(?:Claude|Gemini)\s+/, '').replace(/\s*\d+(?:\.\d+)*\s*/g, ' ').trim() || name;

// One short line, whatever the publisher typed.
export function guitarDetails(subtitle) {
  const parts = guitarSubtitle(subtitle);
  const fancy = parts?.kind === '指弹版' && parts.making.replace(/加花$/, '').trim();
  return [
    parts?.source && `主旋律：${parts.source}`,
    fancy && `加花：${fancy === '不' ? '无' : shortModel(fancy)}`,
    parts?.kind === '弹唱版' && parts.making && `伴奏：${parts.making}`,
  ].filter(Boolean).join(' · ') || '旋律保留原曲音高，加入低音、分解和弦与击勾滑泛音。';
}

export function versionDetails(version) {
  if (isPublishedPiano(version)) return pianoDetails(version.subtitle);
  if (isPublishedAiTab(version)) return guitarDetails(version.subtitle);
  return version.description || '';
}
