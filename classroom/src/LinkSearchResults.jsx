import React, { useEffect, useState } from 'react';
import { ArrowRight, CaretRight, CircleNotch, Guitar, MusicNotes, PianoKeys, Sparkle, UserCircle, Warning } from '@phosphor-icons/react';
import { SearchScoreCard } from './SearchScoreCard.jsx';
import { VersionStatus } from './ScoreVersions.jsx';
import { linkDestination, publicationMap, reviewable } from './score-versions.js';
import { readPublications, readVersions } from './useScoreVersions.js';
import { openWorkbench, workbenchRequest, youtubeId } from './workbench-api.js';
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
          const waiting = found.versioned === false ? null : reviewable((await readVersions(job, {signal})).items, publicationMap(found.versions)).length;
          if (!signal.aborted && (waiting !== 0 || active)) setPending({job, waiting, active: !!active});
        } catch { /* The published scores stand on their own while the workbench is away. */ }
        return;
      }
      let reusable = null;
      try { reusable = await source(); }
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
    {found && <div className="link-search">
      <div className="results-score-grid link-search-song"><SearchScoreCard song={found.song} saved={saved} onSave={onSave} onOpen={onOpen}/></div>
      <div className="link-search-side">
        <h3>已发布的版本<small>选一版开始练习</small></h3>
        <ul className="link-search-versions">{found.versions.map(version => {
          const Instrument = version.instrument === '钢琴' ? PianoKeys : Guitar;
          return <li key={version.id}><button type="button" onClick={() => onOpen({type: 'version', song: found.song, versionId: version.id})}>
            <span className="link-search-icon" aria-hidden="true"><Instrument size={20}/></span>
            <span className="link-search-name"><strong>{version.subtitle}</strong>
              <small>{version.instrument}<i aria-hidden="true">·</i><UserCircle size={13} aria-hidden="true"/>转换作者：{version.publisherName || version.author}</small></span>
            <VersionStatus status="published"/><CaretRight className="link-search-go" size={15} aria-hidden="true"/>
          </button></li>;
        })}</ul>
        {pending && <div className="link-search-workbench"><Sparkle size={18} weight="duotone" aria-hidden="true"/>
          <span>{[pending.waiting > 0 && `这首歌还有 ${pending.waiting} 个版本等待审核`, pending.active && '有转换正在进行'].filter(Boolean).join('，') || '工作台里有这首歌的转换结果'}</span>
          <button type="button" className="outline-button" onClick={() => { window.location.hash = 'workbench?job=' + encodeURIComponent(pending.job); }}>打开转谱工作台<ArrowRight size={14} aria-hidden="true"/></button></div>}
      </div>
    </div>}
  </section></div></div></main>;
}
