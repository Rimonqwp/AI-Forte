import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, ArrowsOut, Clock, FloppyDisk, Guitar, Heart, Microphone, MusicNote, MusicNotes, Pause, PianoKeys, Play, ShareNetwork, Stop, Warning } from '@phosphor-icons/react';
import { useMotionSurface } from './Motion.jsx';
import { useCloudState } from './useCloudState.js';
import { TabSheet } from './TabSheet.jsx';
import { PianoSheet, printPiano } from './PianoSheet.jsx';
import { MODE_LABEL } from './piano-abc.js';
import { PracticeMetronome, PracticeSelect, PracticeSettings } from './PracticeControls.jsx';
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
  const [muteAll, setMuteAll] = useState(false);
  const [instrumentVolume, setInstrumentVolume] = useState(100);
  const [instrumentMuted, setInstrumentMuted] = useState(false);
  const [metroVolume, setMetroVolume] = useState(70);
  const [metroMuted, setMetroMuted] = useState(false);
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

  const metroGainRef = useRef(0.056);
  metroGainRef.current = muteAll || metroMuted || metroVolume <= 0 ? 0 : 0.08 * (metroVolume / 100);

  useEffect(() => {
    if (!metro || !metroContext.current) return undefined;
    const ctx = metroContext.current;
    let beat = 0;
    const tick = () => {
      const peak = metroGainRef.current;
      if (peak <= 0.001) { beat++; return; }
      const osc = ctx.createOscillator(), gain = ctx.createGain();
      osc.frequency.value = beat++ % 4 === 0 ? 1200 : 850;
      gain.gain.setValueAtTime(peak, ctx.currentTime);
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
  const effectiveInstrumentVolume = muteAll || instrumentMuted ? 0 : instrumentVolume;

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
      <div className="tab-practice-zoom-body" style={zoom !== 100 ? {zoom: zoom / 100} : undefined}>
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
        {tab && piano && <PianoSheet score={tab} title={song.title} artist={song.artist} hideToolbar autoScroll={auto} followHighlight={mode === '跟弹练习'} volume={effectiveInstrumentVolume} controlRef={tabControl} onPlaybackState={handlePlaybackState}/>}
        {tab && !piano && <TabSheet tab={tab} title={song.title} hideToolbar autoScroll={auto} followHighlight={mode === '跟弹练习'} volume={effectiveInstrumentVolume} controlRef={tabControl} onPlaybackState={handlePlaybackState}/>}
      </div>
    </main>
    <footer className="practice-player">
      <button className="practice-play" aria-label={playback.playing ? '暂停播放' : '开始播放'} disabled={!score || playback.pending} onClick={() => tabControl.current?.togglePlayback()}>
        {playback.playing ? <Pause size={24} weight="fill"/> : <Play size={24} weight="fill"/>}
      </button>
      <button className="practice-stop" aria-label="停止并回到开头" disabled={!score} onClick={() => tabControl.current?.stopAndReset()}>
        <Stop size={17} weight="fill"/>
      </button>
      <PracticeSelect id="notation" label="谱式" value={notation} icon={piano ? PianoKeys : Guitar} dark={dark} openControl={openControl} setOpenControl={setOpenControl} side="top"
        options={[{value: notation, description: piano ? '左右手大谱表，支持真实钢琴音色试听' : '吉他六线指法与和弦，支持真实吉他音色试听', onSelect: () => {}}]}/>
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
      <PracticeSettings
        mode={mode}
        onModeChange={setMode}
        keys={keys}
        selectedKey={selectedKey}
        onKeyChange={option => {
          if (option.offset === offset) return;
          if (playback.playing || playback.loading) tabControl.current?.togglePlayback();
          setOffset(option.offset);
        }}
        piano={piano}
        hands={playback.hands}
        handsOptions={HANDS}
        onHandsChange={hands => tabControl.current?.setHands(hands)}
        zoom={zoom}
        onZoomChange={setZoom}
        auto={auto}
        onAutoChange={setAuto}
        dark={dark}
        onDarkChange={setDark}
        muteAll={muteAll}
        onMuteAllChange={setMuteAll}
        instrumentVolume={instrumentVolume}
        onInstrumentVolumeChange={value => { setInstrumentVolume(value); if (value > 0 && instrumentMuted) setInstrumentMuted(false); }}
        instrumentMuted={instrumentMuted}
        onInstrumentMuteToggle={() => setInstrumentMuted(value => !value)}
        metroVolume={metroVolume}
        onMetroVolumeChange={value => { setMetroVolume(value); if (value > 0 && metroMuted) setMetroMuted(false); }}
        metroMuted={metroMuted}
        onMetroMuteToggle={() => setMetroMuted(value => !value)}
        onPrint={() => { if (!piano) window.print(); else if (tab && !printPiano(tab, song.title, song.artist)) tell('浏览器拦截了打印窗口，请允许弹出窗口后重试。'); }}
        openControl={openControl}
        setOpenControl={setOpenControl}
      />
    </footer>
    {notice && <div className="practice-notice" role="status">{notice}</div>}
  </section>;
}
