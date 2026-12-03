// What each score of a song is called, whether it is public, and where a pasted link should lead.
// The catalogue says what is published; the workbench says what has been made. Nothing here is remembered locally.
export const STATUS = {
  published: '已发布', unpublished: '未发布', missing: '未生成', active: '生成中', failed: '生成失败', unknown: '状态未核对',
};

// The catalogue's answer by version: {version_id: publication}. Records it cannot tie to a version are left out.
export const publicationMap = versions => new Map((versions || []).filter(item => item.version_id).map(item => [item.version_id, item]));

// A content service from before version records answers 404. Its song page still says whether anything of this
// source is public, though not which version: `versioned` is false then.
export async function publicationsFrom(records, song) {
  try { return {...await records(), versioned: true}; }
  catch (error) {
    if (error.status !== 404 || !song) throw error;
    const found = await song();
    return {song: found?.song || null, versions: found?.versions || [], versioned: false};
  }
}

// The answer by version, or an error when the catalogue has scores of this song it cannot name a version for.
export function confirmedPublications(answer) {
  if (answer.versioned === false && answer.versions.length) throw new Error('曲库里已有这首歌，暂时无法核对是哪一版。');
  return publicationMap(answer.versions);
}

// published is null while the catalogue has not answered: a made score is then neither published nor unpublished.
export function statusOf(item, published) {
  if (!item) return null;
  if (item.version_id) return !published ? 'unknown' : published.has(item.version_id) ? 'published' : 'unpublished';
  if (item.state === 'queued' || item.state === 'running') return 'active';
  return item.state === 'failed' ? 'failed' : 'missing';
}

export const samePlace = (place, wanted) => Object.keys(wanted).every(key => (place[key] ?? null) === (wanted[key] ?? null));
export const findVersion = (items, wanted) => items?.find(item => item.places.some(place => samePlace(place, wanted))) || null;

// Several versions behind one button (a model, a melody source, a kind of piano score).
export function groupStatus(items, published, wanted) {
  const members = (items || []).filter(item => item.places.some(place => samePlace(place, wanted)));
  if (!members.length) return null;
  const made = members.filter(item => item.version_id);
  if (!made.length) return {status: statusOf(members[0], published), published: 0, total: 0};
  if (!published) return {status: 'unknown', published: 0, total: made.length};
  const done = made.filter(item => published.has(item.version_id)).length;
  return {status: done ? 'published' : 'unpublished', published: done, total: made.length};
}

// Made, loadable and not public yet. Counted only once the catalogue has answered.
export const reviewable = (items, published, except = null) => !published ? []
  : (items || []).filter(item => item.version_id && item.version_id !== except && !published.has(item.version_id));

// The four cases of a pasted public link.
export function linkDestination(publications, source) {
  if (publications?.song && publications.versions.length) return {kind: 'published'};
  if (source?.done) return {kind: 'job', hash: 'workbench?job=' + encodeURIComponent(source.done)};
  if (source?.active) return {kind: 'job', hash: 'workbench?job=' + encodeURIComponent(source.active)};
  return {kind: 'new'};
}

const EVENT_FIELDS = ['step', 'string', 'fret', 'pitch', 'role', 'steps', 'source', 'tech', 'vibrato', 'strum', 'strum_order', 'strum_steps', 'manual', 'gain'];
// The score as it is published: exactly the notes on show, without fields only the review page uses.
export function publishedScore(tab) {
  if (!tab?.events) return tab;
  return {...tab, events: tab.events.map(event => Object.fromEntries(EVENT_FIELDS.filter(key => event[key] !== undefined).map(key => [key, event[key]])))};
}
