import React from 'react';
import { Guitar, Heart, PianoKeys, Play } from '@phosphor-icons/react';
import { ScoreBadge } from './ScoreBadge.jsx';
import { hotSongs, songBadge } from './home-scores.js';
import { useCatalog } from './useCatalog.js';
import './search-score-card.css';
import { formatPracticeTotal, songPracticeStats } from './song-practice-stats.js';
import { remoteCoverFallback, songCover } from './song-cover.js';
import { useScoreMetrics, withScoreMetrics } from './score-metrics.js';

const assets = import.meta.env.BASE_URL + 'assets/';

export function SearchScoreCard({song,saved,onSave,onOpen}) {
  const practice=()=>onOpen({type:'practice',song});
  const badge=songBadge(song,hotSongs(useCatalog().songs));
  const Instrument=song.instrument==='钢琴'?PianoKeys:Guitar;
  const metrics=useScoreMetrics(song.id);
  const practiceStats=songPracticeStats(withScoreMetrics(metrics, song));
  return <article className="score-card results-practice-card" onClick={event=>{
    if(!event.target.closest('button,a,input,select'))practice();
  }}>
    <div className="score-paper-surface" style={{maskImage:`url(${assets}score-library/paper-texture.png),url(${assets}score-card/paper-edge-visible.png)`}}>
    <button className="score-cover" onClick={practice} aria-label={`开始练习${song.title}`}>
      <img src={songCover(song)} loading="lazy" decoding="async" onError={event=>{if(remoteCoverFallback(event))return;if(!event.currentTarget.dataset.fallback){event.currentTarget.dataset.fallback='true';event.currentTarget.src=assets+`score-library/cover-${song.id}.png`;}}} alt={`${song.title}的插画与乐谱`}/>
      <ScoreBadge badge={badge}/>
    </button>
    <div className="score-info">
      <div className="score-title"><h3>{song.title}</h3><button className={`save-button ${saved.includes(song.id)?'is-saved':''}`} aria-label={`${saved.includes(song.id)?'取消收藏':'收藏'}${song.title}`} aria-pressed={saved.includes(song.id)} onClick={()=>onSave(song.id)}><Heart size={18} weight={saved.includes(song.id)?'fill':'regular'}/></button></div>
      <p className="score-artist"><span>{song.artist}</span></p>
      <div className="score-meta"><span className={`instrument-badge ${song.instrument==='吉他'?'orange':'purple'}`}><Instrument size={14}/>{song.instrument}</span><span className="score-practice-total" title={practiceStats.total == null ? undefined : `总练习次数：${practiceStats.total.toLocaleString('zh-CN')}次`}><span className="score-practice-label">总次数</span><span className="score-practice-value"><strong>{formatPracticeTotal(practiceStats.total)}</strong><small>次</small></span></span></div>
      <div className="card-actions"><button className="outline-button" onClick={()=>onOpen({type:'preview',song})}><Play size={12}/>预览</button><button className="coral-button" onClick={practice}>开始练习</button></div>
    </div>
    </div>
  </article>;
}
