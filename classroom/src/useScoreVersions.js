import { useCallback, useEffect, useRef, useState } from 'react';
import { contentRequest } from './content-api.js';
import { workbenchRequest } from './workbench-api.js';
import { confirmedPublications, publicationsFrom } from './score-versions.js';

const publicSong = async (videoId, options) => {
  try { return await contentRequest('/songs/yt-' + encodeURIComponent(videoId), options); }
  catch (error) { if (error.status === 404) return null; throw error; }
};
export const readPublications = (platform, videoId, options = {}) => publicationsFrom(
  () => contentRequest(`/workbench/publications?platform=${platform}&video_id=${encodeURIComponent(videoId)}`, options),
  platform === 'youtube' ? () => publicSong(videoId, options) : null);
export const readVersions = (jobId, options = {}) => workbenchRequest(`/jobs/${encodeURIComponent(jobId)}/versions`, options);

// Every version of the song on show and which of them are public, read again for another account,
// after a publish and whenever `revision` says something was made.
export function useScoreVersions(jobId, uid, revision) {
  const [state, setState] = useState({job: null, source: null, items: null, published: null, error: ''});
  const latest = useRef(0);
  const load = useCallback(async signal => {
    if (!jobId) return null;
    const request = ++latest.current;
    const current = () => request === latest.current && !signal?.aborted;
    let items = null, source = null;
    try {
      const list = await readVersions(jobId, {signal});
      items = list.items;
      source = list.video_id ? {platform: list.platform, videoId: list.video_id} : null;
      const published = source ? confirmedPublications(await readPublications(source.platform, source.videoId, {signal})) : new Map();
      if (current()) setState({job: jobId, uid, source, items, published, error: ''});
      return {items, published};
    } catch (error) {
      if (current()) {
        // The list is kept while the catalogue is unreachable; nothing is claimed to be published or not.
        setState(previous => ({job: jobId, uid, source, items: items || (previous.source && previous.job === jobId ? previous.items : null), published: null, error: error.message}));
      }
      return null;
    }
  }, [jobId, uid]);
  useEffect(() => {
    if (!jobId) return undefined;
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load, jobId, revision]);
  useEffect(() => {
    const again = () => { void load(); };
    window.addEventListener('focus', again);
    return () => window.removeEventListener('focus', again);
  }, [load]);
  const active = state.items?.some(item => ['queued', 'running'].includes(item.state));
  useEffect(() => {
    if (!active) return undefined;
    const timer = setInterval(() => { void load(); }, 6000);
    return () => clearInterval(timer);
  }, [active, load]);
  // Another account's `owned` marks and credits are never shown to this one.
  const mine = state.uid === uid;
  const sameSong = state.job === jobId || state.items?.some(item => item.places.some(place => place.job_id === jobId));
  return {
    source: sameSong ? state.source : null, items: sameSong ? state.items : null,
    published: mine && sameSong ? state.published : null, error: sameSong ? state.error : '', refresh: load,
  };
}
