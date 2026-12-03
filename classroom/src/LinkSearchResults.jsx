import React, { useEffect, useState } from 'react';
import { ArrowRight, CircleNotch, Link, MusicNotes, UserCircle, Warning } from '@phosphor-icons/react';
import { SearchScoreCard } from './SearchScoreCard.jsx';
import { VersionStatus } from './ScoreVersions.jsx';
import { linkDestination, publicationMap, reviewable } from './score-versions.js';
import { readPublications, readVersions } from './useScoreVersions.js';
import { openWorkbench, workbenchRequest, youtubeId } from './workbench-api.js';
import { useAccount } from './account-context.js';

// Replaces the results page, so going back does not land on the link again and bounce forward.
const replaceHash = hash => window.location.replace('#' + hash);

// A pasted public link: published scores first, then a conversion that can be reused, then a new one.
export function LinkSearchResults({link, saved, onSave, onOpen}) {
  const videoId = youtubeId(link);
  const account = useAccount();
  const uid = account?.user && !account.user.isAnonymous ? account.user.uid : null;
  const [state, setState] = useState({loading: true, error: '', found: null});
  const [pending, setPending] = useState(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController(), {signal} = controller;
    setState({loading: true, error: '', found: null});
    setPending(null);
    const source = () => workbenchRequest('/source?url=' + encodeURIComponent(link), {signal});
    (async () => {
      let found;
      try { found = await readPublications('youtube', videoId, {signal}); }
      catch (error) { if (!signal.aborted) setState({loading: false, error: error.message, found: null}); return; }
      if (signal.aborted) return;
      if (linkDestination(found, null).kind === 'published') {
        setState({loading: false, error: '', found});
        try {
          const {done, active} = await source();
          const job = done || active;
          if (!job || signal.aborted) return;
          const waiting = reviewable((await readVersions(job, {signal})).items, publicationMap(found.versions)).length;
          if (!signal.aborted && (waiting || active)) setPending({job, waiting, active: !!active});
        } catch { /* The published scores stand on their own while the workbench is away. */ }
        return;
      }
      let reusable = null;
      try { reusable = await source(); }
      catch (error) {
        // Away: the workbench page says so and offers the upload page, as it does for any link.
        if (!signal.aborted && !error.offline) { setState({loading: false, error: error.message, found: null}); return; }
      }
      if (signal.aborted) return;
      const next = linkDestination(found, reusable);
      replaceHash(next.kind === 'job' ? next.hash : 'workbench?url=' + encodeURIComponent(link));
    })();
    return () => controller.abort();
  }, [videoId, uid, attempt]); // eslint-disable-line react-hooks/exhaustive-deps

  const {found} = state;
  return <main className="score-search-page database-search"><div className="results-shell"><div className="results-main"><section className="results-panel glass-panel" aria-labelledby="link-results-heading">
    <div className="results-heading-row"><h2 id="link-results-heading"><MusicNotes size={33}/>链接搜索：<span>{found ? <>曲库里有这首歌，已发布 <strong>{found.versions.length}</strong> 个版本</> : '正在查找这条链接'}</span></h2></div>
    {state.loading && <p role="status"><CircleNotch size={16} className="wb-spin" aria-hidden="true"/> 正在查找已发布的乐谱和已有的转换…</p>}
    {state.error && <p role="alert"><Warning size={16} aria-hidden="true"/> 暂时无法核对曲库：{state.error} <button className="outline-button" onClick={() => setAttempt(value => value + 1)}>重试</button> <button className="outline-button" onClick={() => openWorkbench(link)}>打开转谱工作台</button></p>}
    {found && <div className="link-search">
      <div className="results-score-grid link-search-song"><SearchScoreCard song={found.song} saved={saved} onSave={onSave} onOpen={onOpen}/></div>
      <ul className="link-search-versions" aria-label="已发布的版本">{found.versions.map(version => <li key={version.id}>
        <button type="button" onClick={() => onOpen({type: 'version', song: found.song, versionId: version.id})}>
          <strong>{version.instrument} · {version.subtitle}</strong><VersionStatus status="published"/>
          <small><UserCircle size={13} aria-hidden="true"/> 转换作者：{version.publisherName || version.author}</small>
        </button></li>)}</ul>
      {pending && <p className="wb-existing glass-panel"><Link size={16} aria-hidden="true"/>
        <span>{[pending.waiting > 0 && `这首歌还有 ${pending.waiting} 个版本等待审核`, pending.active && '有转换正在进行'].filter(Boolean).join('，')}。</span>
        <button type="button" className="outline-button" onClick={() => { window.location.hash = 'workbench?job=' + encodeURIComponent(pending.job); }}>打开转谱工作台<ArrowRight size={14}/></button></p>}
    </div>}
  </section></div></div></main>;
}
