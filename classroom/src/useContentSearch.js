import { useEffect, useState } from 'react';
import { contentRequest } from './content-api.js';
import { searchPublished } from './published-search.js';
import { useCatalog } from './useCatalog.js';

export function useContentSearch(term, type = '全部', sort = '综合推荐', limit = 100, enabled = true, offset = 0) {
  const {songs} = useCatalog();
  const [result, setResult] = useState({items: [], total: 0, loading: true, error: ''});
  const [attempt, retry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setResult({items: [], total: 0, loading: true, error: ''});
    if (!enabled) {setResult({items: [], total: 0, loading: false, error: ''}); return () => controller.abort();}
    const timer = setTimeout(() => {
      const request = page => contentRequest('/songs?' + new URLSearchParams({q: term, type, sort, published: true, ...page}), {signal: controller.signal});
      searchPublished(request, {limit, offset})
        .then(data => { if (!controller.signal.aborted) setResult({...data, loading: false, error: ''}); })
        .catch(error => { if (!controller.signal.aborted) setResult({items: [], total: 0, loading: false, error: error.message}); });
    }, 180);
    return () => {clearTimeout(timer); controller.abort();};
  }, [term, type, sort, limit, enabled, offset, attempt]);
  const titlesById = new Map(songs.map(song => [song.id, song.title]));
  const items = result.items.map(song => {
    const title = titlesById.get(song.id);
    return title && title !== song.title ? {...song, title} : song;
  });
  return {...result, items, retry: () => retry(value => value + 1)};
}
