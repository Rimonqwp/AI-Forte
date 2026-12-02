export function songPracticeStats(song) {
  const real = Number.isSafeInteger(song.totalPracticeCount) && song.totalPracticeCount >= 0;
  return { total: real ? song.totalPracticeCount : null };
}

export function formatPracticeTotal(total) {
  if (total == null) return '—';
  return total >= 10000
    ? `${Number((total / 10000).toFixed(1))}万`
    : total.toLocaleString('zh-CN');
}
