const DETAILS = {
  1: {label: '保留原版', detail: '保留原来的音符、节奏和指弹编配。'},
  2: {label: '仅节奏校正', detail: '只校正音符的起止时间，保留原来的音高。'},
  3: {label: '节奏与钢琴纠错', detail: '在 V2 基础上，再对钢琴音符做保守纠错。'},
  4: {label: '模型复核＋人工参考修正', detail: '模型复核与人工参考修正分别记录，并依据实际人声音高校准换音时间。'},
};

export function versionInfo(job) {
  const number = Number(String(job?.version ?? '').match(/^v?([1-4])$/i)?.[1]);
  if (!DETAILS[number]) return null;
  const custom = typeof job.version_label === 'string' ? job.version_label.trim() : '';
  return {number, name: `V${number}`, label: custom || DETAILS[number].label, detail: DETAILS[number].detail};
}

export function familyVersions(current, recent) {
  if (!current?.version_family || !versionInfo(current)) return [];
  const jobs = new Map();
  for (const job of [...recent, current]) {
    if (job?.id && job.version_family === current.version_family && versionInfo(job)) jobs.set(job.id, job);
  }
  return [...jobs.values()].sort((a, b) => versionInfo(a).number - versionInfo(b).number
    || (a.created_at || 0) - (b.created_at || 0));
}
