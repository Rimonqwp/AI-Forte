import { lockPageScroll, restoreOverlayFocus } from './overlay-lifecycle.js';
import { MotionPresence, MotionSwap, useMotionPresence, useMotionSurface } from './Motion.jsx';
import { loadCatalog, useCatalog } from './useCatalog.js';
import { useAccount } from './account-context.js';
import { publisherLabel } from './account-name.js';
import { PublisherAvatar } from './PublisherAvatar.jsx';
import { isNewlyPublished } from './home-scores.js';
import { recordScoreVisit } from './score-history.js';
import { useTrackScorePreview } from './recent-preview-stats.js';
import { useCloudState } from './useCloudState.js';
import { formatPracticeTotal, songPracticeStats } from './song-practice-stats.js';
import React, { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ArrowLeft, ChatCircle, Check, CheckCircle, CheckSquare, FileText, Fire, GraduationCap, Guitar, Heart, Lightbulb, Microphone, MusicNote, MusicNotes, Pause, PianoKeys, Plant, Play, Rows, SpeakerHigh, Sparkle, SquaresFour, Star, Target, Warning, X, YoutubeLogo } from '@phosphor-icons/react';
import { App } from './App.jsx';
import { PageLayout, RouteFallbackHeader } from './PageLayout.jsx';
import { DatabaseSearchPage } from './DatabaseSearchPage.jsx';
import './song-detail.css';
import { CustomSelect } from './CustomSelect.jsx';
import { singerCredits } from './original-singer.js';
import './singer-versions.css';
import SongDiscussions from './SongDiscussions.jsx';
import { youtubeId } from './workbench-api.js';
import { isRemoteCover, remoteCoverFallback } from './song-cover.js';
import { PublishedTabPreview, VersionKeys } from './PublishedTabPreview.jsx';
import { archiveVersionTitle, isPublishedAiTab, isPublishedPiano, versionDetails } from './published-tab.js';
import { ScoreRatingControl } from './ScoreRatingControl.jsx';
import { newPracticeEventId, recordPracticeOpening, refreshScoreMetrics, useScoreMetrics, withScoreMetrics } from './score-metrics.js';
import './tab-practice.css';
const ScorePractice = lazy(()=>import('./ScorePractice.jsx'));
const TabPractice = lazy(()=>import('./TabPractice.jsx'));
const Workbench = lazy(()=>import('./Workbench.jsx'));
const TranscribePage = lazy(()=>import('./TranscribePage.jsx'));
const LegalPage = lazy(()=>import('./LegalPage.jsx'));
const AdminConsole = lazy(()=>import('./AdminConsole.jsx'));

const assets = import.meta.env.BASE_URL + 'assets/';
const detailAssets = assets + 'song-detail/';

const originalVersionOrder = ['piano-easy','guitar-sing','ukulele-easy','guitar-finger','piano-lyric','guitar-beginner','uke-melody','fingerstyle-full'];
const versionRank = version => {const index=originalVersionOrder.indexOf(version.id);return index<0?originalVersionOrder.length:index;};
const defaultFilters = {singer:'all',instrument:'全部乐器',level:'难度',type:'谱子类型',key:'调性'};
// Performer identity is separate from the community arranger. Cover data is illustrative.
const demoPerformances = [
  {id:'original',kind:'原唱',singer:null},
  {id:'cover-xia',kind:'翻唱',singer:'小夏',demo:true},
  {id:'cover-chen',kind:'翻唱',singer:'阿辰',demo:true},
];


function Rating({level}) {
  return <span className="detail-rating" aria-label={`难度 ${level} 星`}>{Array.from({length:5},(_,i)=><Star key={i} size={15} weight={i<level?'fill':'regular'} className={i<level?'filled':''}/>)}</span>;
}
function Instrument({name,...props}) { return name==='钢琴'?<PianoKeys {...props}/>:<Guitar {...props}/>; }

function SupportedInstruments({versions}) {
  const instruments=[...new Set(versions.map(version=>version.instrument))];
  const iconsOnly=instruments.length>3;
  return <div className="detail-supported-instruments" role="group" aria-label="支持乐器">
    <span className="detail-instruments-label">支持乐器：</span>
    {instruments.map(name=><span key={name} className="detail-instrument" title={name} aria-label={name}>
      <Instrument name={name} size={16} aria-hidden="true"/>{!iconsOnly&&<span>{name}</span>}
    </span>)}
  </div>;
}

const OFFICIAL_AI_TAG = '官方 AI 乐谱';
const AI_PUBLISHER_TAG = '转换作者';
const AI_PUBLISHER_DESCRIPTION = '由该用户试听、审核并首次发布这一版';
const versionBadgeStyles = {
  '官方 AI 乐谱': {tone:'teal', Icon:Sparkle},
  '官方推荐': {tone:'sage', Icon:CheckSquare},
  '热门': {tone:'coral', Icon:Fire},
  '新上架': {tone:'teal', Icon:Sparkle},
  '进阶精选': {tone:'lilac', Icon:Target},
  '精选': {tone:'sand', Icon:Star},
  '新手友好': {tone:'leaf', Icon:Plant},
  '轻松练习': {tone:'blue', Icon:MusicNote},
};
function VersionBadge({label}) {
  if (!label) return null;
  const {tone,Icon}=versionBadgeStyles[label]||versionBadgeStyles['精选'];
  return <span className={`detail-version-badge ${tone}`}><Icon size={14} aria-hidden="true"/>{label}</span>;
}


function parseSongHash(value) {
  if (!value || !value.startsWith('#song?')) return null;
  const params = new URLSearchParams(value.split('?')[1] || '');
  const id = params.get('id');
  if (!id) return null;
  return { id, versionId: params.get('version') || undefined };
}

function buildSongHash(id, versionId) {
  const params = new URLSearchParams({ id });
  if (versionId) params.set('version', versionId);
  return `#song?${params.toString()}`;
}

// Keep the dialog on the page that launched it, including across a reload.
function currentSongOverlay() {
  const overlay = window.history.state?.songOverlay;
  if (!overlay) return null;
  const parsed = parseSongHash(window.location.hash);
  if (parsed && parsed.id === overlay.id) return overlay;
  return overlay.backgroundHash === window.location.hash ? overlay : null;
}

function writeSongOverlay(overlay, backgroundHash, push = false) {
  const state = {...window.history.state};
  if (overlay) {
    state.songOverlay = {...overlay, backgroundHash};
    if (overlay.versionId && !overlay.practiceEventId) state.songOverlay.practiceEventId = newPracticeEventId();
  } else {
    delete state.songOverlay;
  }
  const url = new URL(window.location.href);
  url.hash = overlay ? buildSongHash(overlay.id, overlay.versionId) : backgroundHash;
  if (push) window.history.pushState(state, '', url);
  else window.history.replaceState(state, '', url);
  return state.songOverlay || null;
}

export function ClassroomApp() {
  const catalog = useCatalog();
  const songCatalog = catalog.songs;
  const initialSong = parseSongHash(window.location.hash);
  const initialBackground = initialSong ? (window.history.state?.songOverlay?.backgroundHash || '') : window.location.hash;
  const [hash,setHash]=useState(initialBackground);
  const [overlayId,setOverlayId]=useState(() => initialSong || currentSongOverlay());
  const [toast,setToast]=useState(null);
  const toastTimer=useRef(null);
  const lastNonSongHash=useRef(initialBackground);

  const closeOverlay = useCallback(() => {
    const active = currentSongOverlay();
    if (active?.canGoBack) {
      window.history.back();
    } else {
      writeSongOverlay(null, active?.backgroundHash ?? lastNonSongHash.current);
      setOverlayId(null);
    }
  }, []);

  const changeVersion = useCallback(versionId => {
    const overlay = currentSongOverlay();
    if (overlay) {
      setOverlayId(writeSongOverlay({
        ...overlay,
        versionId: versionId || undefined,
        practiceEventId: undefined,
      }, overlay.backgroundHash));
    }
  }, []);

  const showToastMessage=useCallback((message,tone='info')=>{
    if(!message)return;
    setToast({message,tone});
    clearTimeout(toastTimer.current);
    toastTimer.current=setTimeout(()=>setToast(null),3000);
  },[]);

  const returnFromUnavailableWorkbench=useCallback((fromHash,link,message)=>{
    if(window.location.hash!==fromHash)return;
    const url=new URL(window.location.href);
    url.hash=link ? 'transcribe?url='+encodeURIComponent(link) : 'transcribe';
    writeSongOverlay(null, url.hash);
    lastNonSongHash.current=url.hash;
    setHash(url.hash);
    setOverlayId(null);
    showToastMessage(message,'error');
  },[showToastMessage]);

  useEffect(()=>{
    const update = () => {
      const next = window.location.hash;
      const song = parseSongHash(next);
      if (song) {
        const stateOverlay = window.history.state?.songOverlay;
        const background = stateOverlay?.backgroundHash ?? lastNonSongHash.current;
        const canGoBack = stateOverlay ? Boolean(stateOverlay.canGoBack) : true;
        setOverlayId(writeSongOverlay({...song, canGoBack}, background));
        setHash(background);
      } else {
        lastNonSongHash.current = next;
        setHash(next);
        setOverlayId(currentSongOverlay());
      }
    };
    const open = event => {
      if (!event.detail?.id) return;
      const existing = currentSongOverlay();
      const background = existing ? existing.backgroundHash : lastNonSongHash.current;
      const overlay = {id: event.detail.id, versionId: event.detail.versionId, canGoBack: existing ? Boolean(existing.canGoBack) : true};
      setOverlayId(writeSongOverlay(overlay, background, !existing));
    };
    const directSong = parseSongHash(window.location.hash);
    if (directSong) {
      const existing = window.history.state?.songOverlay;
      setOverlayId(writeSongOverlay({...directSong, canGoBack: Boolean(existing?.canGoBack)}, lastNonSongHash.current));
    }
    const showToast=event=>showToastMessage(event.detail?.message,event.detail?.tone||'info');
    window.addEventListener('hashchange',update);
    window.addEventListener('popstate',update);
    window.addEventListener('classroom:open-song',open);
    window.addEventListener('classroom:toast',showToast);
    return()=>{
      window.removeEventListener('hashchange',update);
      window.removeEventListener('popstate',update);
      window.removeEventListener('classroom:open-song',open);
      window.removeEventListener('classroom:toast',showToast);
      clearTimeout(toastTimer.current);
    };
  },[showToastMessage]);

  const retriedOverlayId = useRef('');
  const overlaySong = overlayId ? songCatalog.find(song=>song.id===overlayId.id) || null : null;
  useEffect(()=>{
    if(!overlayId){ retriedOverlayId.current=''; return; }
    if(catalog.loading || catalog.error) return;
    if(overlaySong){ retriedOverlayId.current=''; return; }
    const key=`${overlayId.id}:${overlayId.versionId||''}`;
    if(retriedOverlayId.current!==key){
      retriedOverlayId.current=key;
      void loadCatalog();
      return;
    }
    retriedOverlayId.current='';
    writeSongOverlay(null, lastNonSongHash.current);
    setOverlayId(null);
    setToast({message:'歌曲不存在或已下架。',tone:'warning'});
    clearTimeout(toastTimer.current);
    toastTimer.current=setTimeout(()=>setToast(null),3000);
  },[overlayId,catalog.loading,catalog.error,overlaySong]);

  const isWorkbench=hash.startsWith('#workbench');
  const isTranscribe=hash.startsWith('#transcribe');
  const isAdmin=hash==='#admin'||hash.startsWith('#admin?');
  const isLegal=['#terms','#privacy','#copyright','#community-rules'].some(prefix=>hash===prefix||hash.startsWith(prefix+'?'));
  const routeKey = isWorkbench ? 'workbench' : isTranscribe ? 'transcribe' : isAdmin ? 'admin' : isLegal ? 'legal' : hash.startsWith('#scores') ? 'scores' : 'home';
  const returnLabel = routeKey === 'admin' ? '返回控制台' : routeKey === 'workbench' ? '返回工作台' : routeKey === 'home' ? '返回首页' : '返回搜索结果';
  const overlayVisible = Boolean(overlayId && overlaySong);
  const overlayPresence = useMotionPresence(overlayVisible);
  let content;
  const fallback = children => <><RouteFallbackHeader/>{children}</>;
  // The local workbench stays available when the catalogue cannot load.
  if (isWorkbench) content=<Suspense fallback={fallback(<div className="account-bootstrap" role="status">正在打开转谱工作台…</div>)}><Workbench key={hash} hash={hash} onUnavailable={returnFromUnavailableWorkbench}/></Suspense>;
  else if (isTranscribe) content=<Suspense fallback={fallback(<div className="account-bootstrap" role="status">正在打开 AI 识谱…</div>)}><TranscribePage key={hash} initialLink={new URLSearchParams(hash.slice('#transcribe'.length)).get('url') || ''}/></Suspense>;
  else if (isAdmin) content=<Suspense fallback={fallback(<div className="account-bootstrap" role="status">正在打开管理员控制台…</div>)}><AdminConsole/></Suspense>;
  else if (isLegal) content=<Suspense fallback={fallback(<div className="account-bootstrap" role="status">正在打开用户条款…</div>)}><LegalPage hash={hash}/></Suspense>;
  else if (catalog.loading) content=fallback(<div className="account-bootstrap" role="status">正在加载曲库…</div>);
  else if (catalog.error) content=fallback(<div className="account-bootstrap" role="alert">{catalog.error}<button onClick={catalog.retry}>重试</button></div>);
  else if (!songCatalog.length) content=fallback(<p role="status">曲库暂时没有乐谱。</p>);
  else content=hash.startsWith('#scores')?<DatabaseSearchPage hash={hash}/>:<App managedRoute/>;
  return <PageLayout headerInert={overlayPresence.present}>
    <MotionSwap motionKey={routeKey} motionOrder={routeKey === 'home' ? 0 : routeKey === 'scores' ? 1 : 2} preset="route" onReady={()=>window.scrollTo({top:0,behavior:'instant'})}>
      <div className="classroom-route" inert={overlayPresence.present?true:undefined}>{content}</div>
    </MotionSwap>
    <MotionPresence show={overlayVisible}>{overlayVisible&&<SongDetail key={overlayId.id} song={overlaySong} selectedId={overlayId.versionId} practiceEventId={overlayId.practiceEventId} onVersionChange={changeVersion} returnLabel={returnLabel} onClose={closeOverlay}/>}</MotionPresence>
    {createPortal(<MotionPresence show={!!toast} preset="toast">{toast&&<div className={`toast toast--${toast.tone||'info'}`} role={toast.tone==='error'||toast.tone==='warning'?'alert':'status'}>{toast.tone==='error'||toast.tone==='warning'?<Warning size={20} weight="duotone"/>:<CheckCircle size={20} weight="duotone"/>}{toast.message}</div>}</MotionPresence>, document.body)}
  </PageLayout>;
}

function SongDetail({song: catalogSong,onClose,selectedId,practiceEventId,onVersionChange,returnLabel='返回搜索结果'}) {
  const motion = useMotionSurface('dialog');
  const catalog = useCatalog();
  const metrics = useScoreMetrics(catalogSong.id);
  const song = withScoreMetrics(metrics, catalogSong);
  const versions = catalog.versions.filter(version => version.song_id === song.id).map(version => withScoreMetrics(metrics, song, version));
  const practiceStats=songPracticeStats(song);
  const [filters,setFilters]=useState(defaultFilters);
  const [sort,setSort]=useState('最热推荐');
  const [viewMode,setViewMode]=useState(()=>{
    try{return localStorage.getItem('classroom.detail.versionView')==='list'?'list':'card';}
    catch{return 'card';}
  });
  const chooseViewMode=next=>{
    setViewMode(next);
    try{localStorage.setItem('classroom.detail.versionView',next);}catch{}
  };
  const [practiceSaved,setPracticeSaved]=useCloudState('practice-favorites',[],'classroom.practice.saved');
  const saved=practiceSaved.filter(id=>id.startsWith(`${song.id}:`)).map(id=>id.slice(song.id.length+1));
  const setSaved=change=>setPracticeSaved(values=>{const current=values.filter(id=>id.startsWith(`${song.id}:`)).map(id=>id.slice(song.id.length+1));return [...values.filter(id=>!id.startsWith(`${song.id}:`)),...change(current).map(id=>`${song.id}:${id}`)];});
  const [songFavorites,setSongFavorites]=useCloudState('favorites',[]);
  const songSaved=songFavorites.includes(song.id);
  const setSongSaved=next=>setSongFavorites(values=>(typeof next==='function'?next(values.includes(song.id)):next)?[...new Set([...values,song.id])]:values.filter(id=>id!==song.id));
  const [section,setSection]=useState('versions');
  const [discussionCount,setDiscussionCount]=useState(0);
  const selected = versions.find(version => version.id === selectedId);
  const activeVersionId = selected?.id;
  const activeOpening = useRef(null);
  const practicePresence = useMotionPresence(!!selected);
  const { user } = useAccount();
  useTrackScorePreview(user?.uid, song.id, !selected);
  useEffect(() => {
    const controller = new AbortController();
    // The catalogue remains visible while refreshing shared numbers for this song.
    void refreshScoreMetrics(song.id, controller.signal).catch(() => {});
    return () => controller.abort();
  }, [song.id]);
  useEffect(()=>{ if(user?.uid) recordScoreVisit(user.uid, 'recent', song.id); },[user?.uid,song.id]);
  useEffect(()=>{ if(user?.uid && selected) recordScoreVisit(user.uid, 'practiced', song.id, selected.id); },[user?.uid,song.id,selected?.id]);
  useEffect(() => {
    const versionId = selected?.id;
    if (!versionId) { activeOpening.current = null; return; }
    if (!practiceEventId || activeOpening.current === practiceEventId) return;
    activeOpening.current = practiceEventId;
    void recordPracticeOpening(song.id, versionId, practiceEventId).catch(() => {
      window.dispatchEvent(new CustomEvent('classroom:toast', {detail: {message: '暂时未能同步这次练习次数。', tone: 'warning'}}));
    });
  }, [song.id, selected?.id, practiceEventId]);
  const [tempo,setTempo]=useState(80);
  const [videoOpen,setVideoOpen]=useState(false);
  const [playing,setPlaying]=useState(false);
  const [toast,setToast]=useState('');
  const overlayDialog=useRef(null);
  const dialog=useRef(null),audio=useRef(null),nodes=useRef([]),timer=useRef(null),toastTimer=useRef(null);
  const stop=()=>{nodes.current.forEach(node=>{try{node.stop();}catch{}});nodes.current=[];clearTimeout(timer.current);setPlaying(false);};
  const notify=text=>{setToast(text);clearTimeout(toastTimer.current);toastTimer.current=setTimeout(()=>setToast(''),3200);};
  const close=()=>{stop();onVersionChange(null);};
  const back=()=>{onClose();};
  useEffect(()=>{const previousTitle=document.title;document.title=`${song.title} · 玩家编配版本 · 谱芽岛`;return()=>{document.title=previousTitle;};},[song.title]);
  useEffect(()=>()=>{nodes.current.forEach(node=>{try{node.stop();}catch{}});clearTimeout(timer.current);clearTimeout(toastTimer.current);audio.current?.close();},[]);
  useEffect(()=>lockPageScroll(),[]);
  useEffect(()=>{if(activeVersionId)return;const previous=document.activeElement, closingRoot=overlayDialog.current;overlayDialog.current?.focus({preventScroll:true});const handle=event=>{if(event.key==='Escape'){event.preventDefault();onClose();}if(event.key==='Tab'){const controls=[...overlayDialog.current.querySelectorAll('button,input,select,a[href],summary')].filter(el=>!el.disabled&&el.getClientRects().length);const first=controls[0],last=controls.at(-1);if(event.shiftKey&&(document.activeElement===first||document.activeElement===overlayDialog.current)){event.preventDefault();last?.focus();}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}}};document.addEventListener('keydown',handle);return()=>{document.removeEventListener('keydown',handle);restoreOverlayFocus(previous,closingRoot);};},[activeVersionId,onClose]);
  useEffect(()=>{if(!practicePresence.present)return;const previous=document.activeElement, closingRoot=dialog.current;dialog.current?.focus();const escape=event=>{if(event.key==='Escape')close();if(event.key==='Tab'){const controls=[...(overlayDialog.current?.querySelectorAll('button,input,select')||[])].filter(el=>!el.disabled&&el.getClientRects().length);const first=controls[0],last=controls.at(-1);if(event.shiftKey&&(document.activeElement===first||document.activeElement===dialog.current)){event.preventDefault();last?.focus();}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}}};document.addEventListener('keydown',escape);return()=>{document.removeEventListener('keydown',escape);restoreOverlayFocus(previous,closingRoot);};},[practicePresence.present]);
  const play=async()=>{if(playing){stop();return;}audio.current ||= new (window.AudioContext||window.webkitAudioContext)();await audio.current.resume();const start=audio.current.currentTime+.05,beat=60/tempo;[60,64,67,72,67,64,62,60].forEach((note,i)=>{const osc=audio.current.createOscillator(),gain=audio.current.createGain();osc.type=selected?.instrument==='钢琴'?'sine':'triangle';osc.frequency.value=440*Math.pow(2,(note-69)/12);gain.gain.setValueAtTime(0,start+i*beat);gain.gain.linearRampToValueAtTime(.12,start+i*beat+.015);gain.gain.exponentialRampToValueAtTime(.001,start+(i+.95)*beat);osc.connect(gain);gain.connect(audio.current.destination);osc.start(start+i*beat);osc.stop(start+(i+1)*beat);nodes.current.push(osc);});setPlaying(true);timer.current=setTimeout(()=>setPlaying(false),beat*8000);notify('正在播放练习音色。');};
  const change=(key,value)=>setFilters(previous=>({...previous,[key]:value}));
  const performances=demoPerformances.map(performance=>({...performance,kind:performance.id==='original'&&singerCredits(song).length>1?'翻唱':performance.kind,singer:performance.singer||song.artist,count:versions.filter(version=>version.performanceId===performance.id).length})).filter(performance=>performance.count>0);
  const performanceLabel=version=>{const performance=performances.find(item=>item.id===version.performanceId);return `${performance.kind} · ${performance.singer}`;};
  const visible=versions.filter(version=>(filters.singer==='all'||version.performanceId===filters.singer)&&(filters.instrument==='全部乐器'||version.instrument===filters.instrument)&&(filters.level==='难度'||version.level===Number(filters.level))&&(filters.type==='谱子类型'||version.type===filters.type)&&(filters.key==='调性'||version.key===filters.key));
  visible.sort((a,b)=>sort==='最新发布'?b.created_at.localeCompare(a.created_at):sort==='评分最高'?(b.rating||0)-(a.rating||0)||(b.ratingCount||0)-(a.ratingCount||0)||versionRank(a)-versionRank(b):sort==='最适合新手'?a.level-b.level:(b.practiceCount||0)-(a.practiceCount||0)||versionRank(a)-versionRank(b));
  const sectionItems=[{id:'info',label:'歌曲信息',Icon:MusicNotes},{id:'versions',label:'选择乐谱版本',Icon:GraduationCap},{id:'comments',label:'相关讨论',count:discussionCount,Icon:ChatCircle}];
  const chooseSection=id=>{setSection(id);overlayDialog.current?.querySelector(`#${id==='info'?'detail-song-info':`detail-${id}`}`)?.scrollIntoView({behavior:'smooth',block:'start'});};
  const sectionNav=<div className="detail-side-nav" role="navigation" aria-label="歌曲详情导航">{sectionItems.map(({id,label,Icon,count})=><button key={id} className={section===id?'active':''} aria-current={section===id?'location':undefined} onClick={()=>chooseSection(id)}><Icon size={22}/><span>{label}</span>{count!==undefined&&<small>（{count}）</small>}</button>)}</div>;
  const baseTags = song.tags?.length ? song.tags : ['流行','抒情','弹唱'];
  const displayTags = baseTags.filter(tag => tag !== OFFICIAL_AI_TAG);
  const versionKeys = [...new Set(versions.map(version => version.key))];
  const ytSourceUrl = song.source && song.source.platform !== 'upload'
    ? (song.source.source_url || (song.source.video_id ? `https://www.youtube.com/watch?v=${song.source.video_id}` : ''))
    : '';
  const videoId = song.source?.platform === 'upload' ? null
    : youtubeId(ytSourceUrl) || (/^[\w-]{11}$/.test(song.source?.video_id || '') ? song.source.video_id : null);
  const versionBadgeLabel = version => (isPublishedAiTab(version) && (!version.badge || version.badge === '新上架') ? OFFICIAL_AI_TAG
    : version.badge === '新上架' && !isNewlyPublished(version.created_at) ? '' : version.badge);
  const openVersion = version => {stop();setVideoOpen(false);onVersionChange(version.id);};
  return <div {...motion} className="song-detail-mode detail-overlay" onMouseDown={event=>{if(event.target===event.currentTarget)onClose();}}>
    <div className={'detail-overlay-frame'+(practicePresence.present?' has-practice':'')} role="dialog" aria-modal="true" aria-label={`${song.title} · 选择乐谱版本`} tabIndex={-1} ref={overlayDialog}><div className="detail-overlay-header">{!practicePresence.present&&<><button className="detail-back" onClick={back}><ArrowLeft size={16}/>{returnLabel}</button>{sectionNav}</>}<button className="detail-overlay-close" aria-label="关闭版本选择" onClick={onClose}><X size={21}/></button></div>
    <main data-motion="page" data-motion-state={practicePresence.present?'exit':'enter'} className="song-detail-page" hidden={practicePresence.present}>
      <div className="detail-main"><section className="detail-summary" id="detail-song-info" aria-label="歌曲信息">
        <div className="detail-cover detail-media">
          {videoOpen && <iframe className="detail-video" title={`《${song.title}》 · YouTube`}
            src={`https://www.youtube.com/embed/${videoId}?autoplay=1&playsinline=1`}
            allow="autoplay; encrypted-media; fullscreen; picture-in-picture" allowFullScreen
            referrerPolicy="strict-origin-when-cross-origin"/>}
          <button type="button" className={videoOpen ? 'detail-video-close' : 'detail-cover'}
            onClick={videoId ? () => setVideoOpen(open => !open) : play}
            aria-label={videoId ? (videoOpen ? '关闭影片' : '播放 YouTube 原曲') : `试听${song.title}`}>
            {videoOpen ? <X size={15}/> : <>
              <img src={isRemoteCover(song.cover)?song.cover:song.cover?detailAssets+song.cover:assets+`score-library/cover-${song.id}.png`} onError={event=>{if(remoteCoverFallback(event))return;if(!event.currentTarget.dataset.fallback){event.currentTarget.dataset.fallback='true';event.currentTarget.src=assets+`score-${song.id}.png`;}}} alt={`${song.title}歌曲封面`}/>
              <span>{playing ? <Pause size={20} weight="fill"/> : <Play size={20} weight="fill"/>}</span>
            </>}
          </button>
        </div>
        <div className="detail-song-copy">
          <h2>《{song.title}》</h2>
          <p className="detail-credits">
            {singerCredits(song).map(([role, name], index) => <span key={role}>{index === 0 && <FileText size={14}/>}{role}：{name}</span>)}
            {song.source ? <>
              {song.source.lyricist && <span>作词：{song.source.lyricist}</span>}
              {song.source.composer && <span>作曲：{song.source.composer}</span>}
              {ytSourceUrl ? <a className="detail-source-url" href={ytSourceUrl} target="_blank" rel="noreferrer" aria-label="在 YouTube 打开原曲（新标签页）"><YoutubeLogo size={16} weight="fill"/>在 YouTube 打开原曲</a>
                : <span>来源：{song.source.platform === 'upload' ? '上传的音频' : song.source.channel || 'YouTube'}</span>}
            </> : <span>词曲：{song.artist}</span>}
            {song.date && <span>发行：{song.date}</span>}
          </p>
          {!!displayTags.length && <div className="detail-song-tags">{displayTags.map(tag => <span key={tag}>{tag}</span>)}</div>}
          <p className="detail-song-facts"><span><MusicNotes size={17}/>原调：{song.key.replace(/\s*大调$/, '')} 调</span><span>难度：<Rating level={song.level}/></span></p>
          <SupportedInstruments versions={versions}/>
          <div className="detail-song-stats">
            <span aria-live="polite" title={practiceStats.total?.toLocaleString('zh-CN')}><Fire size={18} weight="fill"/>{formatPracticeTotal(practiceStats.total)}次练习</span>
            <button onClick={()=>setSongSaved(!songSaved)} aria-pressed={songSaved} aria-label={`${songSaved ? '取消收藏' : '收藏'}${song.title}`}><Heart size={20} weight={songSaved?'fill':'regular'}/>{songSaved?'已收藏':'收藏歌曲'}</button>
            <ScoreRatingControl songId={song.id} rating={song.rating} ratingCount={song.ratingCount}/>
          </div>
        </div>
        <aside className="detail-advice"><h3><Lightbulb size={24}/>选择建议 <small>· 不同版本适合不同的练习目标</small></h3><div className="detail-advice-cards">{[{Icon:Plant,title:'新手推荐',tone:'green',tips:['和弦简单、易上手','适合零基础入门']},{Icon:Microphone,title:'适合弹唱',tone:'pink',tips:['边弹边唱、氛围感强','适合自弹自唱练习']},{Icon:Target,title:'进阶提升',tone:'purple',tips:['指弹 / 独奏版本','提升演奏技巧与表现力']}].map(({Icon,title,tone,tips})=><div className={tone} key={title}><h4><Icon size={21}/>{title}</h4>{tips.map(tip=><p key={tip}><Check size={17}/>{tip}</p>)}</div>)}</div></aside>
      </section>
      <section id="detail-versions" className="detail-versions" aria-labelledby="detail-version-heading"><div className="detail-version-heading"><h2 id="detail-version-heading"><MusicNotes size={27}/>乐谱版本 <span aria-live="polite">（共 {visible.length} 个）</span></h2><div className="detail-view-switch" role="group" aria-label="乐谱版本展示方式"><button type="button" className={viewMode==='card'?'active':''} aria-pressed={viewMode==='card'} onClick={()=>chooseViewMode('card')} title="卡片展示"><SquaresFour size={15} weight={viewMode==='card'?'fill':'regular'}/><span>卡片</span></button><button type="button" className={viewMode==='list'?'active':''} aria-pressed={viewMode==='list'} onClick={()=>chooseViewMode('list')} title="列表展示"><Rows size={15} weight={viewMode==='list'?'fill':'regular'}/><span>列表</span></button></div></div>
        <div className="detail-singer-filter" role="group" aria-label="演唱歌手版本">
          <strong><Microphone size={17}/>歌手版本：</strong>
          <div className="detail-singer-options">
            <button type="button" aria-pressed={filters.singer==='all'} onClick={()=>change('singer','all')}>全部歌手 <small>{versions.length}</small></button>
            {performances.map(performance=><button type="button" key={performance.id} aria-pressed={filters.singer===performance.id} onClick={()=>change('singer',performance.id)}><span className="detail-singer-kind">{performance.kind}</span>{performance.singer}<small>{performance.count}</small></button>)}
          </div>
        </div>
        <div className="detail-version-toolbar"><strong>筛选：</strong><div className="detail-version-filters">{[{name:'instrument',options:['全部乐器','钢琴','吉他','尤克里里']},{name:'level',options:['难度','1','2','3','4','5']},{name:'type',options:['谱子类型','五线谱','和弦谱','简谱','吉他谱']},{name:'key',options:['调性',...versionKeys]}].map(({name,options})=><CustomSelect key={name} label={{instrument:'版本乐器',level:'版本难度',type:'谱子类型',key:'谱面调性'}[name]} value={filters[name]} onChange={value=>change(name,value)} options={options.map(option=>({value:option,label:name==='level'&&option!=='难度'?`${option} 星`:name==='key'&&option!=='调性'?`${option} 调`:option}))}/>)}</div><span className="detail-toolbar-divider"/><div className="detail-version-sort"><strong>排序：</strong><div className="detail-sort-options">{['最热推荐','最新发布','评分最高','最适合新手'].map(value=><button key={value} className={sort===value?'active':''} aria-pressed={sort===value} onClick={()=>setSort(value)}>{value==='最热推荐'&&<Fire size={16} weight="fill"/>}{value}</button>)}</div></div></div>
        {viewMode==='list'?(
          <div className="detail-version-list" role="table" aria-label="乐谱版本列表">
            <div className="detail-list-head" role="row">
              <span role="columnheader">乐谱版本</span>
              <span role="columnheader">乐器 · 谱型</span>
              <span role="columnheader">调性</span>
              <span role="columnheader">难度</span>
              <span role="columnheader">练习</span>
              <span role="columnheader">评分</span>
              <span role="columnheader">收录</span>
              <span role="columnheader" className="detail-list-actions-head">操作</span>
            </div>
            {visible.map(version=>{
              const isSaved=saved.includes(version.id);
              const ai = isPublishedAiTab(version);
              const title = archiveVersionTitle(song, version);
              const details = versionDetails(version);
              const open = () => openVersion(version);
              return <div className="detail-list-row" role="row" key={version.id} onClick={event=>{if(!event.target.closest('button, details'))open();}}>
                <div className="detail-list-version" role="cell">
                  <span className="detail-list-thumb" aria-hidden="true">
                    {ai?<MusicNotes size={20}/>:<img src={detailAssets+`sheet-${version.sheet}.png`} alt="" loading="lazy"/>}
                  </span>
                  <div className="detail-list-copy">
                    <div className="detail-list-title">
                      <button type="button" className="detail-version-open" onClick={open} aria-label={`打开${title}`}>{ai ? title : version.subtitle}</button>
                      <VersionBadge label={versionBadgeLabel(version)}/>
                    </div>
                    <div className="detail-list-byline">
                      {ai ? <PublisherAvatar version={version} user={user}/> : <img src={detailAssets+`avatar-${version.avatar}.png`} alt=""/>}
                      <strong>{publisherLabel(version, user)}</strong>
                      {ai ? <span className="detail-publisher-tag" title={AI_PUBLISHER_DESCRIPTION}>{AI_PUBLISHER_TAG}</span>
                        : version.certified&&<CheckCircle size={13} weight="fill" className="detail-list-certified" aria-label="认证作者"/>}
                      <span className="detail-list-dot" aria-hidden="true"/>
                      <span className="detail-list-performer"><Microphone size={12}/>{performanceLabel(version)}</span>
                      {details&&<><span className="detail-list-dot is-desc" aria-hidden="true"/><span className="detail-list-desc" title={details}>{details}</span></>}
                    </div>
                  </div>
                </div>
                <div className="detail-list-cell detail-list-instrument" role="cell">
                  <span className={version.instrument==='吉他'?'orange':'purple'}><Instrument name={version.instrument} size={15}/>{version.instrument}</span>
                  {version.type&&<small>{version.type}</small>}
                </div>
                <div className="detail-list-cell" role="cell">{ai ? <VersionKeys songId={song.id} version={version}/> : <span className="detail-list-key">{version.key}</span>}</div>
                <div className="detail-list-cell" role="cell"><Rating level={version.level}/></div>
                <div className="detail-list-cell detail-list-num" role="cell"><SpeakerHigh size={14}/>{formatPracticeTotal(version.practiceCount)}</div>
                <div className="detail-list-cell" role="cell"><ScoreRatingControl songId={song.id} versionId={version.id} rating={version.rating} ratingCount={version.ratingCount}/></div>
                <div className="detail-list-cell detail-list-date" role="cell">{new Date(version.created_at).toLocaleDateString('zh-CN',{month:'2-digit',day:'2-digit'})}<small>{new Date(version.created_at).getFullYear()}</small></div>
                <div className="detail-list-actions" role="cell">
                  <button type="button" className="detail-list-save" aria-label={`${isSaved?'取消收藏':'收藏'}${version.author}的${ai ? title : version.subtitle}`} aria-pressed={isSaved} onClick={()=>setSaved(previous=>previous.includes(version.id)?previous.filter(id=>id!==version.id):[...previous,version.id])}><Heart size={17} weight={isSaved?'fill':'regular'}/></button>
                  <button type="button" className="detail-list-practice" onClick={open}><Play size={12} weight="fill"/>开始练习</button>
                </div>
              </div>;
            })}
          </div>
        ):(
          <div className="detail-version-grid">{visible.map(version => {
            const ai = isPublishedAiTab(version);
            const title = archiveVersionTitle(song, version);
            const details = versionDetails(version);
            const publisher = publisherLabel(version, user);
            const isSaved = saved.includes(version.id);
            const open = () => openVersion(version);
            return <article className={`detail-version-card${ai ? ' has-tab-preview' : ''}`} key={version.id} onClick={event => {if (!event.target.closest('button, details')) open();}}>
              <VersionBadge label={versionBadgeLabel(version)}/>
              <button className="detail-version-save" aria-label={`${isSaved ? '取消收藏' : '收藏'}${title}`} aria-pressed={isSaved} onClick={() => setSaved(previous => isSaved ? previous.filter(id => id !== version.id) : [...previous, version.id])}><Heart size={20} weight={isSaved ? 'fill' : 'regular'}/></button>
              <div className="detail-author">{ai ? <PublisherAvatar version={version} user={user}/> : <img src={detailAssets + `avatar-${version.avatar}.png`} alt=""/>}<strong>{publisher}</strong>
                {ai ? <span className="detail-publisher-tag" title={AI_PUBLISHER_DESCRIPTION}>{AI_PUBLISHER_TAG}</span> : <span>{version.certified ? '认证作者' : '编配作者'}</span>}
              </div>
              <h3><button className="detail-version-open" onClick={open} aria-label={`打开${title}`} title={title}>{title}</button></h3>
              <p className="detail-performer"><Microphone size={13}/>{performanceLabel(version)}</p>
              <div className="detail-version-meta">
                <span className={version.instrument === '吉他' ? 'orange' : 'purple'}><Instrument name={version.instrument} size={17}/>{version.instrument}</span>
                <span>难度：<Rating level={version.level}/></span>
                {ai ? <VersionKeys songId={song.id} version={version}/> : <span>调性：{version.key} 调</span>}
              </div>
              {ai ? <PublishedTabPreview songId={song.id} versionId={version.id} piano={isPublishedPiano(version)} onOpen={open}/>
                : <div className="detail-sheet-strip" role="img" aria-label={`${version.instrument}编配谱面预览`}>{[0,1].map(row => <img key={row} className="detail-sheet-row" src={detailAssets + `sheet-${version.sheet}.png`} alt=""/>)}</div>}
              <p className="detail-version-description" title={details}>{details}</p>
              <div className="detail-version-stats"><span><SpeakerHigh size={16}/>{formatPracticeTotal(version.practiceCount)}次练习</span><ScoreRatingControl songId={song.id} versionId={version.id} rating={version.rating} ratingCount={version.ratingCount}/><small>收录：{new Date(version.created_at).toLocaleDateString()}</small></div>
            </article>;
          })}</div>
        )}
        {!visible.length&&<div className="detail-empty"><MusicNotes size={35}/><h3>暂时没有匹配的版本</h3><p>换一组筛选条件，试试其他编配。</p><button onClick={()=>setFilters(defaultFilters)}>清空筛选</button></div>}
      </section>
      <SongDiscussions song={song} onCountChange={setDiscussionCount}/>
      </div>
    </main>
    <MotionPresence show={!!selected} preset="page">{selected&&<Suspense fallback={<div role="status" className="practice-loading">正在加载乐谱…</div>}>{isPublishedAiTab(selected)?<TabPractice song={song} version={selected} onClose={close} dialogRef={dialog}/>:<ScorePractice song={song} version={selected} onClose={close} dialogRef={dialog}/>}</Suspense>}</MotionPresence>
    </div>
    {toast&&createPortal(<div className="toast" role="status">{toast}</div>, document.body)}
  </div>;
}
