/**
 * Build deduplicated lists for the "My Scores" library tabs:
 * All, My Creations (owned), Saved Arrangements, and Recent Practice.
 */
export function buildMyScores({ songs = [], versions = [], arrangements = [], practiced = [] }) {
  const lookup = (songId, versionId) => {
    const song = songs.find(item => item.id === songId);
    const version = versionId && versions.find(item => item.id === versionId && item.song_id === songId);
    return song && (!versionId || version) ? { song, version, id: versionId ? `${songId}:${versionId}` : songId } : null;
  };

  const created = versions
    .filter(version => version.owned)
    .sort((a, b) => (b.created_at || 0) - (a.created_at || 0))
    .map(version => lookup(version.song_id, version.id))
    .filter(Boolean);

  const saved = arrangements.map(id => lookup(...id.split(':'))).filter(Boolean);

  const practicedList = practiced
    .map(item => ({ ...lookup(item.songId, item.versionId), viewedAt: item.viewedAt }))
    .filter(item => item.song);

  const allMap = new Map();
  for (const entry of [...created, ...saved, ...practicedList]) {
    const existing = allMap.get(entry.id);
    if (!existing) {
      allMap.set(entry.id, entry);
    } else if (entry.viewedAt && !existing.viewedAt) {
      allMap.set(entry.id, { ...existing, viewedAt: entry.viewedAt });
    }
  }

  return {
    all: [...allMap.values()],
    created,
    saved,
    practiced: practicedList,
  };
}
