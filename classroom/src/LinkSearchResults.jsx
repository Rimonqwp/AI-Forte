import React, { useEffect, useState } from 'react';
import { CircleNotch, MusicNotes, Warning } from '@phosphor-icons/react';
import { SearchScoreCard } from './SearchScoreCard.jsx';
import { linkDestination } from './score-versions.js';
import { readPublications } from './useScoreVersions.js';
import { openWorkbench, workbenchRequest, youtubeId } from './workbench-api.js';
import { recordSearchHistory } from './search-history.js';
import { useAccount } from './account-context.js';
import './link-search.css';

// Replaces the results page, so going back does not land on the link again and bounce forward.
const replaceHash = hash => window.location.replace('#' + hash);

// A pasted public link: published scores first, then a conversion that can be reused, then a new one.
export function LinkSearchResults({link, saved, onSave, onOpen}) {
  const videoId = youtubeId(link);
  const account = useAccount();
  const uid = account?.user && !account.user.isAnonymous ? account.user.uid : null;
  const [state, setState] = useState({loading: true, error: '', found: null});
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController(), {signal} = controller;
    setState({loading: true, error: '', found: null});
    (async () => {
      let found;
      try { found = await readPublications('youtube', videoId, {signal}); }
      catch (error) { if (!signal.aborted) setState({loading: false, error: error.message, found: null}); return; }
      if (signal.aborted) return;
      if (linkDestination(found, null).kind === 'published') {
        recordSearchHistory(found.song?.title);
        setState({loading: false, error: '', found});
        return;
      }
      let reusable = null;
      try { reusable = await workbenchRequest('/source?url=' + encodeURIComponent(link), {signal}); }
      catch { /* Nothing is published either way: the workbench page opens and says what is wrong with its service. */ }
      if (signal.aborted) return;
      const next = linkDestination(found, reusable);
      replaceHash(next.kind === 'job' ? next.hash : 'workbench?url=' + encodeURIComponent(link));
    })();
    return () => controller.abort();
  }, [videoId, uid, attempt]); // eslint-disable-line react-hooks/exhaustive-deps

  const {found} = state;
  return <main className="score-search-page database-search"><div className="results-shell"><div className="results-main"><section className="results-panel glass-panel link-results" aria-labelledby="link-results-heading">
    <div className="results-heading-row"><h2 id="link-results-heading"><MusicNotes size={33}/>链接搜索：<span>{found ? <>曲库里有这首歌，已发布 <strong>{found.versions.length}</strong> 个版本</> : state.error ? '暂时没有查到结果' : '正在查找这条链接'}</span></h2></div>
    {state.loading && <p className="link-search-note" role="status"><CircleNotch size={16} className="wb-spin" aria-hidden="true"/> 正在查找已发布的乐谱和已有的转换…</p>}
    {state.error && <div className="link-search-note is-error" role="alert"><Warning size={18} aria-hidden="true"/><span>暂时无法核对曲库：{state.error}</span>
      <button type="button" className="outline-button" onClick={() => setAttempt(value => value + 1)}>重试</button>
      <button type="button" className="outline-button" onClick={() => openWorkbench(link)}>打开转谱工作台</button></div>}
    {found && <div className="results-score-grid"><SearchScoreCard song={found.song} saved={saved} onSave={onSave} onOpen={onOpen}/></div>}
  </section></div></div></main>;
}
