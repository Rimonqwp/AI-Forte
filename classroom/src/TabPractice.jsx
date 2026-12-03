import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, ArrowsOut, Clock, FloppyDisk, GameController, Guitar, Heart, Microphone, Minus, Moon, MusicNote, MusicNotes, Pause, PianoKeys, Play, Plus, Printer, ShareNetwork, Stop, Sun, Warning } from '@phosphor-icons/react';
import { useMotionSurface } from './Motion.jsx';
import { useCloudState } from './useCloudState.js';
import { TabSheet } from './TabSheet.jsx';
import { PianoSheet, printPiano } from './PianoSheet.jsx';
import { MODE_LABEL } from './piano-abc.js';
import { PracticeMetronome, PracticeSelect } from './PracticeControls.jsx';
import { archiveVersionTitle, isPublishedPiano, tabKeys, transposePublishedTab, usePublishedTab } from './published-tab.js';
import { useAccount } from './account-context.js';
import { useTrackPracticeTime } from './favorites-store.js';
import './score-practice.css';
import './tab-practice.css';

const HANDS = {RL: '双手', R: '右手', L: '左手'};
const seconds = value => `${String(Math.floor((value || 0) / 60)).padStart(2, '0')}:${String(Math.floor((value || 0) % 60)).padStart(2, '0')}`;

// Practice view for a workbench arrangement: real six-string tab or a two-hand piano score inside the unified practice workspace.
export default function TabPractice({song, version, onClose, dialogRef}) {
  const motion = useMotionSurface('practice');
  const { user } = useAccount();
  useTrackPracticeTime(user?.uid, song.id);
  const {score, error} = usePublishedTab(song.id, version.id);
  const piano = isPublishedPiano(version);
  const notation = piano ? '双手五线谱' : '六线谱';
  const [offset, setOffset] = useState(0);
  const keys = useMemo(() => tabKeys(version.key, score?.body), [version.key, score]);
  const selectedKey = keys.find(option => option.offset === offset) || keys[0];
  const tab = useMemo(() => score && transposePublishedTab(score.body, selectedKey), [score, selectedKey]);
  const publisher = version.publisherName || version.author;
  const [openControl, setOpenControl] = useState(null);
  const [zoom, setZoom] = useState(100);
  const [dark, setDark] = useState(false);
  const [auto, setAuto] = useState(true);
  const [mode, setMode] = useState('跟弹练习');
  const [metro, setMetro] = useState(false);
  const [bpm, setBpm] = useState(96);
  const [notice, setNotice] = useState('');
  const [playback, setPlayback] = useState({playing: false, loading: false, pending: false, elapsed: 0, duration: 0, rate: 1, rangeLabel: ''});
  const [favorites, setFavorites] = useCloudState('practice-favorites', [], 'classroom.practice.saved');
  const saved = favorites.includes(`${song.id}:${version.id}`);
  const [cloudProgress, setCloudProgress] = useCloudState(`progress-${song.id}-${version.id}`, null, `classroom.practice.progress.${song.id}.${version.id}`);
  const tabControl = useRef(null);
  const metroContext = useRef(null);
  const noticeTimer = useRef(null);
  const restored = useRef(false);

  const tell = useCallback(text => {
    setNotice(text);
    clearTimeout(noticeTimer.current);
    noticeTimer.current = setTimeout(() => setNotice(''), 3500);
  }, []);

  useEffect(() => {
    const tabBpm = Math.round(score?.body?.bpm || 0);
    if (tabBpm >= 40 && tabBpm <= 180) setBpm(tabBpm);
  }, [score]);

  useEffect(() => {
    if (!score || restored.current || !cloudProgress) return;
    restored.current = true;
    if (cloudProgress.bpm >= 40 && cloudProgress.bpm <= 180) setBpm(cloudProgress.bpm);
    if (Number.isFinite(cloudProgress.elapsed) && cloudProgress.elapsed > 0) {
      requestAnimationFrame(() => {
        tabControl.current?.seekTime(cloudProgress.elapsed);
        if (cloudProgress.scrollTop) tabControl.current?.setScrollTop(cloudProgress.scrollTop);
      });
    }
  }, [score, cloudProgress]);

  useEffect(() => {
    if (!metro || !metroContext.current) return undefined;
    const ctx = metroContext.current;
    let beat = 0;
    const tick = () => {
      const osc = ctx.createOscillator(), gain = ctx.createGain();
      osc.frequency.value = beat++ % 4 === 0 ? 1200 : 850;
      gain.gain.setValueAtTime(.04, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(.001, ctx.currentTime + .05);
      osc.connect(gain); gain.connect(ctx.destination);
      osc.onended = () => { osc.disconnect(); gain.disconnect(); };
      osc.start(); osc.stop(ctx.currentTime + .05);
    };
    tick();
    const clock = setInterval(tick, 60000 / bpm);
    return () => clearInterval(clock);
  }, [metro, bpm]);

  useEffect(() => () => { clearTimeout(noticeTimer.current); metroContext.current?.close(); }, []);
  useEffect(() => { dialogRef.current?.focus({preventScroll: true}); }, [dialogRef]);
  useEffect(() => { const previous = document.title; document.title = `${song.title} · ${notation}练习`; return () => { document.title = previous; }; }, [song.title, notation]);

  const toggleMetronome = async () => {
    try {
      metroContext.current ||= new (window.AudioContext || window.webkitAudioContext)();
      await metroContext.current.resume();
      setMetro(value => !value);
    } catch {
      tell('当前浏览器无法播放节拍器音频。');
    }
  };
  const favorite = () => {
    const id = `${song.id}:${version.id}`;
    setFavorites(values => values.includes(id) ? values.filter(value => value !== id) : [...values, id]);
  };
  const handlePlaybackState = useCallback(state => setPlayback(state), []);
  const speedLabel = `${playback.rate.toFixed(playback.rate % 1 ? 2 : 1)}x`;

  return <section {...motion} className={`score-practice practice-embedded tab-practice ${dark ? 'practice-dark' : ''}`} data-theme={dark ? 'dark' : undefined} role="region" aria-label={`${song.title}${notation}练习`} tabIndex={-1} ref={dialogRef}>
    <header className="practice-heading">
      <button className="practice-return" onClick={onClose}><ArrowLeft size={15}/>返回乐谱列表</button>
      <div className="practice-song-heading">
        <MusicNotes size={29} weight="duotone"/>
        <h1>《{song.title}》</h1>
        <span className="practice-version-facts">{piano ? '钢琴谱' : '吉他谱'} · {selectedKey.key} 调</span>
        <span className="practice-arranger" title={`歌手：${song.artist} · 转译发布：${publisher}`}>
          <span className="practice-performer-credit">歌手：<strong>{song.artist}</strong></span>
          <span>转译发布：<strong>{publisher}</strong></span>
        </span>
      </div>
      <div className="practice-counts">
        <span title="练习次数" aria-live="polite"><Clock size={16}/>{version.practiceCount?.toLocaleString('zh-CN') ?? '—'} 次练习</span>
        <span aria-live="polite"><Heart size={16} weight={saved ? 'fill' : 'regular'}/>{saved ? '已收藏此版本' : '未收藏此版本'}</span>
      </div>
    </header>
    <div className="practice-toolbar">
      <PracticeSelect id="notation" label="谱式" value={notation} icon={piano ? PianoKeys : Guitar} dark={dark} openControl={openControl} setOpenControl={setOpenControl}
        options={[{value: notation, description: piano ? '左右手大谱表，支持真实钢琴音色试听' : '吉他六线指法与和弦，支持真实吉他音色试听', onSelect: () => {}}]}/>
      {piano && <PracticeSelect id="hands" label="试听" value={HANDS[playback.hands || 'RL']} icon={PianoKeys} dark={dark} openControl={openControl} setOpenControl={setOpenControl}
        options={Object.entries(HANDS).map(([hands, value]) => ({value, description: hands === 'RL' ? '左右手一起播放' : '只播放这只手，另一只手自己弹', onSelect: () => tabControl.current?.setHands(hands)}))}/>}
      {keys.length > 1 && <PracticeSelect id="key" label="转调" value={`${selectedKey.key} 调`} icon={MusicNote} dark={dark} openControl={openControl} setOpenControl={setOpenControl}
        options={keys.map(option => ({
          value: `${option.key} 调`,
          description: `${option.offset === 0 ? '谱面调 · ' : ''}${option.capo === 0 ? '不使用变调夹' : `变调夹 ${option.capo} 品`}`,
          onSelect: () => {
            if (option.offset === offset) return;
            if (playback.playing || playback.loading) tabControl.current?.togglePlayback();
            setOffset(option.offset);
          },
        }))}/>}
      <span className="practice-tool-divider"/>
      <div className="practice-zoom">
        <span>缩放</span>
        <div>
          <button aria-label="缩小谱面" disabled={zoom <= 70} onClick={() => setZoom(zoom - 10)}><Minus size={14}/></button>
          <output>{zoom}%</output>
          <button aria-label="放大谱面" disabled={zoom >= 150} onClick={() => setZoom(zoom + 10)}><Plus size={14}/></button>
        </div>
      </div>
      <button className="practice-auto" role="switch" aria-checked={auto} onClick={() => setAuto(!auto)}>
        <Play size={14} weight="fill"/>自动滚谱<span className={`practice-switch ${auto ? 'on' : ''}`}/>
      </button>
      <button className="practice-theme" aria-pressed={dark} onClick={() => setDark(!dark)}>
        {dark ? <Sun size={16}/> : <Moon size={16} weight="fill"/>}{dark ? '日间模式' : '夜间模式'}
      </button>
      <button onClick={() => { if (!piano) window.print(); else if (tab && !printPiano(tab, song.title, song.artist)) tell('浏览器拦截了打印窗口，请允许弹出窗口后重试。'); }}><Printer size={18}/>打印</button>
    </div>
    <main className="practice-paper tab-practice-paper">
      <div className="practice-paper-tools">
        <button aria-label="保存练习进度" onClick={async () => {
          const synced = await setCloudProgress({elapsed: playback.elapsed, scrollTop: tabControl.current?.getScrollTop() || 0, bpm});
          tell(synced ? '练习进度已保存到云端。' : '云端暂不可用，练习进度已保留在本机。');
        }}><FloppyDisk size={16}/></button>
        <button aria-label="切换全屏" onClick={() => {
          if (document.fullscreenElement) document.exitFullscreen?.();
          else dialogRef.current.requestFullscreen?.().catch(() => tell('当前浏览器暂不支持全屏。'));
        }}><ArrowsOut size={16}/></button>
      </div>
      <div className="practice-paper-title">
        <h2>{song.title}</h2>
        <p>{song.artist}</p>
      </div>
      <div className="practice-sheet-meta">
        <span>
          <MusicNote size={14} weight="fill"/> = {Math.round(score?.body?.bpm || bpm)}
          {tab && <> · {piano ? MODE_LABEL[tab.mode] : `变调夹 ${tab.capo} 品`} · {tab.bars} 小节</>}
        </span>
        <span>
          转译发布：{publisher}
          <br/>
          版本：{archiveVersionTitle(song, version)}
        </span>
      </div>
      {error && <p className="tab-practice-error" role="alert"><Warning size={18}/>{error}</p>}
      {!score && !error && <p role="status" className="tab-practice-loading">正在加载{notation}…</p>}
      {tab && piano && <PianoSheet score={tab} title={song.title} artist={song.artist} hideToolbar autoScroll={auto} followHighlight={mode === '跟弹练习'} zoom={zoom} controlRef={tabControl} onPlaybackState={handlePlaybackState}/>}
      {tab && !piano && <TabSheet tab={tab} title={song.title} hideToolbar autoScroll={auto} followHighlight={mode === '跟弹练习'} zoom={zoom} controlRef={tabControl} onPlaybackState={handlePlaybackState}/>}
    </main>
    <footer className="practice-player">
      <button className="practice-play" aria-label={playback.playing ? '暂停播放' : '开始播放'} disabled={!score || playback.pending} onClick={() => tabControl.current?.togglePlayback()}>
        {playback.playing ? <Pause size={24} weight="fill"/> : <Play size={24} weight="fill"/>}
      </button>
      <button className="practice-stop" aria-label="停止并回到开头" disabled={!score} onClick={() => tabControl.current?.stopAndReset()}>
        <Stop size={17} weight="fill"/>
      </button>
      <PracticeSelect id="mode" label="练习模式" value={mode} icon={GameController} dark={dark} openControl={openControl} setOpenControl={setOpenControl} side="top"
        options={['跟弹练习', '自由练习'].map((value, i) => ({value, description: ['播放时突出当前小节', '按自己的节奏自由读谱'][i], onSelect: () => setMode(value)}))}/>
      <div className="practice-timeline">
        <span>{seconds(playback.elapsed)} / {seconds(playback.duration)}</span>
        <input type="range" aria-label="播放进度" min="0" max={Math.max(1, playback.duration)} step=".1" value={Math.min(playback.elapsed, Math.max(1, playback.duration))} disabled={!score} onChange={e => tabControl.current?.seekTime(Number(e.target.value))}/>
      </div>
      <PracticeSelect id="speed" label="播放速度" value={speedLabel} dark={dark} openControl={openControl} setOpenControl={setOpenControl} side="top"
        options={[.5, .75, 1, 1.25].map(value => ({value: `${value.toFixed(value % 1 ? 2 : 1)}x`, onSelect: () => tabControl.current?.setRate(value)}))}/>
      <PracticeMetronome bpm={bpm} onChange={setBpm} enabled={metro} onToggle={toggleMetronome} dark={dark} openControl={openControl} setOpenControl={setOpenControl}/>
      <button className="practice-record" onClick={() => tell('录音评分尚未接入，当前可使用谱面和' + (piano ? '钢琴' : '尼龙弦吉他') + '音色试听。')}>
        <Microphone size={24}/><span>录音评分</span><small>NEW</small>
      </button>
      <button className="practice-favorite" aria-pressed={saved} onClick={favorite}>
        <Heart size={21} weight={saved ? 'fill' : 'regular'}/>{saved ? '已收藏' : '收藏'}
      </button>
      <button onClick={async () => {
        try {
          const link = new URL(window.location.href);
          const params = new URLSearchParams({ id: song.id });
          if (version?.id) params.set('version', version.id);
          link.hash = `song?${params.toString()}`;
          await navigator.clipboard.writeText(link.href);
          tell('乐谱链接已复制。');
        } catch {
          tell('复制未完成，请从地址栏复制歌曲链接。');
        }
      }}><ShareNetwork size={21}/>分享</button>
    </footer>
    {notice && <div className="practice-notice" role="status">{notice}</div>}
  </section>;
}
