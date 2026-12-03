/**
 * Build deduplicated lists for the "My Scores" library tabs:
 * All, My Creations (owned catalog versions + grouped local workbench songs),
 * Saved Arrangements, and Recent Practice.
 */
function toMs(timestamp) {
  if (!timestamp) return 0;
  return timestamp > 1e12 ? timestamp : timestamp * 1000;
}

function preferredWorkbenchJob(groupJobs) {
  const rank = job => (job.published ? 4 : job.state === 'done' ? 3 : job.state === 'running' ? 2 : job.state === 'queued' ? 1 : 0);
  return [...groupJobs].sort(
    (a, b) => rank(b) - rank(a) || (b.updated_at || b.created_at || 0) - (a.updated_at || a.created_at || 0),
  )[0];
}

export function groupWorkbenchJobs(workbenchJobs = []) {
  const groups = new Map();
  for (const job of workbenchJobs) {
    if (!job?.id) continue;
    const key = job.video?.video_id || job.comparison_parent || job.id;
    const list = groups.get(key);
    if (list) list.push(job);
    else groups.set(key, [job]);
  }
  return [...groups.entries()].map(([key, groupJobs]) => {
    const preferred = preferredWorkbenchJob(groupJobs);
    const publishedJob = groupJobs.find(job => job.published?.song_id) || null;
    const doneCount = groupJobs.filter(job => job.state === 'done').length;
    const activeCount = groupJobs.filter(job => job.state === 'running' || job.state === 'queued').length;
    const latestAt = Math.max(...groupJobs.map(job => toMs(job.updated_at || job.created_at || 0)));
    return {
      key,
      preferred,
      published: publishedJob?.published || null,
      doneCount,
      activeCount,
      totalCount: groupJobs.length,
      latestAt,
    };
  });
}

export function buildMyScores({ songs = [], versions = [], arrangements = [], practiced = [], workbenchJobs = [] }) {
  const lookup = (songId, versionId) => {
    const song = songs.find(item => item.id === songId);
    const version = versionId && versions.find(item => item.id === versionId && item.song_id === songId);
    return song && (!versionId || version) ? { song, version, id: versionId ? `${songId}:${versionId}` : songId } : null;
  };

  const catalogCreated = versions
    .filter(version => version.owned)
    .sort((a, b) => (b.created_at || 0) - (a.created_at || 0))
    .map(version => {
      const base = lookup(version.song_id, version.id);
      return base ? { ...base, isCreated: true, published: true, updatedAt: toMs(version.created_at) } : null;
    })
    .filter(Boolean);

  const ownedSongIds = new Set(catalogCreated.map(entry => entry.song.id));
  const ownedEntryIds = new Set(catalogCreated.map(entry => entry.id));

  const workbenchCreated = [];
  for (const group of groupWorkbenchJobs(workbenchJobs)) {
    const { key, preferred, published, doneCount, activeCount, totalCount, latestAt } = group;
    const videoId = preferred.video?.video_id || '';
    const pubKey = published?.song_id && published?.arrangement_id ? `${published.song_id}:${published.arrangement_id}` : null;
    if ((pubKey && ownedEntryIds.has(pubKey)) || (published?.song_id && ownedSongIds.has(published.song_id)) || (videoId && ownedSongIds.has(`${preferred.video?.source === 'upload' ? 'up' : 'yt'}-${videoId}`))) {
      continue;
    }
    const matchedCatalog = published?.song_id ? lookup(published.song_id, published.arrangement_id) : null;
    if (matchedCatalog) {
      workbenchCreated.push({ ...matchedCatalog, isCreated: true, published: true, updatedAt: latestAt });
      continue;
    }
    workbenchCreated.push({
      id: `workbench:${key}`,
      song: {
        id: `workbench-${key}`,
        title: preferred.video?.suggestion?.title || preferred.video?.title || '未命名乐谱',
        artist: preferred.video?.suggestion?.artist || (preferred.video?.source === 'upload' ? preferred.video?.channel || '' : ''),
        // An uploaded song's cover lives in the job folder; the library falls back to it there.
        cover: preferred.video?.source === 'upload' ? '' : preferred.video?.thumbnail || '',
      },
      version: null,
      isCreated: true,
      // The catalogue does not have it (any more), whatever this machine remembers of a publish.
      published: false,
      updatedAt: latestAt,
      workbench: {
        jobId: preferred.id,
        videoId,
        doneCount,
        activeCount,
        totalCount,
        state: activeCount > 0 ? 'running' : doneCount > 0 ? 'done' : preferred.state,
      },
    });
  }

  const created = [...catalogCreated, ...workbenchCreated].sort((a, b) => (b.updatedAt || 0) - (a.updatedAt || 0));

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
