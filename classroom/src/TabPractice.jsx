import React, { useEffect, useState } from 'react';
import { ArrowLeft, Guitar, MusicNotes, Warning } from '@phosphor-icons/react';
import { useMotionSurface } from './Motion.jsx';
import { contentRequest } from './content-api.js';
import { TabSheet } from './TabSheet.jsx';
import { useAccount } from './account-context.js';
import { useTrackPracticeTime } from './favorites-store.js';
import './score-practice.css';
import './tab-practice.css';

const MODEL_LABEL = {'muscriptor-large': 'MuScriptor large', 'claude-opus-5-5': 'Claude Opus 5.5', rules: '规则加花'};

// Practice view for a workbench arrangement: the stored tab itself, not the demonstration notation.
export default function TabPractice({song, version, onClose, dialogRef}) {
  const motion = useMotionSurface('practice');
  const { user } = useAccount();
  useTrackPracticeTime(user?.uid, song.id);
  const [score, setScore] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    contentRequest(`/scores/${encodeURIComponent(song.id)}/${encodeURIComponent(version.id)}`)
      .then(data => { if (active) setScore(data); }).catch(failure => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [song.id, version.id]);
  useEffect(() => { dialogRef.current?.focus({preventScroll: true}); }, [dialogRef]);
  useEffect(() => { const previous = document.title; document.title = `${song.title} · 六线谱练习`; return () => { document.title = previous; }; }, [song.title]);
  return <section {...motion} className="score-practice practice-embedded tab-practice" role="region" aria-label={`${song.title}六线谱练习`} tabIndex={-1} ref={dialogRef}>
    <header className="practice-heading">
      <button className="practice-return" onClick={onClose}><ArrowLeft size={15}/>返回乐谱列表</button>
      <div className="practice-song-heading"><MusicNotes size={29} weight="duotone"/><h1>《{song.title}》</h1>
        <span className="practice-version-facts">吉他谱 · {version.key} 调</span>
        <span className="practice-arranger">歌手：{song.artist} · 编配：{version.author}</span></div>
    </header>
    <main className="tab-practice-paper">
      {error && <p className="tab-practice-error" role="alert"><Warning size={18}/>{error}</p>}
      {!score && !error && <p role="status" className="tab-practice-loading">正在加载六线谱…</p>}
      {score && <>
        <p className="tab-practice-credits"><Guitar size={16}/>转录：{MODEL_LABEL[score.transcription_model] || score.transcription_model} · 加花：{MODEL_LABEL[score.arrangement_model] || score.arrangement_model} · 自动生成，经可弹性规则检查，未经真人试弹</p>
        <TabSheet tab={score.body} title={song.title}/>
      </>}
    </main>
  </section>;
}
