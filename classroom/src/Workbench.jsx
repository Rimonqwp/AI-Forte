import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ArrowRight, ArrowSquareOut, ArrowUp, CalendarBlank, CaretLeft, CaretRight, CheckCircle, CheckSquare, Headphones, Heart, Clock, CloudArrowUp, DownloadSimple, Eye, FolderOpen, Guitar, Info, Link, MusicNotes, PencilSimple, PianoKeys, Receipt, SlidersHorizontal, Sparkle, Star, UserCircle, Warning, X, XCircle, CircleNotch, Robot, ListChecks, YoutubeLogo, UploadSimple, FileAudio, VinylRecord } from '@phosphor-icons/react';
import { ClassroomHeader } from './ClassroomHeader.jsx';
import { PageHeader } from './PageLayout.jsx';
import { ClassroomFooter } from './ClassroomFooter.jsx';
import { CustomSelect } from './CustomSelect.jsx';
import { TabSheet, TECH_LABEL } from './TabSheet.jsx';
import { PianoSheet } from './PianoSheet.jsx';
import { MODE_LABEL } from './piano-abc.js';
import { LEVEL_LABEL } from './piano-expression.js';
import { applyEdits, useTabEdits } from './tab-edits.js';
import { useAccount } from './account-context.js';
import { UserAvatar } from './UserAvatar.jsx';
import { writeContent } from './content-api.js';
import { useCloudState, localDay } from './useCloudState.js';
import { useMotionPresence } from './Motion.jsx';
import { lockPageScroll, restoreOverlayFocus } from './overlay-lifecycle.js';
import { publisherLabel } from './account-name.js';
import { originalSinger } from './original-singer.js';
import { guitarDetails, pianoDetails } from './version-copy.js';
import { AUDIO_ACCEPT, DEVICE_NAMES, MODEL_NAMES, isUpload, uploadAudio, videoCover, workbenchFile, workbenchRequest, youtubeId } from './workbench-api.js';
import { familyVersions, versionInfo } from './workbench-versions.js';
import { uploadCover } from './upload-cover.js';
import { findVersion, publishedScore, reviewable } from './score-versions.js';
import { readPublications, useScoreVersions } from './useScoreVersions.js';
import { MakingStatus, PublishedDialog } from './ScoreVersions.jsx';
import { loadCatalog, useCatalog } from './useCatalog.js';
import './workbench.css';
import './workbench-home.css';
import './transcribe-page.css';

const assets = import.meta.env.BASE_URL + 'assets/';
const INSTRUMENTS = [
  {id: 'guitar', label: '吉他', detail: '指弹六线谱', Icon: Guitar},
  {id: 'piano', label: '钢琴', detail: '双手五线谱', Icon: PianoKeys},
  {id: 'ukulele', label: '尤克里里', detail: '即将上线', Icon: Guitar, disabled: true},
];
const PIANO_CHOICES = [
  {value: 'solo', label: '独奏改编', hint: '一个人弹整首歌'},
  {value: 'original', label: '原曲钢琴', hint: '还原录音里的钢琴'},
];
const PIANO_HINT = {
  solo: '右手弹旋律（有人声就弹人声）和旋律下方的和音，左手弹低音和伴奏。',
  original: '只取录音里钢琴弹的音，分成左右手。钢琴很少的歌会改用独奏改编。',
};
const PIANO_MODELS = 'MuScriptor + Transkun';
const levelOf = tab => tab?.level_id || 'none';
// One score of a piano job: its kind and its difficulty.
const pianoName = tab => levelOf(tab) === 'none' ? tab.mode : `${tab.mode}-${tab.level_id}`;
const isPiano = job => job?.options?.instrument === 'piano';
const LANGUAGES = ['华语', '粤语', '英语', '日语', '韩语', '其他'];
const DOWNLOADS = [
  ['gp5', 'Guitar Pro（GP5）'], ['midi', '指弹 MIDI'], ['melody-midi', '旋律 MIDI'], ['accompaniment-midi', '伴奏 MIDI'],
  ['text', '文字六线谱'], ['rules-gp5', '规则全加花版 GP5'], ['muscriptor-midi', 'MuScriptor 原始转录 MIDI'], ['dettato-midi', 'Dettato 原始转录 MIDI'], ['notes', '转录音符 JSON'],
  ['dettato-lead-midi', '原唱音高的主旋律 MIDI'], ['dettato-vocal-midi', '分离人声原始 MIDI'], ['dettato-guided-midi', '人声与原曲伴奏合并 MIDI'],
  ['dettato-mix-refined-midi', '混音直转优化 MIDI'],
  ['dettato-vocal-refined-midi', '分离精修 MIDI'],
  ['piano-solo-xml', '独奏改编 MusicXML'], ['piano-solo-midi', '独奏改编 MIDI'], ['piano-solo-right', '独奏改编 右手 MIDI'], ['piano-solo-left', '独奏改编 左手 MIDI'],
  ['piano-original-xml', '原曲钢琴 MusicXML'], ['piano-original-midi', '原曲钢琴 MIDI'], ['piano-original-right', '原曲钢琴 右手 MIDI'], ['piano-original-left', '原曲钢琴 左手 MIDI'],
  ...['solo', 'original'].flatMap(mode => ['easy', 'medium', 'hard'].flatMap(level => [['xml', 'MusicXML'], ['midi', 'MIDI'], ['right', '右手 MIDI'], ['left', '左手 MIDI']]
    .map(([name, label]) => [`piano-${mode}-${level}-${name}`, `${MODE_LABEL[mode]}（${LEVEL_LABEL[level]}）${label}`]))),
  ['transkun-stem-midi', 'Transkun 钢琴声部 MIDI'], ['transkun-mix-midi', 'Transkun 整曲 MIDI'],
  ['timing-midi', '节奏校正 MIDI'], ['model-midi', '模型复核 MIDI'],
];
// The four stages shown in the hero and on the empty start panel.
const FLOW = [
  {Icon: Link, title: '读取歌曲', text: '粘贴链接或上传音频'},
  {Icon: Guitar, title: '选择乐器', text: '吉他或钢琴 · 转录设置'},
  {Icon: Sparkle, title: '转录编配', text: '转录音符并生成乐谱'},
  {Icon: Headphones, title: '试听发布', text: '对照原曲检查后发布'},
];
const PROMISES = ['双模型对照试听', '逐小节跳播精修', '检查后发布曲库'];
const STATE_LABEL = {queued: '排队中', running: '处理中', done: '已完成', failed: '失败', cancelled: '已取消'};

const params = hash => new URLSearchParams(hash.split('?')[1] || '');
const setHashQuietly = query => history.replaceState(null, '', '#workbench' + (query ? '?' + query : ''));
const minutes = seconds => { const whole = Math.round(seconds); return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`; };
const megabytes = bytes => `${(bytes / 1024 / 1024).toFixed(bytes < 10 * 1024 * 1024 ? 1 : 0)} MB`;

function Cover({video, className}) {
  const src = videoCover(video);
  const [broken, setBroken] = useState(false);
  useEffect(() => setBroken(false), [src]);
  if (!src || broken) return <span className={`${className} wb-cover-blank`} aria-hidden="true"><VinylRecord size={28} weight="duotone"/></span>;
  return <img className={className} src={src} alt="" onError={() => setBroken(true)}/>;
}

function StepIcon({state, size = 20}) {
  if (state === 'done') return <CheckCircle size={size} weight="fill" className="wb-step-done"/>;
  if (state === 'running') return <CircleNotch size={size} className="wb-spin"/>;
  if (state === 'failed') return <XCircle size={size} weight="fill" className="wb-step-failed"/>;
  if (state === 'warning') return <Warning size={size} weight="fill" className="wb-step-warning"/>;
  if (state === 'skipped') return <CheckCircle size={size} className="wb-step-skipped"/>;
  if (state === 'cancelled') return <XCircle size={size} className="wb-step-pending"/>;
  return <Clock size={size} className="wb-step-pending"/>;
}

function VideoCard({video, cardRef, children}) {
  const upload = isUpload(video);
  return <section ref={cardRef} className="wb-video glass-panel" aria-label={upload ? '音频信息' : '视频信息'}>
    <div className="wb-video-thumb">
      <Cover video={video} className="wb-video-cover"/>
      <span className="wb-video-duration" aria-label={`时长 ${minutes(video.duration || 0)}`}>{minutes(video.duration || 0)}</span>
    </div>
    <div className="wb-video-copy">
      {upload ? <span className="wb-video-eyebrow"><FileAudio size={15} weight="fill"/>上传的音频</span>
        : <span className="wb-video-eyebrow"><YoutubeLogo size={15} weight="fill"/>来源视频</span>}
      <h2>{video.title}</h2>
      {upload ? <ul className="wb-video-meta">
        <li><UserCircle size={14}/>{video.channel || '未知歌手'}</li>
        {video.album && <li><VinylRecord size={14}/>{video.album}</li>}
        <li><FileAudio size={14}/>{[video.format, video.size && megabytes(video.size)].filter(Boolean).join(' · ')}</li>
      </ul> : <ul className="wb-video-meta">
        <li><UserCircle size={14}/>{video.channel || '未知频道'}</li>
        {video.upload_date && <li><CalendarBlank size={14}/>{video.upload_date}</li>}
        {Number.isFinite(video.view_count) && <li><Eye size={14}/>{video.view_count.toLocaleString('zh-CN')} 次观看</li>}
        {children && <li className="wb-video-meta-link"><a href={video.url} target="_blank" rel="noreferrer">在 YouTube 打开<ArrowSquareOut size={13}/></a></li>}
      </ul>}
      {children || <div className="wb-video-foot">
        <p className="wb-video-guess"><MusicNotes size={18} weight="duotone"/><span>识别为</span>
          <strong>《{video.suggestion?.title || video.title}》</strong>{video.suggestion?.artist && <em>{video.suggestion.artist}</em>}
          <small>发布前可以修改</small></p>
        {upload ? <small className="wb-video-file" title={video.file_name}>{video.file_name}</small>
          : <a className="outline-button wb-video-link" href={video.url} target="_blank" rel="noreferrer">在 YouTube 打开<ArrowSquareOut size={14}/></a>}
      </div>}
      {!video.allowed && <p className="wb-error" role="alert"><Warning size={16}/>{video.reason || '这个视频不能转换。'}</p>}
    </div>
  </section>;
}

function SongIsland({visible, video, songMeta, job, published, onJumpTop}) {
  const presence = useMotionPresence(visible && !!video, 180);
  const lastVideo = useRef(video);
  if (video) lastVideo.current = video;
  const activeVideo = video || lastVideo.current;
  if (!presence.present || !activeVideo) return null;
  const title = songMeta?.title?.trim() || activeVideo.suggestion?.title || activeVideo.title;
  const artist = songMeta?.artist?.trim() || activeVideo.suggestion?.artist || activeVideo.channel || '';
  const running = job && ['queued', 'running'].includes(job.state);
  const duration = activeVideo.duration ? minutes(activeVideo.duration) : '';
  return createPortal(
    <aside className="wb-song-island" data-phase={presence.phase} aria-label="当前歌曲信息" inert={presence.phase === 'exit' || undefined}>
      <button type="button" className="wb-song-island-btn" onClick={onJumpTop} title="回到歌曲信息">
        <span className="wb-song-island-thumb">
          <Cover video={activeVideo} className="wb-song-island-cover"/>
        </span>
        <span className="wb-song-island-copy">
          <strong className="wb-song-island-title">《{title}》</strong>
          {artist && <span className="wb-song-island-artist">{artist}</span>}
        </span>
        <span className="wb-song-island-tags">
          {running ? (
            <span className="wb-song-island-badge is-running"><CircleNotch size={12} className="wb-spin" aria-hidden="true"/>{STATE_LABEL[job.state]}</span>
          ) : published ? (
            <span className="wb-song-island-badge is-published"><CheckCircle size={12} weight="fill" aria-hidden="true"/>已发布</span>
          ) : duration ? (
            <span className="wb-song-island-duration">{duration}</span>
          ) : null}
          <span className="wb-song-island-up" aria-hidden="true"><ArrowUp size={13} weight="bold"/></span>
        </span>
      </button>
    </aside>,
    document.body
  );
}

const transcriberName = job => isPiano(job) ? '钢琴谱' : MODEL_NAMES[job?.options?.transcriber || 'muscriptor-large'];
const DETTATO_INPUTS = {vocal: '分离人声主旋律', mix: '混音直转', 'mix-refined': '混音直转（优化）', 'vocal-refined': '分离精修（高精度）'};
const editionName = job => job?.options?.transcriber === 'dettato'
  ? `Dettato · ${DETTATO_INPUTS[job.options.dettato_input || 'mix']}` : transcriberName(job);
const TRANSCRIPTION_CHOICES = [
  {value: 'both', label: '双模型对比', hint: '两个版本对照试听'}, {value: 'muscriptor-large', label: 'MuScriptor Large', hint: '只转 MuScriptor 版'}, {value: 'dettato', label: 'Dettato', hint: '只转 Dettato 版'},
];

function OptionsCard({health, instrument, setInstrument, pianoMode, setPianoMode, device, setDevice, transcriber, setTranscriber, dettatoInput, setDettatoInput, arranger, setArranger, relayKey, setRelayKey, onStart, starting, disabled}) {
  const model = health?.arrangers?.find(item => item.id === arranger);
  const piano = instrument === 'piano';
  const needsKey = arranger !== 'rules' && !(model ? model.key : health?.relay_key);
  const devices = health?.devices || [{id: 'mac', label: '本机 Mac（Apple 芯片）', available: true}];
  const gcp = devices.find(item => item.id === 'gcp') || {id: 'gcp', label: 'Google Cloud', available: false};
  const chosen = piano ? gcp : devices.find(item => item.id === device) || devices[0];
  const supports = item => {
    if (piano) return item.id === 'gcp';
    const models = item.transcribers || ['muscriptor-large'];
    return transcriber === 'both' ? models.includes('dettato') && models.includes('muscriptor-large') : models.includes(transcriber);
  };
  const arrangers = (health?.arrangers || [{id: 'claude-opus-5-5', label: 'Claude Opus 5.5'}, {id: 'rules', label: '仅规则加花（不调用模型）'}])
    .map(item => ({...item, label: String(item.label || '').replace(/[（(][^）)]*中转站[^）)]*[）)]/g, '').trim()}));
  const arrangerLabel = arrangers.find(item => item.id === arranger)?.label || '';
  const canStart = !disabled && !starting && chosen.available && supports(chosen);
  const facts = [
    ['乐器', INSTRUMENTS.find(item => item.id === instrument)?.label],
    ...(piano ? [['钢琴谱', MODE_LABEL[pianoMode]], ['转录模型', PIANO_MODELS]]
      : [['转录模型', TRANSCRIPTION_CHOICES.find(item => item.value === transcriber)?.label]]),
    ...(!piano && transcriber !== 'muscriptor-large' ? [['主旋律来源', DETTATO_INPUTS[dettatoInput]]] : []),
    ['转录设备', chosen.label.replace(/（.*$/, '')],
    [piano ? '难易度与听感' : '加花模型', arrangerLabel.replace(/（.*$/, '')],
  ];
  return <section className="wb-options wb-setup glass-panel wb-stage-enter" aria-labelledby="wb-options-heading">
    <div className="section-heading wb-setup-heading">
      <h2 id="wb-options-heading"><SlidersHorizontal size={26} weight="duotone"/>转换设置</h2>
      <p>选好乐器、转录模型和设备，就可以开始转谱</p>
    </div>
    <div className="wb-setup-layout">
      <div className="wb-setup-rows">
        <div className="wb-setup-row">
          <div className="wb-setup-label"><b>1</b><span><strong>乐器</strong><small>转成哪种乐器的谱</small></span></div>
          <div className="wb-instruments" role="radiogroup" aria-label="要转换的乐器">
            {INSTRUMENTS.map(({id, label, detail, Icon, disabled: off}) => <button key={id} type="button" role="radio" aria-checked={instrument === id} disabled={off}
              className={`wb-instrument${instrument === id ? ' selected' : ''}`} onClick={() => setInstrument(id)}>
              <span className="wb-instrument-icon"><Icon size={22} weight="duotone"/></span>
              <span className="wb-instrument-text"><strong>{label}</strong><small>{detail}</small></span>
              {instrument === id && <CheckCircle className="wb-instrument-check" size={18} weight="fill" aria-hidden="true"/>}
            </button>)}
          </div>
        </div>

        {piano && <div className="wb-setup-row">
          <div className="wb-setup-label"><b>2</b><span><strong>钢琴谱</strong><small>转完后两种都能看</small></span></div>
          <div className="wb-setup-body">
            <div className="wb-segmented" role="radiogroup" aria-label="钢琴谱">
              {PIANO_CHOICES.map(({value, label, hint}) => <button type="button" key={value} role="radio" aria-checked={pianoMode === value}
                className={pianoMode === value ? 'is-active' : ''} onClick={() => setPianoMode(value)}><strong>{label}</strong><small>{hint}</small></button>)}
            </div>
            <div className="wb-field wb-opt-sub"><small>{PIANO_HINT[pianoMode]}</small></div>
          </div>
        </div>}

        {!piano && <div className="wb-setup-row">
          <div className="wb-setup-label"><b>2</b><span><strong>转录模型</strong><small>两个都转可对照试听</small></span></div>
          <div className="wb-setup-body">
            <div className="wb-segmented" role="radiogroup" aria-label="转录模型">
              {TRANSCRIPTION_CHOICES.map(({value, label, hint}) => <button type="button" key={value} role="radio" aria-checked={transcriber === value}
                className={transcriber === value ? 'is-active' : ''} onClick={() => setTranscriber(value)}><strong>{label}</strong><small>{hint}</small></button>)}
            </div>
            {transcriber !== 'muscriptor-large' && <div className="wb-field wb-opt-sub">
              <span className="wb-label">Dettato 主旋律来源</span>
              <CustomSelect label="Dettato 主旋律来源" value={dettatoInput} onChange={setDettatoInput}
                options={Object.entries(DETTATO_INPUTS).map(([value, label]) => ({value, label}))}/>
              {dettatoInput === 'vocal' && <small>从分离人声提取主旋律，用原曲混音核对漏音、编配低音和间奏。</small>}
              {dettatoInput === 'mix-refined' && <small>直接从原曲混音跟踪主唱音高，核对 Dettato 的旋律和时值。</small>}
              {dettatoInput === 'vocal-refined' && <small>用 Demucs 分离人声做高精度音高与音节精修，融合伴奏音频识别借用与转调和弦，并保留真实人声节奏精度。</small>}
            </div>}
          </div>
        </div>}

        <div className="wb-setup-row">
          <div className="wb-setup-label"><b>3</b><span><strong>转录设备</strong><small>在哪台机器上跑模型</small></span></div>
          <div className="wb-field">
            <CustomSelect label="转录设备" value={chosen.id} onChange={piano ? () => {} : setDevice}
              options={(piano ? [gcp] : devices).map(item => ({value: item.id, label: !item.available ? `${item.label} · 未连接` : supports(item) ? item.label : `${item.label} · 缺少所选模型`, disabled: !item.available || !supports(item)}))}/>
          </div>
        </div>

        <div className="wb-setup-row">
          <div className="wb-setup-label"><b>4</b><span><strong id="wb-arranger-label">{piano ? '听感模型' : '加花模型'}</strong><small>{piano ? '设计三档难易度的表情' : '挑选击勾滑等技巧'}</small></span></div>
          <div className="wb-setup-body">
            <CustomSelect label={piano ? '听感模型' : '加花模型'} value={arranger} onChange={setArranger} options={arrangers.map(item => ({value: item.id, label: item.label}))}/>
            {needsKey && <label className="wb-field wb-key">
              <span className="wb-label">中转站密钥</span>
              <input type="password" autoComplete="off" value={relayKey} onChange={event => setRelayKey(event.target.value)} placeholder="只用于这一次任务，不会保存"/>
              <small>本机 .env 里没有 {model?.key_env || 'WORKBENCH_RELAY_KEY'}。留空也可以开始，{piano ? '难易度' : '加花'}会改用规则结果并在结果里注明。</small>
            </label>}
          </div>
        </div>
      </div>

      <aside className="wb-ticket" aria-label="本次转谱">
        <h3><Receipt size={20} weight="duotone"/>本次转谱</h3>
        <dl>{facts.map(([term, value]) => <div key={term}><dt>{term}</dt><dd>{value}</dd></div>)}</dl>
        <div className="wb-ticket-notes">
          {chosen.id === 'gpu' && chosen.available && <p><CloudArrowUp size={15}/>音频会经局域网传到那台电脑转录，转好的音符和 MIDI 自动传回本机的任务文件夹。</p>}
          {chosen.id === 'cloud' && chosen.available && <p><CloudArrowUp size={15}/>音频会经加密的 SSH 隧道上传到云服务器转录，转好的音符和 MIDI 自动传回本机的任务文件夹；云服务器按开机时间计费，用完记得关机。</p>}
          <p><ListChecks size={15} aria-hidden="true"/>点击「开始转换」，在「处理进度」查看当前步骤。</p>
          <p><Headphones size={15} aria-hidden="true"/>{piano ? '完成后可切换独奏改编、原曲钢琴和难易度，点击小节对照原曲试听，检查后再发布。' : transcriber === 'both'
            ? '完成后可切换版本比较，点击小节对照原曲试听。检查乐谱，按需修改后再发布。'
            : '完成后可点击小节对照原曲试听。检查乐谱，按需修改后再发布。'}</p>
        </div>
        <button type="button" className="coral-button wb-ticket-start" onClick={onStart} disabled={!canStart}>
          {starting ? <CircleNotch size={18} className="wb-spin"/> : <Sparkle size={18} weight="fill"/>}开始转换</button>
      </aside>
    </div>
  </section>;
}

const STEP_STATE_LABEL = {done: '已完成', running: '进行中', failed: '失败', warning: '需留意', skipped: '已跳过', pending: '待处理'};

function Progress({job, onCancel}) {
  const active = ['queued', 'running'].includes(job.state);
  const started = job.started_at || job.created_at;
  const [now, setNow] = useState(Date.now() / 1000);
  useEffect(() => { if (!active) return undefined; const timer = setInterval(() => setNow(Date.now() / 1000), 1000); return () => clearInterval(timer); }, [active]);
  return <section className="wb-progress glass-panel wb-stage-enter" aria-labelledby="wb-progress-heading" aria-live="polite">
    <div className="wb-section-heading"><h2 id="wb-progress-heading"><CircleNotch size={24} className={active ? 'wb-spin' : ''}/>处理进度 <small>{STATE_LABEL[job.state]}{active && ` · 已用 ${minutes(now - started)}`}</small></h2>
      {active && onCancel && <button type="button" className="outline-button" onClick={onCancel}><X size={14}/>取消任务</button>}</div>
    <ol className="wb-steps">
      {job.steps.map((step, index) => {
        const title = step.id === 'embellish' && job.options?.arranger !== 'rules'
          ? `加花模型挑选 · ${MODEL_NAMES[job.options?.arranger] || job.options?.arranger}`
          : step.id === 'transcribe' && DEVICE_NAMES[job.options?.device] && job.options.device !== 'mac'
            ? `${step.label} · ${DEVICE_NAMES[job.options.device]}`
            : step.label;
        const badge = step.state === 'running' && step.progress > 0
          ? `${Math.round(step.progress * 100)}%`
          : (STEP_STATE_LABEL[step.state] || '');
        return <li key={step.id} className={`wb-step state-${step.state}`}>
          <div className="wb-step-head">
            <span className="wb-step-num">{String(index + 1).padStart(2, '0')}</span>
            <StepIcon state={step.state} size={17}/>
            <strong>{title}</strong>
            {badge && <span className={`wb-step-badge state-${step.state}`}>{badge}</span>}
          </div>
          {step.detail && <small>{step.detail}</small>}
          {step.state === 'running' && <span className="wb-bar"><i style={{width: `${Math.round(step.progress * 100)}%`}}/></span>}
        </li>;
      })}
    </ol>
    {job.error && <p className="wb-error" role="alert"><Warning size={16}/>{job.error}</p>}
  </section>;
}

// What the pipeline did to this score, on one line beside the result's heading. Where the tags do not fit they get
// shorter wording, then tighter, then a line of their own; only a phone-sized panel breaks that line.
const LOG_FITS = ['', 'is-short', 'is-short is-tight', 'is-own', 'is-own is-short is-tight', 'is-own is-wrapped'];
const SummaryLogs = ({logs}) => logs.length ? <FittedLogs key={logs.map(item => item.label + item.value).join('|')} logs={logs}/> : null;
function FittedLogs({logs}) {
  const list = useRef(null);
  // A new object each time, so a resize measures again even from the first step.
  const [{fit}, setFit] = useState({fit: 0});
  useLayoutEffect(() => {
    const head = list.current.parentElement;
    let width = head.clientWidth, size = getComputedStyle(head).fontSize, alive = true;
    const again = () => { if (alive) setFit({fit: 0}); };
    const observer = new ResizeObserver(() => {
      const next = getComputedStyle(head).fontSize;
      if (Math.abs(head.clientWidth - width) < 1 && next === size) return;
      width = head.clientWidth; size = next;
      again();
    });
    observer.observe(head);
    document.fonts?.ready.then(again);
    return () => { alive = false; observer.disconnect(); };
  }, []);
  useLayoutEffect(() => {
    const node = list.current;
    if (fit < LOG_FITS.length - 1 && node.scrollWidth > node.clientWidth + 1) setFit({fit: fit + 1});
  });
  const short = LOG_FITS[fit].includes('is-short');
  return <ul ref={list} className={`wb-sum-logs ${LOG_FITS[fit]}`} aria-label="处理记录">
    {logs.map(item => <li key={item.label + item.value} className={item.warn ? 'is-warn' : ''} title={item.full}>
      {item.warn ? <Warning size={13} weight="fill"/> : <CheckCircle size={13} weight="fill"/>}<small>{item.label}</small>{short && item.short || item.value}
      <span className="wb-visually-hidden">{item.full}</span></li>)}
  </ul>;
}

function Summary({result}) {
  const {analysis, tab, check, embellish, job} = result;
  const vocalAlignment = analysis.vocal_alignment?.status === 'disabled'
    ? analysis.model_review?.vocal_alignment
    : (analysis.vocal_alignment || analysis.model_review?.vocal_alignment);
  const roles = tab.events.reduce((counts, event) => ({...counts, [event.role]: (counts[event.role] || 0) + 1}), {});
  const kinds = {};
  for (const candidate of embellish.candidates) {
    kinds[candidate.kind] ||= {kept: 0, total: 0};
    kinds[candidate.kind].total += 1;
    kinds[candidate.kind].kept += candidate.kept ? 1 : 0;
  }
  const model = embellish.status === 'model';
  const bare = embellish.status === 'none';
  const count = value => Number.isInteger(value) && value >= 0;
  // Each processing step becomes one short tag; the full sentence stays in its tooltip.
  const review = analysis.model_review;
  const logs = [
    review?.status === 'applied' && count(review.removed_notes) && {label: '模型复核', value: `移除 ${review.removed_notes} 个短错音`, short: `移除 ${review.removed_notes}`, full: `模型自动复核：移除 ${review.removed_notes} 个疑似接缝短错音，保留不确定音符。`},
    review?.status === 'unavailable' && {label: '模型复核', value: '未完成', warn: true, full: '模型自动复核未完成，已保留原转录。'},
    review?.status === 'not_needed' && {label: '模型复核', value: '无需复核', full: '模型自动复核：没有需要复核的接缝短音。'},
    count(review?.reference_edit_count) && {label: '人工修正', value: `${review.reference_edit_count} 处`, full: `人工参考修正：本版按确认的参考调整了 ${review.reference_edit_count} 处。`},
    analysis.timing?.status === 'applied' && count(analysis.timing.changed_notes) && {label: '节奏校正', value: `${analysis.timing.changed_notes} 个音`, short: `${analysis.timing.changed_notes} 音`, full: `节奏校正：本版调整了 ${analysis.timing.changed_notes} 个音符的起止时间。`},
    analysis.timing?.status === 'unavailable' && {label: '节奏校正', value: '未执行', warn: true, full: '音频节奏校正未执行，保留校正前的起止时间。'},
    vocalAlignment?.status === 'applied' && count(vocalAlignment.changed_boundaries) && {label: '人声校时', value: `${vocalAlignment.changed_boundaries} 处换音`, short: `${vocalAlignment.changed_boundaries} 处`, full: `人声校时：调整了 ${vocalAlignment.changed_boundaries} 个换音边界。`},
    vocalAlignment?.status === 'unavailable' && {label: '人声校时', value: '未完成', warn: true, full: '人声校时未完成，已保留原换音时间。'},
    analysis.piano_cleanup && {label: '保守纠错', value: `修正 ${analysis.piano_cleanup.corrected_notes ?? 0} · 移除 ${analysis.piano_cleanup.removed_notes ?? 0} · 保留 ${analysis.piano_cleanup.uncertain_notes ?? 0}`,
      short: [['修正', 'corrected_notes'], ['移除', 'removed_notes'], ['保留', 'uncertain_notes']].filter(([, key]) => analysis.piano_cleanup[key] > 0)
        .map(([name, key]) => `${name} ${analysis.piano_cleanup[key]}`).join(' · ') || '无改动',
      full: `钢琴保守纠错：修正 ${analysis.piano_cleanup.corrected_notes ?? 0} 个音，移除 ${analysis.piano_cleanup.removed_notes ?? 0} 个疑似多余音，保留 ${analysis.piano_cleanup.uncertain_notes ?? 0} 个不确定音。`},
    tab.melody_info?.octave_shift && {label: '旋律八度', value: tab.melody_info.octave_shift > 0 ? '整体升高' : '整体降低', full: `人声旋律整体${tab.melody_info.octave_shift > 0 ? '升高' : '降低'}一个八度，好让旋律落在低音之上。`},
    embellish.restored?.length > 0 && {label: '恢复加花', value: `${embellish.restored.length} 个`, full: `为了通过可弹性检查，自动恢复了 ${embellish.restored.length} 个模型没有选的加花。`},
  ].filter(Boolean);
  const notesDetail = `旋律 ${roles.melody || 0} · 低音 ${roles.bass || 0} · 内声部 ${roles.fill || 0} · 装饰 ${roles.ornament || 0}`;
  const handDetail = `同时拨弦最多 ${check.max_plucks} 个${check.max_harmonic_fret ? ` · 泛音 ${check.max_harmonic_fret} 品` : ''}`;
  const stats = [
    ['速度', `${Math.round(analysis.bpm)}`, 'BPM'], ['调性', `${analysis.key.name}`, analysis.key.mode === 'major' ? '大调' : '小调'],
    ['变调夹', `${tab.capo}`, '品'], ['小节', `${tab.bars}`, ''], ['音符', `${tab.events.length}`, '', notesDetail], ['最高把位', `${check.max_fret}`, '品', handDetail],
  ];
  const aiTitle = model ? `${MODEL_NAMES[embellish.model] || embellish.model} 加花思路` : bare ? '不加花版本' : '加花说明';
  const aiText = model ? embellish.summary : bare ? '只保留旋律、低音和内声部的基础指法，去掉了泛音、击勾弦、滑弦、揉弦和装饰音，方便对照加花前后的差别。'
    : `${job.options?.arranger === 'rules' || embellish.model === null ? '这个版本没有调用加花模型；' : (embellish.error || '没有调用加花模型；')}所有通过检查的规则加花都保留在谱里。`;
  return <section className="wb-summary wb-sum glass-panel" aria-labelledby="wb-summary-heading">
    <div className="wb-section-heading wb-sum-head"><h2 id="wb-summary-heading"><CheckCircle size={24}/>{transcriberName(job)} 转换结果</h2>
      <SummaryLogs logs={logs}/>
      <span className={`wb-check ${check.problems.length ? 'bad' : 'good'}`}>{check.problems.length ? <Warning size={16}/> : <CheckCircle size={16} weight="fill"/>}
        可弹性检查：{check.problems.length ? `${check.problems.length} 个问题` : '0 个问题'}</span></div>

    <dl className="wb-sum-stats">
      {stats.map(([label, value, unit, detail]) => <div key={label} title={detail}>
        <dt>{label}{detail && <Info size={11} aria-hidden="true"/>}</dt>
        <dd><b>{value}</b>{unit && <small>{unit}</small>}{detail && <span className="wb-visually-hidden">（{detail}）</span>}</dd>
      </div>)}
      <div><dt>难度估计</dt><dd className="wb-sum-stars" aria-label={`${tab.level} 星`}>{Array.from({length: 5}, (_, i) => <Star key={i} size={14} weight={i < tab.level ? 'fill' : 'regular'}/>)}</dd></div>
    </dl>

    {/* Collapsed by default; the arranger's notes open only when the user asks for them. */}
    <details key={job.id} className={`wb-sum-ai${model ? '' : ' is-fallback'}`}>
      <summary><Robot size={17} weight="duotone"/><strong>{aiTitle}</strong><CaretRight size={13} weight="bold" className="wb-sum-ai-caret" aria-hidden="true"/></summary>
      <div className="wb-sum-ai-body">
        <p>{aiText}</p>
        {model && embellish.sections?.length > 0 && <ul className="wb-sum-sections">{embellish.sections.map(section =>
          <li key={section.bars.join('-')}><b>{section.bars[0]}–{section.bars[1]}</b>{section.note}</li>)}</ul>}
        {Object.keys(kinds).length > 0 && <div className="wb-sum-kinds">{Object.entries(kinds).map(([kind, value]) =>
          <span key={kind}>{TECH_LABEL[kind]}<b>{value.kept}/{value.total}</b></span>)}</div>}
      </div>
    </details>
  </section>;
}

function PianoSummary({result, levels, level, busy, onRemake}) {
  const {analysis, tab, check, job} = result;
  const source = check.source || {};
  const logs = [
    source.source === 'mix' ? {label: '钢琴来源', value: '整曲', full: '这是钢琴独奏录音，直接使用整曲的钢琴转录。'}
      : {label: '钢琴来源', value: `分离声部 ${source.notes ?? 0} 个音`, short: `分离 ${source.notes ?? 0} 音`, full: `钢琴声部保留 ${source.notes ?? 0} 个音，去掉 ${source.removed ?? 0} 个疑似串音。`},
    tab.mode === 'solo' && source.sung_notes > 0 && {label: '人声旋律', value: `${source.sung_notes} 个音`, short: `${source.sung_notes} 音`, full: `右手旋律里有 ${source.sung_notes} 个音来自人声。`},
    tab.mode === 'solo' && source.recorded_bars > 0 && {label: '保留钢琴', value: `${source.recorded_bars} 小节`, full: `没有人声的 ${source.recorded_bars} 小节保留录音里的钢琴。`},
    check.moved > 0 && {label: '换手', value: `${check.moved} 个音`, full: `为了让手够得到，${check.moved} 个音换到了另一只手。`},
    check.removed > 0 && {label: '省略', value: `${check.removed} 个音`, full: `为了让手弹得到，省略了 ${check.removed} 个音。`},
  ].filter(Boolean);
  const stats = [
    ['速度', `${Math.round(analysis.bpm)}`, 'BPM'], ['调性', analysis.key.name, analysis.key.mode === 'major' ? '大调' : '小调'],
    ['小节', `${tab.bars}`, ''], ['音符', `${check.notes}`, '', `右手 ${check.right} · 左手 ${check.left}`],
    ['最大跨度', `${check.max_span}`, '半音', '一只手同时按下的最低音到最高音，八度是 12 个半音'], ['同时按键', `${check.max_fingers}`, '个', '一只手同时按下的最多键数'],
  ];
  return <section className="wb-summary wb-sum glass-panel" aria-labelledby="wb-summary-heading">
    <div className="wb-section-heading wb-sum-head"><h2 id="wb-summary-heading"><CheckCircle size={24}/>钢琴谱转换结果 · {MODE_LABEL[tab.mode]}</h2>
      <SummaryLogs logs={logs}/>
      <span className={`wb-check ${check.problems.length ? 'bad' : 'good'}`}>{check.problems.length ? <Warning size={16}/> : <CheckCircle size={16} weight="fill"/>}
        可弹性检查：{check.problems.length ? `${check.problems.length} 个问题` : '0 个问题'}</span></div>
    <dl className="wb-sum-stats">
      {stats.map(([label, value, unit, detail]) => <div key={label} title={detail}>
        <dt>{label}{detail && <Info size={11} aria-hidden="true"/>}</dt>
        <dd><b>{value}</b>{unit && <small>{unit}</small>}{detail && <span className="wb-visually-hidden">（{detail}）</span>}</dd>
      </div>)}
      <div><dt>难度估计</dt><dd className="wb-sum-stars" aria-label={`${tab.level} 星`}>{Array.from({length: 5}, (_, i) => <Star key={i} size={14} weight={i < tab.level ? 'fill' : 'regular'}/>)}</dd></div>
    </dl>
    <PianoLevels jobId={job.id} mode={tab.mode} levels={levels} value={level} busy={busy} onRemake={onRemake}/>
    {job.options?.piano_mode && job.options.piano_mode !== tab.mode && !result.piano_modes.find(mode => mode.id === job.options.piano_mode)?.ready
      && <p className="wb-note">{result.piano_modes.find(mode => mode.id === job.options.piano_mode)?.reason}</p>}
  </section>;
}

function PianoModes({modes, value, busy, error, onChange}) {
  return <div className="piano-modes" role="group" aria-label="选择钢琴谱">
    {modes.map(mode => <button type="button" key={mode.id} aria-pressed={mode.id === value} disabled={!mode.ready || !!busy} title={mode.reason || undefined}
      className={mode.id === value ? 'coral-button' : 'outline-button'} onClick={() => { if (mode.id !== value) onChange(mode.id); }}>
      {mode.id === value ? <CheckCircle size={16}/> : busy === mode.id ? <CircleNotch size={16} className="wb-spin"/> : null}<strong>{mode.label}</strong>
      {!mode.ready && <MakingStatus status="missing"/>}</button>)}
    {modes.filter(mode => !mode.ready && mode.reason).map(mode => <p className="wb-note" key={mode.id}>{mode.reason}</p>)}
    {error && <p className="wb-error" role="alert">{error}</p>}
  </div>;
}

// Who planned the levels, beside the way to have them planned again.
function PianoLevels({jobId, mode, levels, value, busy, onRemake}) {
  // A service started before this feature sends no levels; saying so beats a selector that is simply not there.
  if (!levels) return <details key={`${jobId}-${mode}-missing`} className="wb-sum-ai is-fallback">
    <summary><Robot size={17} weight="duotone"/><strong>难易度说明</strong><CaretRight size={13} weight="bold" className="wb-sum-ai-caret" aria-hidden="true"/></summary>
    <div className="wb-sum-ai-body"><p><b>难易度</b>转谱服务需要重启后才能选择难易度。请重新打开「启动网站.command」，再刷新本页。</p></div>
  </details>;
  if (!levels.status) return null;
  const model = levels.status === 'model';
  const title = model ? `${MODEL_NAMES[levels.model] || levels.model} 编排思路` : '难易度与流畅度说明';
  const by = model ? `三档难易度的力度、织体和表情由 ${MODEL_NAMES[levels.model] || levels.model} 设计。`
    : levels.error || '三档难易度的力度、织体和表情按规则编排。';
  return <details key={`${jobId}-${mode}`} className={`wb-sum-ai${model ? '' : ' is-fallback'}`}>
    <summary><Robot size={17} weight="duotone"/><strong>{title}</strong><CaretRight size={13} weight="bold" className="wb-sum-ai-caret" aria-hidden="true"/></summary>
    <div className="wb-sum-ai-body">
      {value === 'none' && levels.flow && <p><b>流畅度</b>{levels.flow.text}{levels.flow.model && `，由 ${MODEL_NAMES[levels.flow.model] || levels.flow.model} 检查`}。{levels.flow.summary}</p>}
      <p><b>{value === 'none' ? '难易度' : `难易度 ${LEVEL_LABEL[value]}`}</b>{by}{model && levels.summary}</p>
      <div className="wb-sum-ai-actions">
        <button type="button" className="outline-button" disabled={busy} onClick={onRemake}>{busy ? <CircleNotch size={14} className="wb-spin"/> : <Sparkle size={14}/>}重新设计</button>
      </div>
    </div>
  </details>;
}

function Downloads({job, files, level = 'none'}) {
  const jobId = job.id;
  return <section className="wb-downloads glass-panel" aria-labelledby="wb-downloads-heading">
    <h2 id="wb-downloads-heading"><FolderOpen size={22}/>{transcriberName(job)} 乐谱下载</h2>
    <p className="wb-note">全部文件都保留在项目的 <code>.runtime/workbench/{jobId}/</code>：{isPiano(job) ? '原始音频、转录结果、两种钢琴谱和各档难易度。要 PDF 可用谱面上的打印按钮存为 PDF。' : '原始音频、转录结果、规则全加花版、不加花版和最终版。'}</p>
    <div className="wb-download-list">{DOWNLOADS.filter(([name]) => files[name] && (!/^piano-\w+-(easy|medium|hard)-/.test(name) || name.includes(`-${level}-`))).map(([name, label]) =>
      <a key={name} className="outline-button" href={workbenchFile(jobId, name)} download><DownloadSimple size={15}/>{label}</a>)}</div>
  </section>;
}

// Publish-form fields shared by every run of the same song; the rest belong to one arrangement.
const SONG_FIELDS = ['title', 'artist', 'original_artist', 'lyricist', 'composer', 'language', 'style', 'tags'];
const ARRANGEMENT_FIELDS = ['subtitle', 'level'];
const DRAFT_FIELDS = [...SONG_FIELDS, ...ARRANGEMENT_FIELDS];
const pick = (source, names) => Object.fromEntries(names.filter(name => source?.[name] !== undefined).map(name => [name, source[name]]));
const SAVE_LABEL = {pending: '正在保存…', saving: '正在保存…', saved: '已自动保存', error: '保存失败', login: '登录后可自动保存'};

const SING_STYLES = {auto: '自动分段', arpeggio: '分解和弦', strum: '轻扫弦'};

// The form belongs to one score: it is keyed by that score's identity, and publishes exactly what is on show.
function PublishForm({result, versionId, versionLabel, singStyle, edited, waiting, drafts, onPublished, onSongMetaChange}) {
  const {video, tab, analysis, embellish, job} = result;
  const account = useAccount();
  const signedIn = !!account.user && !account.user.isAnonymous;
  const songRoot = job.comparison_parent || job.id;
  const pianoMode = isPiano(job) ? tab.mode : null;
  const pianoLevel = pianoMode && levelOf(tab);
  const draftKey = 'version:' + (versionId || job.id + (pianoMode ? ':' + pianoName(tab) : ''));
  const pianoTitle = pianoMode && `钢琴谱（${MODE_LABEL[pianoMode]}${pianoLevel === 'none' ? '' : ' · ' + LEVEL_LABEL[pianoLevel]}）`;
  const defaultTitle = pianoTitle || (singStyle ? `${editionName(job)} 弹唱版（${SING_STYLES[singStyle]}）`
    : `${editionName(job)} 指弹版（${embellish.status === 'none' ? '不' : embellish.status === 'model' ? MODEL_NAMES[embellish.model] || 'AI' : '规则'}加花）`);
  // Each version has its own difficulty; its details are written by the system when it is published. A draft from before versions were told apart may belong to another one.
  const savedArrangement = job.version_drafts?.[versionId] || (job.arrangement_draft?.subtitle === defaultTitle ? job.arrangement_draft : null);
  // Saved edits win over the recognition: the server copy first, then anything typed in this visit that is still on its way.
  const [form, setForm] = useState(() => ({
    title: video.suggestion?.title || video.title, artist: video.suggestion?.artist || '', original_artist: video.suggestion?.original_artist || '',
    lyricist: video.suggestion?.lyricist || '', composer: video.suggestion?.composer || '', language: '华语', style: '流行',
    tags: pianoMode ? '官方 AI 乐谱, 钢琴, 流行' : '官方 AI 乐谱, 指弹, 流行', subtitle: defaultTitle,
    level: tab.level || 3,
    ...pick(job.song_draft, SONG_FIELDS), ...pick(savedArrangement, ARRANGEMENT_FIELDS),
    ...drafts.current.get('song:' + songRoot), ...drafts.current.get(draftKey),
  }));
  useEffect(() => {
    onSongMetaChange?.({title: form.title, artist: form.artist});
  }, [form.title, form.artist, onSongMetaChange]);
  const [state, setState] = useState({busy: false, error: ''});
  // The check is for the notes on show and the account looking at them, and is never kept: other notes or another person check anew.
  const [checked, setChecked] = useState(null);
  const uid = signedIn ? account.user.uid : null;
  const reviewed = !!checked && checked.tab === tab && checked.uid === uid;
  const touched = useRef(new Set());
  const sending = useRef(false);
  const [saveState, setSaveState] = useState('idle');
  const mounted = useRef(true);
  const initialForm = useRef(form);
  const latestForm = useRef(form);
  const unsaved = useRef(false);
  latestForm.current = form;
  const persist = useCallback(async (draft, leaving = false) => {
    unsaved.current = false;
    if (!leaving) setSaveState('saving');
    try {
      await workbenchRequest(`/jobs/${job.id}/draft`, {method: 'PUT', keepalive: leaving, body: JSON.stringify({
        ...pick(draft, DRAFT_FIELDS), level: Number(draft.level) || 3, ...(versionId && {version_id: versionId}),
      })});
      if (mounted.current && !unsaved.current) setSaveState('saved');
    } catch (error) {
      if (mounted.current) { unsaved.current = true; setSaveState(error.status === 401 ? 'login' : 'error'); }
    }
  }, [job.id, versionId]);
  // Blank song facts are looked up once. Whatever is there by the time the answer comes, or was typed and cleared, stays.
  useEffect(() => {
    const suggestion = video.suggestion || {};
    if (suggestion.title?.trim() && suggestion.artist?.trim()) return undefined;
    const controller = new AbortController();
    workbenchRequest(`/jobs/${encodeURIComponent(job.id)}/metadata`, {signal: controller.signal}).then(({fields}) => {
      if (controller.signal.aborted) return;
      setForm(previous => {
        const filled = Object.fromEntries(Object.entries(fields || {}).filter(([name, value]) => ['title', 'artist'].includes(name) && value
          && !touched.current.has(name) && (!previous[name].trim() || (name === 'title' && previous.title === video.title))));
        if (!Object.keys(filled).length) return previous;
        const next = {...previous, ...filled};
        if (previous === initialForm.current) initialForm.current = next;
        return next;
      });
    }).catch(() => { /* Reviewing and publishing go on without it. */ });
    return () => controller.abort();
  }, [job.id]);
  // Every edit is kept right away for this visit (switching the melody source or model reopens it) and saved shortly after.
  useEffect(() => {
    if (form === initialForm.current) return undefined;
    drafts.current.set('song:' + songRoot, pick(form, SONG_FIELDS));
    drafts.current.set(draftKey, pick(form, ARRANGEMENT_FIELDS));
    unsaved.current = true;
    setSaveState('pending');
    const timer = setTimeout(() => persist(form), 500);
    return () => clearTimeout(timer);
  }, [form]);
  // Leaving before the short wait ends still saves the last edit.
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; if (unsaved.current) persist(latestForm.current, true); };
  }, [persist]);
  const reviewBox = useRef(null);
  const change = (name, value) => {
    touched.current.add(name);
    setForm(previous => ({...previous, [name]: value}));
  };
  const check = value => {
    setChecked(value ? {tab, uid} : null);
    if (value) setState(current => ({...current, error: ''}));
  };
  const submit = async event => {
    event.preventDefault();
    if (!signedIn) { account.openLogin(); return; }
    // A second click lands before the button is drawn disabled.
    if (sending.current || waiting) return;
    sending.current = true;
    setState({busy: true, error: ''});
    let published;
    try {
      const parsedTags = form.tags.split(/[,，、\s]+/).map(tag => tag.trim()).filter(Boolean);
      const body = {
        song: {title: form.title, artist: form.artist, ...(original && {original_artist: original}), lyricist: form.lyricist, composer: form.composer, language: form.language, style: form.style,
          tags: ['官方 AI 乐谱', ...parsedTags.filter(tag => tag !== '官方 AI 乐谱')].slice(0, 8)},
        source: isUpload(video)
          ? {platform: 'upload', video_id: video.upload_id, video_title: video.file_name || video.title, channel: video.channel || '',
            duration: Math.max(1, Math.round(video.duration)), upload_date: null}
          : {video_id: video.video_id, video_title: video.title, channel: video.channel, channel_url: video.channel_url,
            duration: Math.round(video.duration), upload_date: video.upload_date, thumbnail: video.thumbnail},
        arrangement: {subtitle: form.subtitle.trim().slice(0, 60), description: (pianoMode ? pianoDetails(form.subtitle) : guitarDetails(form.subtitle)).slice(0, 120), level: Number(form.level), key: analysis.key.name},
        score: publishedScore(tab),
        ...(versionId && {version: {id: versionId, label: (versionLabel || form.subtitle).slice(0, 120), edited: !!edited}}),
        models: {transcription: pianoMode ? 'muscriptor-large + transkun-2.0.1' : job.options?.transcriber || 'muscriptor-large', arrangement: pianoMode ? (pianoLevel !== 'none' && result.levels?.status === 'model' ? result.levels.model : 'rules') : embellish.status === 'model' ? embellish.model : 'rules'},
        ...(isUpload(video) && {cover: await uploadCover(video, form.title, form.artist)}),
      };
      published = await writeContent('/workbench/publish', 'POST', body);
      await workbenchRequest(`/jobs/${job.id}/published`, {method: 'POST', body: JSON.stringify({song_id: published.song_id, arrangement_id: published.arrangement_id, ...(pianoMode && {piano_mode: pianoMode, piano_level: pianoLevel})})}).catch(() => {});
    } catch (error) {
      sending.current = false;
      setState({busy: false, error: error.status === 401 || error.status === 403 ? '请先登录正式账号再发布。'
        : error.status === 404 ? '曲库服务暂时不能接收发布，修改已自动保存，请稍后再试。'
        : error.status === 422 ? '曲库服务没有接受这份谱面，修改已自动保存，请稍后再试。' : error.message});
      return;
    }
    // Written: whatever happens from here on, this score is public.
    sending.current = false;
    setState({busy: false, error: ''});
    void loadCatalog();
    onPublished(published, versionLabel || form.subtitle);
  };
  const authorName = signedIn ? (() => {
    const username = account.user.displayName || account.user.providerData?.find(item => item.displayName)?.displayName || account.user.email?.split('@')[0] || '我的账号';
    return account.user.email ? `${account.user.email} / ${username}` : username;
  })() : '';
  const [editing, setEditing] = useState(null);
  // Only a cover has another original singer.
  const original = originalSinger(form.artist, form.original_artist);
  const missing = SONG_FACTS.find(({name, required}) => required && !String(form[name]).trim());
  const submitChecked = event => {
    if (missing) { event.preventDefault(); setState({busy: false, error: `请先填写${missing.label}。`}); setEditing(missing.name); return; }
    if (!reviewed) {
      event.preventDefault();
      setState({busy: false, error: '请先试听并检查谱面，再勾选“我已试听并检查过谱面”。'});
      reviewBox.current?.focus();
      return;
    }
    submit(event);
  };
  const chip = (name, label) => {
    const value = String(form[name] ?? '').trim();
    return <button type="button" key={name} className={`wb-fact-chip${value ? '' : ' is-empty'}`} onClick={() => setEditing(name)} aria-label={`修改${label}`} title={`修改${label}`}>
      <small>{label}</small>{value || '未填写'}</button>;
  };
  const needsReview = !reviewed && state.error.startsWith('请先试听');
  return <form className="wb-song-publish wb-stage-enter" onSubmit={submitChecked} noValidate aria-label="识别结果与发布">
    <p className="wb-pub-version"><span>当前版本</span><strong>{versionLabel || form.subtitle}</strong>{waiting ? <small role="status">{waiting}</small> : null}</p>
    <div className="wb-recog">
      <MusicNotes size={18} weight="duotone" aria-hidden="true"/><span className="wb-recog-label">识别为</span>
      <button type="button" className="wb-recog-title" onClick={() => setEditing('title')} title="修改歌名">《{form.title.trim() || '未填写歌名'}》</button>
      <button type="button" className={`wb-recog-artist${form.artist.trim() ? '' : ' is-empty'}`} onClick={() => setEditing('artist')} title="修改演唱者">{form.artist.trim() || '未填写演唱者'}</button>
      <button type="button" className="wb-facts-edit" onClick={() => setEditing('title')}><PencilSimple size={14}/>修改信息</button>
    </div>
    <div className="wb-fact-chips" title="自动识别可能有误，点击即可修改">
      {original && chip('original_artist', '原唱')}{chip('lyricist', '作词')}{chip('composer', '作曲')}{chip('language', '语言')}{chip('style', '风格')}
      <button type="button" className="wb-fact-chip" onClick={() => setEditing('level')} aria-label={`修改难度，当前 ${form.level} 星`} title="修改难度">
        <small>难度</small><span className="wb-facts-stars">{[1, 2, 3, 4, 5].map(level => <Star key={level} size={12} weight={level <= form.level ? 'fill' : 'regular'}/>)}</span></button>
    </div>
    {state.error && <p className="wb-error" role="alert"><Warning size={16}/>{state.error}</p>}
    <div className="wb-song-publish-bar">
      <label className={`wb-pub-check${reviewed ? ' is-checked' : ''}${needsReview ? ' is-required' : ''}`}><input ref={reviewBox} type="checkbox" checked={reviewed} disabled={!!waiting} onChange={event => check(event.target.checked)}/>我已试听并检查过谱面</label>
      <span className="wb-pub-author" title={signedIn ? authorName : undefined}>
        {signedIn ? <UserAvatar className="wb-author-avatar" user={account.user} assets={assets} alt=""/> : <UserCircle size={16}/>}
        {signedIn ? `转换作者：${authorName}` : '登录后以你的账号署名为转换作者'}</span>
      {saveState !== 'idle' && <SaveStatus state={saveState} onRetry={() => persist(latestForm.current)}/>}
      <button type="submit" className={`coral-button wb-pub-submit${reviewed ? '' : ' is-waiting'}`} disabled={state.busy || !!waiting}>{state.busy ? <CircleNotch size={17} className="wb-spin"/> : <CloudArrowUp size={17}/>}{signedIn ? '发布到曲库' : '登录后发布'}</button>
    </div>
    <SongEditDialog open={!!editing} focus={editing} form={form} authorName={signedIn ? authorName : ''} onChange={change}
      saveState={saveState} onRetry={() => persist(latestForm.current)} onClose={() => { setEditing(null); setState(current => ({...current, error: ''})); }}/>
  </form>;
}

function SaveStatus({state, onRetry}) {
  return <span className={`wb-save-status is-${state}`} role="status" aria-live="polite">
    {['error', 'login'].includes(state) ? <Warning size={14}/> : state === 'saved' ? <CheckCircle size={14} weight="fill"/> : <CircleNotch size={14} className="wb-spin"/>}
    {SAVE_LABEL[state]}
    {state === 'error' && <button type="button" onClick={onRetry}>重试</button>}
  </span>;
}

// Song fields checked before publishing; a missing required one opens the editor at that field.
const SONG_FACTS = [
  {name: 'title', label: '歌名', required: true}, {name: 'artist', label: '演唱者', required: true},
  {name: 'lyricist', label: '作词'}, {name: 'composer', label: '作曲'},
  {name: 'language', label: '语言'}, {name: 'style', label: '风格', required: true}, {name: 'level', label: '难度'},
];

// Edits apply to the form as they are typed and save automatically; closing the dialog keeps them.
function SongEditDialog({open, focus, form, authorName, onChange, saveState, onRetry, onClose}) {
  const presence = useMotionPresence(open);
  const dialog = useRef(null);
  const opener = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    opener.current = document.activeElement;
    return lockPageScroll();
  }, [open]);
  useEffect(() => {
    const node = dialog.current;
    if (!open || !node) return;
    if (!node.open) node.showModal();
    requestAnimationFrame(() => node.querySelector(`[data-field="${focus}"] :is(input, textarea, button)`)?.focus());
  }, [open, presence.present, focus]);
  // A modal dialog keeps the page inert while it fades out, so focus goes back once it is gone.
  useEffect(() => { if (!presence.present) restoreOverlayFocus(opener.current, null); }, [presence.present]);
  if (!presence.present) return null;
  const input = (name, label, props = {}) => <label className="wb-edit-field" data-field={name}><span>{label}{props.required && <i aria-hidden="true">*</i>}</span>
    <input name={name} value={form[name]} onChange={event => onChange(name, event.target.value)} {...props}/></label>;
  return createPortal(<dialog ref={dialog} className="wb-edit-dialog" data-motion="dialog" data-motion-state={presence.phase} inert={!open || undefined}
    aria-labelledby="wb-edit-title" onCancel={event => { event.preventDefault(); onClose(); }}
    onPointerDown={event => { if (event.target === event.currentTarget) onClose(); }}>
    <form className="wb-edit-frame" onSubmit={event => { event.preventDefault(); event.stopPropagation(); onClose(); }}>
      <header className="wb-edit-head">
        <span className="wb-edit-badge" aria-hidden="true"><PencilSimple size={20} weight="duotone"/></span>
        <div><h2 id="wb-edit-title">修改歌曲与编配信息</h2><p>识别结果来自视频标题与说明，修改会自动保存，发布到曲库时使用。</p></div>
        <button type="button" className="wb-edit-close" aria-label="关闭" onClick={onClose}><X size={18}/></button>
      </header>
      <div className="wb-edit-body">
        <h3>歌曲信息</h3>
        <div className="wb-edit-grid">
          {input('title', '歌名', {required: true, maxLength: 100})}
          {input('artist', '演唱者', {required: true, maxLength: 100})}
          {input('original_artist', '原唱', {maxLength: 100, placeholder: '翻唱歌曲才需要填写'})}
          {input('lyricist', '作词', {maxLength: 100, placeholder: '视频说明没有写，可留空'})}
          {input('composer', '作曲', {maxLength: 100, placeholder: '视频说明没有写，可留空'})}
          <div className="wb-edit-field" data-field="language"><span>语言</span><CustomSelect label="语言" value={form.language} onChange={value => onChange('language', value)} options={LANGUAGES}/></div>
          {input('style', '风格', {required: true, maxLength: 20})}
        </div>
        <h3>这份编配</h3>
        <div className="wb-edit-grid">
          <div className="wb-edit-field" data-field="level"><span>难度</span>
            <div className="wb-edit-level" role="radiogroup" aria-label="难度">{[1, 2, 3, 4, 5].map(level =>
              <button type="button" key={level} role="radio" aria-checked={Number(form.level) === level} aria-label={`${level} 星`} onClick={() => onChange('level', level)}>
                <Star size={20} weight={level <= form.level ? 'fill' : 'regular'}/></button>)}<small>{form.level} 星</small></div></div>
          <div className="wb-edit-field"><span>转换作者</span><p className="wb-edit-author">{authorName || '登录后自动使用你的账号名'}</p></div>
        </div>
      </div>
      <footer className="wb-edit-foot">
        {saveState !== 'idle' && <SaveStatus state={saveState} onRetry={onRetry}/>}
        <button type="submit" className="coral-button"><CheckCircle size={17} weight="fill"/>完成</button>
      </footer>
    </form>
  </dialog>, document.body);
}

function VersionSwitcher({job, jobs, onOpen}) {
  const versions = familyVersions(job, jobs);
  const current = versionInfo(job);
  if (!versions.length) return null;
  return <section className="glass-panel" aria-labelledby="wb-versions-heading">
    <div className="wb-section-heading"><h2 id="wb-versions-heading"><Clock size={22}/>版本对照</h2>
      <span className="wb-note">当前：{current.name} · {current.label}</span></div>
    <div className="wb-download-list" role="group" aria-label="选择对照版本">
      {versions.map(version => {
        const info = versionInfo(version);
        const selected = version.id === job.id;
        return <button key={version.id} type="button" className={selected ? 'coral-button' : 'outline-button'}
          aria-pressed={selected} title={info.detail} onClick={() => { if (!selected) onOpen(version.id); }}>
          {selected && <CheckCircle size={16}/>}<strong>{info.name}</strong> · {info.label}{version.state !== 'done' && ` · ${STATE_LABEL[version.state] || version.state}`}
        </button>;
      })}
    </div>
    <p className="wb-note">{current.detail} 各版本分别保存，可随时切换试听。</p>
  </section>;
}

function ModelComparison({group, current, onSelect, busy, error, embellishment}) {
  const mark = run => <MakingStatus status={{missing: 'missing', queued: 'active', running: 'active', failed: 'failed'}[run.state]}/>;
  if (!group && !embellishment) return null;
  const inputs = group?.dettato_inputs || [];
  const showInputs = inputs.some(input => input.id === current);
  return <div className="wb-model-comparison">
    {group && <div className="wb-model-buttons" role="group" aria-label="对比吉他谱的转录模型">
      {group.models.map(run => {
        const selected = run.id === current;
        const restart = ['failed', 'cancelled'].includes(run.state);
        const label = run.state === 'missing' ? '生成此谱' : restart ? '重试' : run.state === 'done' ? '' : STATE_LABEL[run.state];
        return <button type="button" key={run.model} aria-pressed={selected} disabled={busy}
          className={selected ? 'coral-button' : 'outline-button'} onClick={() => { if (!selected || restart) onSelect(run); }}>
          {selected && <CheckCircle size={16}/>}<strong>{MODEL_NAMES[run.model]}</strong>{label && <small>{label}</small>}{mark(run)}
        </button>;
      })}
    </div>}
    {(showInputs || embellishment) && <div className="wb-comparison-controls">
      {showInputs && <div className="wb-dettato-inputs">
        <span>主旋律来源</span>
        <div className="tab-source" role="group" aria-label="切换 Dettato 主旋律来源">
          {inputs.map(input => {
            const selected = input.id === current;
            const retry = ['failed', 'cancelled'].includes(input.state);
            const status = retry ? '重试' : input.state === 'missing' ? '生成' : input.state === 'done' ? '' : STATE_LABEL[input.state];
            return <button type="button" key={input.mode} aria-pressed={selected} className={selected ? 'active' : ''} disabled={busy}
              onClick={() => { if (!selected || retry) onSelect(input); }}>{DETTATO_INPUTS[input.mode]}{status && ` · ${status}`}{mark(input)}</button>;
          })}
        </div>
      </div>}
      {embellishment && <div className="wb-dettato-inputs">
        <span>加花模型</span>
        <CustomSelect label="加花模型" className="tab-style wb-embellish" value={embellishment.value}
          onChange={embellishment.onChange} disabled={!!embellishment.busy}
          options={embellishment.options.map(option => {
            const name = option.label.replace(/ 加花$/, '');
            return {value: option.id, disabled: !option.ready && !option.key,
              status: option.ready ? 'ready' : option.key ? 'pending' : 'unavailable',
              title: option.ready ? '已生成' : option.key ? '未生成' : '缺少密钥',
              mark: <MakingStatus status={option.ready ? null : embellishment.busy?.id === option.id ? 'active' : 'missing'}/>,
              label: option.ready || option.key ? name : `${name}（缺少密钥）`};
          })}/>
        {embellishment.busy && <span className="tab-embellish-note" role="status">
          <CircleNotch size={14} className="wb-spin"/>{embellishment.busy.ready ? '正在载入…' : `正在请 ${embellishment.busy.label.replace(/ 加花$/, '')} 挑选加花，约需一分钟…`}</span>}
        {embellishment.error && !embellishment.busy && <span className="tab-embellish-note is-error" role="alert">{embellishment.error}</span>}
      </div>}
    </div>}
    {error && <p className="wb-error" role="alert">{error}</p>}
  </div>;
}

const isActiveJob = job => job.state === 'running' || job.state === 'queued';

const RECENT_PAGE = 6;
function RecentJobs({jobs, current, currentSourceJob, onOpen}) {
  // What is public comes from the catalogue, never from what this page remembers of a publish.
  const {songs, versions} = useCatalog();
  const inCatalog = video => {
    const id = video?.upload_id || video?.video_id, song = id && songs.find(item => item.source?.video_id === id);
    return song ? versions.filter(item => item.song_id === song.id).length : 0;
  };
  const list = useRef(null);
  // On desktop the panel matches the main column's height, so each page holds exactly the rows that fit:
  // no half-hidden entries and no empty gap above the pager. Row padding flexes between 2px and 8px, so a
  // large leftover gap squeezes in one more row and the rows always spread evenly down to the pager.
  // Stacked layouts keep the fixed page size and default padding.
  const [pageSize, setPageSize] = useState(RECENT_PAGE);
  const jobCount = jobs.length;
  useEffect(() => {
    const element = list.current;
    if (!element || typeof ResizeObserver === 'undefined') return undefined;
    const measure = () => {
      const style = getComputedStyle(element);
      const button = element.querySelector('button');
      if (style.overflowY !== 'auto' || !button) { element.style.removeProperty('--wb-recent-pad'); setPageSize(RECENT_PAGE); return; }
      const buttonStyle = getComputedStyle(button);
      // Content height excludes padding, so the measurement does not depend on the padding chosen below.
      const content = button.getBoundingClientRect().height - parseFloat(buttonStyle.paddingTop) - parseFloat(buttonStyle.paddingBottom);
      const gap = parseFloat(style.rowGap) || 0, height = element.clientHeight;
      const rows = Math.max(1, Math.floor((height + gap) / (content + 4 + gap)));
      // When every job fits on one page, space only the rows actually shown.
      const shown = Math.min(rows, jobCount);
      const pad = Math.min(8, Math.max(2, ((height - (shown - 1) * gap) / shown - content) / 2));
      element.style.setProperty('--wb-recent-pad', `${Math.floor(pad * 10) / 10}px`);
      setPageSize(rows);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [jobCount]);
  const pages = Math.max(1, Math.ceil(jobs.length / pageSize));
  const openIndex = jobs.findIndex(job => job.id === current || (currentSourceJob && job.id === currentSourceJob));
  const [page, setPage] = useState(() => Math.max(0, Math.floor(openIndex / pageSize)));
  // Opening another song (or a resize changing the page size) shows the page it is on; the list shrinking never leaves an empty page.
  useEffect(() => { if (openIndex >= 0) setPage(Math.floor(openIndex / pageSize)); }, [current, currentSourceJob, pageSize]);
  const shownPage = Math.min(page, pages - 1);
  if (!jobs.length) return null;
  return <section className="wb-recent glass-panel" aria-labelledby="wb-recent-heading">
    <h2 id="wb-recent-heading"><Clock size={22}/>最近的转换<small className="wb-recent-count">{jobs.length} 首</small></h2>
    <ul ref={list}>{jobs.slice(shownPage * pageSize, shownPage * pageSize + pageSize).map(job => {
      const stateLabel = STATE_LABEL[job.state] || job.state;
      const modelLabel = transcriberName(job);
      const mode = versionInfo(job) ? `${modelLabel} · ${versionInfo(job).name}` : modelLabel;
      const time = new Date(job.created_at * 1000).toLocaleString('zh-CN', {hour12: false});
      const isCurrent = job.id === current || (currentSourceJob && job.id === currentSourceJob);
      return <li key={job.id}><button type="button" className={isCurrent ? 'active' : ''} onClick={() => onOpen(job.id)}>
        <span className="wb-recent-thumb"><Cover video={job.video} className="wb-recent-cover"/>
          <span className={`wb-recent-status state-${job.state}`} title={stateLabel} aria-label={stateLabel}><StepIcon state={job.state} size={15}/></span></span>
        <span className="wb-recent-body">
          <strong>{job.video.suggestion?.title || job.video.title}</strong>
          <small>{mode}</small>
          <small>{time}{inCatalog(job.video) ? ` · 曲库已发布 ${inCatalog(job.video)} 版` : ''}</small>
        </span>
      </button></li>;
    })}</ul>
    {pages > 1 && <nav className="wb-recent-pager" aria-label="最近的转换分页">
      <button type="button" onClick={() => setPage(shownPage - 1)} disabled={shownPage === 0} aria-label="上一页"><CaretLeft size={14} weight="bold"/></button>
      <span aria-live="polite">第 {shownPage + 1} / {pages} 页</span>
      <button type="button" onClick={() => setPage(shownPage + 1)} disabled={shownPage >= pages - 1} aria-label="下一页"><CaretRight size={14} weight="bold"/></button>
    </nav>}
  </section>;
}

export default function Workbench({hash, onUnavailable}) {
  const account = useAccount();
  const query = params(hash);
  const [url, setUrl] = useState(query.get('url') || '');
  const [video, setVideo] = useState(null);
  const [videoState, setVideoState] = useState({busy: false, error: ''});
  const [uploading, setUploading] = useState(null);
  const [dragging, setDragging] = useState(false);
  // Same source switcher as AI 识谱: the link field starts open with a round upload button at its left;
  // the chosen side stretches and the other shrinks to a round switch. Uploading or dragging a file shows the drop zone.
  const [sourceMode, setSourceMode] = useState('link');
  const sourceView = uploading || dragging ? 'file' : sourceMode;
  const fileInput = useRef(null);
  const linkInput = useRef(null);
  const switchedSource = useRef(false);
  useEffect(() => { if (switchedSource.current && sourceMode === 'link') linkInput.current?.focus(); }, [sourceMode]);
  const switchSource = mode => { switchedSource.current = true; setSourceMode(mode); };
  const [health, setHealth] = useState(null);
  const [offline, setOffline] = useState('');
  const sourceRequest = useRef(null);
  const [instrument, setInstrument] = useState('guitar');
  // Defaults come from the admin console (via /health); a user's own pick is kept while it stays available.
  const [arranger, setArranger] = useState('claude-opus-5-5');
  const [device, setDevice] = useState('gcp');
  const arrangerPicked = useRef(false);
  const devicePicked = useRef(false);
  const pickArranger = value => { arrangerPicked.current = true; setArranger(value); };
  const pickDevice = value => { devicePicked.current = true; setDevice(value); };
  const [pianoMode, setPianoMode] = useState('solo');
  const [transcriber, setTranscriber] = useState('both');
  const [dettatoInput, setDettatoInput] = useState('mix-refined');
  const [relayKey, setRelayKey] = useState('');
  const [starting, setStarting] = useState(false);
  const [jobId, setJobId] = useState(query.get('job') || null);
  const [job, setJob] = useState(null);
  const [result, setResult] = useState(null);
  const [invite, setInvite] = useState(null);
  const [existing, setExisting] = useState(null);
  const [again, setAgain] = useState(false);
  const [sheet, setSheet] = useState(null);
  const [target, setTarget] = useState(null);
  const [sheetKey, setSheetKey] = useState(0);
  const [recent, setRecent] = useState([]);
  const [variant, setVariant] = useState({job: null, id: 'final', data: null, busy: null, error: ''});
  const resultJob = useRef(null);
  const [group, setGroup] = useState(null);
  const [compareBusy, setCompareBusy] = useState(false);
  const [compareError, setCompareError] = useState('');
  const [pollRevision, setPollRevision] = useState(0);
  const [saved] = useCloudState('favorites', []);
  const [checkins, setCheckins] = useCloudState('checkins', []);
  const [songMeta, setSongMeta] = useState(null);
  // Publish-form edits made in this visit, so switching the model or melody source never loses them while they save.
  const publishDrafts = useRef(new Map());
  // Scroll position to hold while switching the model or melody source of the song on show.
  const keepScroll = useRef(null);
  const [videoOutOfView, setVideoOutOfView] = useState(false);
  const videoCardRef = useRef(null);
  const scoreRef = useRef(null);
  const listening = useRef({bar: Math.max(0, (parseInt(query.get('bar'), 10) || 1) - 1)});
  const readyScores = useRef(new Map());
  const activeId = useRef(jobId);
  const lastDettato = useRef(null);

  const videoKey = video ? (video.video_id || video.upload_id || video.url || video.title) : '';
  useEffect(() => { setSongMeta(null); }, [videoKey]);
  useEffect(() => {
    const node = videoCardRef.current;
    if (!video || !node) { setVideoOutOfView(false); return undefined; }
    const check = () => setVideoOutOfView(node.getBoundingClientRect().bottom <= 12);
    check();
    if (typeof IntersectionObserver !== 'undefined') {
      const observer = new IntersectionObserver(
        ([entry]) => setVideoOutOfView(!entry.isIntersecting && entry.boundingClientRect.bottom <= 12),
        {threshold: 0}
      );
      observer.observe(node);
      return () => observer.disconnect();
    }
    window.addEventListener('scroll', check, {passive: true});
    return () => window.removeEventListener('scroll', check);
  }, [videoKey, !!video]);
  const jumpToVideo = useCallback(() => {
    const reduced = document.documentElement.dataset.reducedMotion === 'true' || window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    videoCardRef.current?.scrollIntoView({behavior: reduced ? 'auto' : 'smooth', block: 'center'});
  }, []);

  useEffect(() => { const previous = document.title; document.title = '转谱工作台 · 谱芽岛'; return () => { document.title = previous; }; }, []);
  const recentRequest = useRef(0);
  const refreshRecent = React.useCallback(async () => {
    const request = ++recentRequest.current;
    try {
      const data = await workbenchRequest('/jobs?limit=50');
      if (request === recentRequest.current) setRecent(data.items);
    } catch { /* Keep the last successful list while the service is unavailable. */ }
  }, []);
  const refreshHealth = async () => {
    try {
      setHealth(await workbenchRequest('/health'));
      setOffline('');
    } catch (error) {
      setOffline(error.message);
      return error;
    }
  };
  useEffect(() => {
    let active = true;
    const fromHash = window.location.hash;
    const hasSource = query.get('url') || query.get('upload') || query.get('job');
    refreshHealth().then(error => {
      if (active && !hasSource && !sourceRequest.current && error?.offline) {
        onUnavailable(fromHash, linkInput.current?.value || '', error.message);
      }
    });
    refreshRecent();
    return () => { active = false; };
  }, []);
  useEffect(() => {
    if (!health) return;
    const arrangers = health.arrangers || [];
    if (arrangers.length && (!arrangerPicked.current || !arrangers.some(item => item.id === arranger))) {
      setArranger((arrangers.find(item => item.default) || arrangers[0]).id);
    }
    const devices = health.devices || [];
    if (devices.length && (!devicePicked.current || !devices.some(item => item.id === device))) {
      setDevice((devices.find(item => item.default) || devices[0]).id);
    }
  }, [health]); // eslint-disable-line react-hooks/exhaustive-deps
  const hasActiveRecent = recent.slice(0, 8).some(item => ['queued', 'running'].includes(item.state));
  useEffect(() => {
    if (!hasActiveRecent) return undefined;
    let stopped = false, timer;
    const poll = async () => {
      await refreshRecent();
      if (!stopped) timer = setTimeout(poll, 4000);
    };
    timer = setTimeout(poll, 4000);
    return () => { stopped = true; clearTimeout(timer); };
  }, [hasActiveRecent, refreshRecent]);
  // The GPU computer may be switched on while the settings are open.
  const choosing = !!video && !job;
  useEffect(() => { if (!choosing) return undefined; const timer = setInterval(refreshHealth, 8000); return () => clearInterval(timer); }, [choosing]);

  const beginSourceRequest = () => {
    const request = {hash: window.location.hash};
    sourceRequest.current = request;
    setVideoState({busy: true, error: ''});
    return request;
  };
  const sourceIsCurrent = request => sourceRequest.current === request && window.location.hash === request.hash;
  const showSourceError = (error, request, link) => {
    setVideoState({busy: false, error: error.offline ? '' : error.message});
    if (error.offline) onUnavailable(request.hash, linkInput.current?.value ?? link, error.message);
  };
  const readSource = async (path, link) => {
    const request = beginSourceRequest();
    try {
      const info = await workbenchRequest(path);
      if (!sourceIsCurrent(request)) return;
      setVideo(info);
      setVideoState({busy: false, error: ''});
    } catch (error) {
      if (sourceIsCurrent(request)) showSourceError(error, request, link);
    }
  };
  const lookUp = text => {
    const value = (text ?? url).trim();
    if (!youtubeId(value)) { setVideoState({busy: false, error: '请粘贴 YouTube 单个视频的链接（例如 https://www.youtube.com/watch?v=…），或点「上传音频」选一个歌曲文件。'}); return; }
    resetForSource();
    const encoded = encodeURIComponent(value);
    setHashQuietly('url=' + encoded);
    void readSource('/video?url=' + encoded, value);
  };
  const resetForSource = () => {
    activeId.current = null; listening.current = {}; readyScores.current.clear();
    setGroup(null); setCompareError(''); setCompareBusy(false);
    setVideo(null); setJob(null); setJobId(null); setResult(null); setExisting(null); setAgain(false); setInvite(null); setTarget(null);
  };
  const upload = async file => {
    if (!file || uploading) return;
    resetForSource();
    const request = beginSourceRequest();
    setUploading({name: file.name, progress: 0});
    try {
      const info = await uploadAudio(file, progress => {
        if (sourceIsCurrent(request)) setUploading({name: file.name, progress});
      });
      if (!sourceIsCurrent(request)) return;
      setVideo(info); setUrl(''); setHashQuietly('upload=' + info.upload_id); setVideoState({busy: false, error: ''});
    } catch (error) {
      if (sourceIsCurrent(request)) showSourceError(error, request, url);
    } finally {
      if (sourceRequest.current === request) setUploading(null);
    }
  };
  const dropFile = event => {
    event.preventDefault(); setDragging(false);
    const file = event.dataTransfer?.files?.[0];
    if (file) upload(file);
  };
  useEffect(() => {
    if (!query.get('job')) {
      const link = query.get('url');
      const uploadId = query.get('upload');
      if (link) lookUp(link);
      else if (uploadId) void readSource('/uploads/' + encodeURIComponent(uploadId), '');
    }
    return () => { sourceRequest.current = null; };
  }, []);

  const start = async () => {
    setStarting(true);
    try {
      const signedIn = !!account.user && !account.user.isAnonymous;
      const ownerName = signedIn
        ? (account.user.displayName || account.user.providerData?.find(item => item.displayName)?.displayName || account.user.email?.split('@')[0] || '')
        : '';
      const created = await workbenchRequest('/jobs', {method: 'POST', body: JSON.stringify({
        ...(isUpload(video) ? {upload_id: video.upload_id} : {url: video.url}), instrument,
        ...(instrument === 'piano' ? {piano_mode: pianoMode, arranger, device: 'gcp'} : {transcriber, dettato_input: dettatoInput, arranger, device}),
        relay_key: relayKey || null, again,
        owner_uid: signedIn ? account.user.uid : null,
        owner_name: ownerName || null,
      })});
      setRelayKey('');
      if (created.reused) window.dispatchEvent(new CustomEvent('classroom:toast', {detail: {message: '这首歌已有相同的转换，已为你打开。', tone: 'info'}}));
      activeId.current = created.id;
      setJob(created); setJobId(created.id); setHashQuietly('job=' + created.id); refreshRecent();
    } catch (error) { setVideoState({busy: false, error: error.message}); }
    setStarting(false);
  };

  useEffect(() => {
    if (!jobId) return undefined;
    let stopped = false, timer;
    const poll = async () => {
      try {
        const current = await workbenchRequest('/jobs/' + jobId);
        if (stopped || activeId.current !== jobId) return;
        setJob(current);
        setGroup(current.comparison);
        // A song kept on screen while switching gives way once the new run turns out not to be finished.
        if (current.state !== 'done') { keepScroll.current = null; setResult(previous => previous && previous.job.id !== jobId ? null : previous); }
        if (keepScroll.current === null) setVideo(current.video);
        if (current.state === 'done') {
          const cached = readyScores.current.get(jobId);
          const data = cached && cached.job.finished_at === current.finished_at ? cached
            : await workbenchRequest(`/jobs/${jobId}/result`);
          if (!stopped && activeId.current === jobId) {
            readyScores.current.set(jobId, data); setResult(data); setVideo(data.video); refreshRecent();
          }
          return;
        }
        if (['failed', 'cancelled'].includes(current.state)) { refreshRecent(); return; }
      } catch (error) {
        if (!stopped) {
          if (error.status === 404) {
            window.dispatchEvent(new CustomEvent('classroom:toast', {detail: {message: error.message || '任务不存在。', tone: 'error'}}));
            window.location.hash = '';
            return;
          }
          setVideoState({busy: false, error: error.message});
        }
      }
      timer = setTimeout(poll, 1500);
    };
    poll();
    return () => { stopped = true; clearTimeout(timer); };
  }, [jobId, pollRevision]);

  useEffect(() => {
    if (!jobId || job?.state !== 'done') return undefined;
    const recheck = () => setPollRevision(value => value + 1);
    window.addEventListener('focus', recheck);
    return () => window.removeEventListener('focus', recheck);
  }, [jobId, job?.state]);

  const groupRoot = group?.root;
  const peerActive = group && [...group.models, ...(group.dettato_inputs || [])].some(run => run.id !== jobId && ['queued', 'running'].includes(run.state));
  useEffect(() => {
    if (!groupRoot || !peerActive || !job || ['queued', 'running'].includes(job.state)) return undefined;
    let stopped = false, timer;
    const poll = async () => {
      try {
        const update = await workbenchRequest(`/jobs/${jobId}/models`);
        if (!stopped) setGroup(update);
      } catch { /* Retry while the other model is running. */ }
      if (!stopped) timer = setTimeout(poll, 2500);
    };
    timer = setTimeout(poll, 1500);
    return () => { stopped = true; clearTimeout(timer); };
  }, [groupRoot, peerActive, job?.state, jobId]);

  // Opening a song brings its score into view; switching the model or melody source of the song on show keeps the reader where they are.
  useLayoutEffect(() => {
    if (!result) return undefined;
    if (keepScroll.current !== null) {
      if (result.job.id !== activeId.current) return undefined;
      const top = keepScroll.current;
      keepScroll.current = null;
      window.scrollTo({top, behavior: 'instant'});
      // The new score lays out after this render; hold the position through that first frame too.
      const frame = requestAnimationFrame(() => window.scrollTo({top, behavior: 'instant'}));
      return () => cancelAnimationFrame(frame);
    }
    const frame = requestAnimationFrame(() => scoreRef.current?.scrollIntoView({block: 'start'}));
    return () => cancelAnimationFrame(frame);
  }, [result?.job?.id]);

  // The embellishment version on show: the job's own result unless another one was picked for this job.
  const picked = result && variant.job === result.job.id ? variant : null;
  const shown = useMemo(() => result && (picked?.data || {tab: result.tab, check: result.check, embellish: result.embellish}),
    [result, picked?.data]);
  useEffect(() => { resultJob.current = result?.job.id ?? null; }, [result]);
  // Hand corrections belong to the version on show; listening, the summary and publishing use the corrected tab.
  const piano = isPiano(result?.job);
  const tabEdits = useTabEdits(piano ? null : result?.job.id, picked?.data ? picked.id : 'final');
  const editedTab = useMemo(() => shown && (piano ? shown.tab : applyEdits(shown.tab, tabEdits.edits)), [shown, piano, tabEdits.edits]);
  // Another kind of score or another difficulty. A difficulty that is not there yet is made once on the server.
  const choosePiano = async (mode, level = 'none', make = false, remake = false) => {
    const jobAt = result.job.id;
    const ready = result.piano_modes.find(item => item.id === mode)?.levels?.items.find(item => item.id === level)?.ready;
    const wanted = ready || make ? level : 'none';
    if (mode === result.piano_mode && wanted === 'none' && !remake) { setVariant({job: jobAt, id: mode, data: null, busy: null, error: ''}); return; }
    setVariant(current => ({...(current.job === jobAt ? current : {data: null}), job: jobAt, busy: mode, level: wanted, error: ''}));
    try {
      if (remake || (wanted !== 'none' && !ready)) {
        const levels = await workbenchRequest(`/jobs/${jobAt}/piano/${mode}/levels`, {method: 'POST', body: '{}'});
        if (resultJob.current !== jobAt) return;
        setResult(current => current?.job.id !== jobAt ? current
          : {...current, piano_modes: current.piano_modes.map(item => item.id === mode ? {...item, levels} : item)});
      }
      const data = wanted === 'none' && mode === result.piano_mode && !remake ? null : await workbenchRequest(`/jobs/${jobAt}/piano/${mode}?level=${wanted}`);
      if (resultJob.current === jobAt) setVariant({job: jobAt, id: mode, data, busy: null, error: ''});
    } catch (error) {
      if (resultJob.current === jobAt) setVariant(current => ({...current, busy: null, level: null, error: error.message}));
    }
  };
  const makeLevels = (mode, level) => choosePiano(mode, level, true, true);
  const chooseEmbellishment = async id => {
    const jobAt = result.job.id;
    const option = result.embellishments?.find(item => item.id === id);
    if (id === 'final') { setVariant({job: jobAt, id, data: null, busy: null, error: ''}); return; }
    setVariant(current => ({...(current.job === jobAt ? current : {id: 'final', data: null}), job: jobAt, busy: option, error: ''}));
    try {
      // A model version that is not ready yet is generated once on the server, then read like the others.
      const data = await workbenchRequest(`/jobs/${jobAt}/embellishments/${encodeURIComponent(id)}`, option?.ready ? {} : {method: 'POST'});
      if (resultJob.current !== jobAt) return;
      if (!option?.ready) {
        setResult(current => current?.job.id !== jobAt ? current
          : {...current, embellishments: current.embellishments.map(item => item.id === id ? {...item, ready: true} : item)});
      }
      setVariant({job: jobAt, id, data, busy: null, error: ''});
    } catch (error) {
      if (resultJob.current === jobAt) setVariant(current => ({...current, busy: null, error: error.message}));
    }
  };

  const pianoLevels = piano ? result.piano_modes.find(mode => mode.id === shown.tab.mode)?.levels : null;

  // The score on show: an accompaniment edition when that is what is played, else the tab with its hand corrections.
  const uid = account.user && !account.user.isAnonymous ? account.user.uid : null;
  const versions = useScoreVersions(result?.job.id || jobId, uid, [job?.state, group && [...group.models, ...(group.dettato_inputs || [])].map(run => run.state).join(),
    result?.embellishments?.filter(item => item.ready).length, result?.piano_modes?.map(mode => mode.levels?.items.filter(item => item.ready).length).join(), picked?.data?.version_id].join('|'));
  const resultId = result?.job.id;
  const onEdition = useCallback(edition => setSheet({job: resultId, edition}), [resultId]);
  const edition = !piano && sheet?.job === resultId ? sheet?.edition : null;
  const shownId = edition ? edition.tab?.version_id : picked?.data ? picked.data.version_id : result?.version_id;
  const publishTab = edition ? edition.tab : editedTab;
  const place = result && (piano ? {job_id: resultId, mode: shown.tab.mode, level: levelOf(shown.tab)}
    : edition ? {job_id: resultId, variant: 'final', style: edition.style} : {job_id: resultId, variant: picked?.data ? picked.id : 'final', style: null});
  const shownVersion = versions.items?.find(item => item.version_id && item.version_id === shownId) || (place && findVersion(versions.items, place));
  const publication = shownId ? versions.published?.get(shownId) : null;
  const waiting = reviewable(versions.items, versions.published, shownId);
  const editsLoading = !piano && !edition && ['idle', 'loading'].includes(tabEdits.status);
  const onPublished = async (record, label) => {
    const toast = message => window.dispatchEvent(new CustomEvent('classroom:toast', {detail: {message, tone: 'success'}}));
    const title = record.duplicate && !record.owned ? `「${label}」已由 ${record.publisherName} 发布` : `已发布「${label}」`;
    refreshRecent();
    const at = activeId.current;
    const fresh = await versions.refresh();
    const others = fresh ? reviewable(fresh.items, fresh.published, record.version_id) : [];
    if (others.length && activeId.current === at) setInvite({title, items: others});
    else toast(title);
  };

  // The previous song or version stays on screen while the one just opened loads.
  const switching = !!result && result.job.id !== jobId;
  const marks = useMemo(() => {
    if (!result?.rules_tab) return null;
    const map = new Map();
    for (const candidate of shown.embellish.candidates) {
      if (!candidate.kept) continue;
      for (const index of candidate.events) {
        const event = result.rules_tab.events[index];
        if (event) map.set(`${event.step}:${event.string}`, candidate.kind);
      }
    }
    return map;
  }, [result, shown]);

  // preservePosition keeps the listening bar (same song, other model or melody source); keepPlace keeps the page where it is.
  const openJob = (id, preservePosition = false, keepPlace = preservePosition) => {
    if (activeId.current === id) return;
    activeId.current = id;
    const holding = keepPlace && !!result;
    if (!preservePosition) { listening.current = {}; readyScores.current.clear(); if (!holding) setGroup(null); }
    const cached = readyScores.current.get(id);
    setCompareError(''); setCompareBusy(false); setVideoState({busy: false, error: ''});
    keepScroll.current = holding ? window.scrollY : null;
    // While held, the current song stays on screen (dimmed) until the other one arrives, so the page never collapses.
    if (!(holding && !cached)) {
      setVideo(cached?.video || null); setResult(cached || null);
      setJob(cached?.job || null);
    }
    setJobId(id);
    setHashQuietly('job=' + id + (listening.current.bar ? '&bar=' + (listening.current.bar + 1) : ''));
  };
  // Opens one score of the song: its job first if it belongs to another one, then the version itself.
  const openVersion = next => {
    setTarget(next);
    if (next.job_id !== activeId.current) openJob(next.job_id);
  };
  useEffect(() => {
    if (!target || !result || result.job.id !== target.job_id || activeId.current !== target.job_id) return;
    setTarget(null);
    if (target.mode) void choosePiano(target.mode, target.level || 'none');
    else {
      listening.current = {...listening.current, source: target.style ? 'accompaniment' : 'tab', style: target.style || 'auto'};
      setSheetKey(value => value + 1);
      void chooseEmbellishment(target.style ? 'final' : target.variant || 'final');
    }
    scoreRef.current?.scrollIntoView({block: 'start'});
  }, [target, result]);
  // A link that already has a conversion or public scores says so beside the settings.
  useEffect(() => {
    if (!video || isUpload(video) || jobId) { setExisting(null); return undefined; }
    const controller = new AbortController();
    Promise.allSettled([workbenchRequest('/source?url=' + encodeURIComponent(video.url), {signal: controller.signal}),
      readPublications('youtube', video.video_id, {signal: controller.signal})]).then(([source, catalog]) => {
      if (!controller.signal.aborted) setExisting({job: source.value?.done || source.value?.active || null, done: !!source.value?.done, song: catalog.value?.song || null, versions: catalog.value?.versions?.length || 0});
    });
    return () => controller.abort();
  }, [videoKey, jobId]);
  useEffect(() => {
    const requested = params(hash).get('job');
    if (requested && requested !== activeId.current) openJob(requested);
  }, [hash]);
  const selectModel = async run => {
    const inputs = group?.dettato_inputs || [];
    if (run.model === 'muscriptor-large' && inputs.some(input => input.id === jobId)) lastDettato.current = jobId;
    if (run.model === 'dettato') run = inputs.find(input => input.id && input.id === lastDettato.current) || run;
    if (run.id && !['failed', 'cancelled'].includes(run.state)) { openJob(run.id, true); return; }
    const selected = activeId.current;
    setCompareBusy(true); setCompareError('');
    try {
      const path = run.mode ? `dettato/${run.mode}` : `models/${run.model}`;
      const next = await workbenchRequest(`/jobs/${selected}/${path}`, {method: 'POST'});
      if (activeId.current !== selected) return;
      if (next.id === selected) { setJob(next); setPollRevision(n => n + 1); }
      else openJob(next.id, true);
      refreshRecent();
    } catch (error) { if (activeId.current === selected) setCompareError(error.message); }
    finally { if (activeId.current === selected) setCompareBusy(false); }
  };
  const rememberListening = useCallback(value => {
    const previousBar = listening.current.bar || 0;
    listening.current = value;
    if (activeId.current && previousBar !== value.bar) {
      setHashQuietly('job=' + activeId.current + (value.bar ? '&bar=' + (value.bar + 1) : ''));
    }
  }, []);
  const embellishment = result?.embellishments?.length > 1
    ? {options: result.embellishments, value: picked?.id || 'final', busy: picked?.busy, error: picked?.error, onChange: chooseEmbellishment}
    : null;
  const comparison = <ModelComparison group={group} current={jobId} onSelect={selectModel} busy={compareBusy} error={compareError} embellishment={embellishment}/>;
  const cancel = () => workbenchRequest(`/jobs/${jobId}/cancel`, {method: 'POST'}).catch(error => setVideoState({busy: false, error: error.message}));
  const home = () => { window.location.hash = ''; };
  const search = text => { window.location.hash = 'scores?q=' + encodeURIComponent((text || '').trim()); };
  const openFromHeader = value => { sessionStorage.setItem('classroom.pendingHomeAction', JSON.stringify({action: 'open', value})); home(); };
  const community = category => { sessionStorage.setItem('classroom.pendingHomeAction', JSON.stringify({action: 'community', value: category})); home(); };
  const activeCount = recent.filter(isActiveJob).length;
  const doneCount = recent.filter(item => item.state === 'done' && !item.dettato_source_job).length;
  const running = job && ['queued', 'running'].includes(job.state);
  const hasSide = Boolean(jobId || job || recent.length > 0);

  return <>
    <PageHeader>
    <ClassroomHeader assets={assets} isSearchPage savedCount={saved.length} onHome={home} onResults={search} onCommunity={community} onOpen={openFromHeader}
      checkedIn={checkins.includes(localDay())} onCheckIn={() => setCheckins(items => [...new Set([...items, localDay()])].slice(-1000))}/>
    </PageHeader>
    <main className="workbench-page">
      {/* Same artwork, heading, note and search-panel geometry as the home and AI 识谱 heroes. */}
      <section className="hero library-home-hero wb-home-hero" aria-labelledby="wb-title">
        <div className="hero-art-frame">
          <img className="hero-art" src={assets + 'hero-classroom-v3.png'} alt="" aria-hidden="true"/>
        </div>
        <div className="hero-content">
          <div className="hero-heading">
            <MusicNotes className="hero-note-decoration" size={42} weight="duotone" aria-hidden="true"/>
            <Heart className="hero-heart-decoration" size={24} aria-hidden="true"/>
            <h1 id="wb-title"><span className="hero-title-lead">转谱工作台，</span><span className="hero-title-end">边听原曲<em>边改乐谱</em></span></h1>
            <div className="hero-promises">{PROMISES.map(text => <span key={text}><CheckCircle size={20} weight="bold"/>{text}</span>)}</div>
          </div>
          <aside className="learning-note wb-status-note" aria-label="工作台状态">
            <h2>工作台小记：<Heart size={20}/></h2>
            <p className={offline ? 'is-off' : ''}>{offline ? <Warning size={18}/> : <CheckSquare size={18}/>}本机服务：{offline ? '未连接' : health ? '已连接' : '检测中…'}</p>
            <p><CheckSquare size={18}/>进行中任务：{activeCount} 个</p>
            <p><CheckSquare size={18}/>已完成转谱：{doneCount} 首</p>
            <p><CheckSquare size={18}/>歌曲最长 10 分钟</p>
          </aside>

          <section className="search-panel wb-panel" aria-label="读取视频链接或上传音频">
            <h2><Sparkle size={30} weight="duotone"/>读取一首歌，开始转成吉他谱或钢琴谱</h2>
            <div className="hot-search wb-flow-chips"><b><ListChecks size={18} weight="duotone"/>转谱流程：</b>
              <ol aria-label="工作流程">{FLOW.map(({title}, i) => <li key={title}><i>{i + 1}</i>{title}</li>)}</ol></div>
            <div className="tp-source wb-source" data-view={sourceView}
              onDragOver={event => { if ([...(event.dataTransfer?.types || [])].includes('Files')) { event.preventDefault(); setDragging(true); } }}
              onDragLeave={event => { if (!event.currentTarget.contains(event.relatedTarget)) setDragging(false); }} onDrop={dropFile}>
              <div className="tp-slot tp-slot-file">
                <button type="button" className={`tp-drop${dragging ? ' is-dragging' : ''}${uploading ? ' is-busy' : ''}${sourceView === 'link' ? ' is-compact' : ''}`}
                  disabled={!!uploading || (videoState.busy && sourceView === 'file')} aria-describedby="wb-source-hint"
                  aria-label={sourceView === 'link' ? '改用上传音频' : undefined} title={sourceView === 'link' ? '改用上传音频' : undefined}
                  onClick={() => { if (sourceView === 'link') switchSource('file'); else fileInput.current?.click(); }}>
                  {uploading ? <>
                    <span className="tp-drop-icon" aria-hidden="true"><CircleNotch size={20} className="tp-spin"/></span>
                    <span className="tp-drop-text" role="status"><b>{uploading.progress < 1 ? `正在上传 ${Math.round(uploading.progress * 100)}%` : '正在解码音频…'}</b><small>{uploading.name}</small></span>
                    <span className="tp-progress" role="progressbar" aria-label="上传进度" aria-valuenow={Math.round(uploading.progress * 100)} aria-valuemin={0} aria-valuemax={100}><i style={{width: `${Math.round(uploading.progress * 100)}%`}}/></span>
                  </> : <>
                    <span className="tp-drop-icon" aria-hidden="true"><UploadSimple size={20} weight="bold"/></span>
                    {sourceView === 'file' && <>
                      <span className="tp-drop-text"><b>{dragging ? '松开鼠标，上传这首歌' : '把歌曲文件拖到这里'}</b><small>或点击从电脑里选择</small></span>
                      <span className="coral-button tp-drop-button">选择文件</span>
                    </>}
                  </>}
                </button>
              </div>
              <div className="tp-slot tp-slot-link">
                {sourceView === 'link' ? <form className="search-form tp-link" onSubmit={event => { event.preventDefault(); lookUp(); }}>
                  <YoutubeLogo size={21} weight="duotone"/>
                  <input ref={linkInput} value={url} onChange={event => setUrl(event.target.value)}
                    placeholder="粘贴 YouTube 视频链接 https://www.youtube.com/watch?v=…" aria-label="YouTube 视频链接" inputMode="url"/>
                  <button type="submit" className="coral-button" disabled={videoState.busy}>{videoState.busy ? <CircleNotch size={18} className="wb-spin"/> : null}读取</button>
                </form> : <button type="button" className="tp-link-toggle is-compact" disabled={!!uploading}
                  onClick={() => switchSource('link')} aria-label="改用视频链接" title="改用视频链接">
                  <span className="tp-drop-icon" aria-hidden="true"><YoutubeLogo size={20} weight="duotone"/></span>
                </button>}
              </div>
            </div>
            <input ref={fileInput} type="file" accept={AUDIO_ACCEPT} hidden onChange={event => { upload(event.target.files?.[0]); event.target.value = ''; }}/>
            <p className="search-help" id="wb-source-hint">YouTube 单个视频或 MP3 / FLAC / M4A / 酷狗 KGM 文件 · 最长 10 分钟 · 可直接拖入</p>
          </section>
        </div>
      </section>
      <div className="wb-shell">
        {videoState.error && <p className="wb-error wb-banner" role="alert"><Warning size={18}/>{videoState.error}</p>}
        <div className={`wb-columns${hasSide ? '' : ' is-centered'}`}>
          <div className={`wb-main${switching ? ' is-switching' : ''}`} aria-busy={switching || undefined}>
            {video && <VideoCard video={video} cardRef={videoCardRef}>{result ? (publication
              ? <div key={`published-${shownId}`} className="wb-song-published wb-stage-enter" role="status"><CheckCircle size={26} weight="fill"/>
                <div><strong>已发布「{shownVersion?.label || publication.subtitle}」</strong><p>转换作者：{publisherLabel(publication, account.user)}。{waiting.length > 0 && `这首歌还有 ${waiting.length} 个版本等待审核。`}</p></div>
                {waiting.length > 0 && <button type="button" className="outline-button" onClick={() => setInvite({title: `已发布「${shownVersion?.label || publication.subtitle}」`, items: waiting})}>审核其他版本</button>}
                <button type="button" className="coral-button" onClick={() => window.dispatchEvent(new CustomEvent('classroom:open-song', { detail: { id: publication.song_id } }))}>查看曲谱</button></div>
              : publishTab ? <PublishForm key={`${resultId}-${shownId || (piano ? pianoName(shown.tab) : picked?.id || 'final')}`} result={{...result, ...(edition ? {} : {embellish: shown.embellish}), tab: publishTab, levels: pianoLevels}}
                versionId={shownId} versionLabel={shownVersion?.label} singStyle={edition?.style} edited={!!publishTab.edited} drafts={publishDrafts} onPublished={onPublished} onSongMetaChange={setSongMeta}
                waiting={switching || picked?.busy ? '正在打开所选版本…' : editsLoading ? '正在载入你对这份谱的修改…' : ''}/>
              : <p className="wb-note" role="status">正在准备弹唱伴奏谱面…</p>) : null}</VideoCard>}
            {video && !jobId && existing && (existing.job || existing.versions > 0) && <section className="wb-existing glass-panel" aria-label="已有的谱面">
              <p>{existing.versions > 0 && `这首歌在曲库已发布 ${existing.versions} 个版本。`}{existing.job && (existing.done ? '已有完成的转换，可以直接试听、审核和发布。' : '已有转换正在进行，可以直接查看进度。')}</p>
              {existing.versions > 0 && <button type="button" className="outline-button" onClick={() => window.dispatchEvent(new CustomEvent('classroom:open-song', {detail: {id: existing.song.id}}))}>查看曲库版本</button>}
              {existing.job && <button type="button" className="coral-button" onClick={() => openJob(existing.job)}>{existing.done ? '打开已有谱面' : '查看进度'}</button>}
              {existing.job && <label><input type="checkbox" checked={again} onChange={event => setAgain(event.target.checked)}/>仍要重新转换一份</label>}
            </section>}
            {video && !jobId && <OptionsCard health={health} instrument={instrument} setInstrument={setInstrument} pianoMode={pianoMode} setPianoMode={setPianoMode} device={device} setDevice={pickDevice} transcriber={transcriber} setTranscriber={setTranscriber} dettatoInput={dettatoInput} setDettatoInput={setDettatoInput} arranger={arranger} setArranger={pickArranger}
              relayKey={relayKey} setRelayKey={setRelayKey} onStart={start} starting={starting} disabled={!video.allowed || !!offline}/>}
            {!result && job && <Progress job={job} onCancel={!job.owner_uid || job.owner_uid === uid ? cancel : null}/>}
            {result && (piano ? <PianoSummary result={{...result, ...shown}} levels={pianoLevels} level={levelOf(shown.tab)} busy={!!picked?.busy} onRemake={() => makeLevels(shown.tab.mode, levelOf(shown.tab))}/> : <Summary key={`summary-${result.job.id}`} result={{...result, ...shown, tab: editedTab}}/>)}
            {job && !running && job.state !== 'done' && video && <button type="button" className="outline-button wb-retry" onClick={() => { activeId.current = null; listening.current = {}; readyScores.current.clear(); setGroup(null); setJob(null); setJobId(null); setHashQuietly(isUpload(video) ? 'upload=' + video.upload_id : 'url=' + encodeURIComponent(video.url)); }}>重新设置并开始</button>}
            {!video && !jobId && !videoState.busy && <section className="wb-start-panel glass-panel" aria-labelledby="wb-start-title">
              <div className="section-heading wb-start-head"><h2 id="wb-start-title"><Guitar size={28} weight="duotone"/>从一首喜欢的歌开始</h2>
                <a className="more-scores" href="#transcribe">了解 AI 识谱<ArrowRight size={14}/></a></div>
              <ol className="wb-start-steps">{FLOW.map(({Icon, title, text}, index) => <li key={title}>
                <span className="wb-start-icon"><Icon size={24} weight="duotone"/></span>
                <span><b>{index + 1}. {title}</b><small>{text}</small></span>
              </li>)}</ol>
              <div className="wb-start-notes">
                <p><YoutubeLogo size={18} weight="duotone"/>粘贴最长 10 分钟的 YouTube 单个视频链接，或把歌曲文件直接拖到上方输入框。</p>
                <p><FileAudio size={18} weight="duotone"/>支持 MP3 / FLAC / M4A / WAV，以及酷狗 KGM / KGMA / VPR（v2 / v3；KGG / v5 需先用原设备密钥转换）。</p>
                {recent.length > 0 && <p><VinylRecord size={18} weight="duotone"/>也可以从右侧「最近的转换」直接打开一首转好的歌，继续试听和修改。</p>}
              </div>
            </section>}
          </div>
          <aside className="wb-side"><RecentJobs jobs={[...recent].filter(item => !item.dettato_source_job).sort((a, b) => Number(isActiveJob(b)) - Number(isActiveJob(a)))} current={jobId} currentSourceJob={job?.dettato_source_job} onOpen={id => openJob(id, false, true)}/></aside>
        </div>
        {!result && group && <section className="wb-tab glass-panel"><h2><Guitar size={24}/>吉他谱对比</h2>{comparison}</section>}
        {!result && <VersionSwitcher job={job} jobs={recent} onOpen={id => openJob(id, false, true)}/>}
        {result && <div className={`wb-result${switching ? ' is-switching' : ''}`} aria-busy={switching || undefined}>
          <section ref={scoreRef} tabIndex={-1} className="wb-tab glass-panel" aria-labelledby="wb-tab-heading">
            <h2 id="wb-tab-heading">{piano ? <PianoKeys size={24}/> : <Guitar size={24}/>}{piano ? '双手钢琴谱' : '吉他谱对比'} <small>点击小节跳播，按住拖动可选段试听</small></h2>
            {piano ? <PianoModes modes={result.piano_modes} value={shown.tab.mode} busy={picked?.busy} error={picked?.error} onChange={mode => choosePiano(mode, levelOf(shown.tab))}/> : comparison}
            {result.analysis.dettato_vocal_pass && <p className="wb-comparison-note">
              {result.analysis.dettato_vocal_pass.lead_notes ? `人声主旋律 ${result.analysis.dettato_vocal_pass.lead_notes} 个音，含原曲混音核实补回的 ${result.analysis.dettato_vocal_pass.added_from_mix} 个音。` : '这段录音没有检测到可靠的主唱音符，谱面沿用原曲的器乐旋律。'}
            </p>}
            {result.analysis.vocal_refined && <p className="wb-comparison-note">
              分离精修：主旋律 {result.analysis.vocal_refined.lead_notes} 个音（分离人声 RMVPE + 能量谷拆音{result.analysis.vocal_refined.used_peer_ensemble ? ' · 伴奏交叉核对' : ''}）
              {result.analysis.harmony_refined?.used_audio_chroma ? `；伴奏音频融合和弦${result.analysis.harmony_refined.non_diatonic_chords?.length ? `（含借用/转调：${result.analysis.harmony_refined.non_diatonic_chords.slice(0, 6).join(' / ')}）` : ''}` : ''}。
            </p>}
            {result.analysis.model_review?.reference_edit_count > 0 && <p className="wb-comparison-note">{transcriberName(result.job)} {versionInfo(result.job)?.name} 包含 {result.analysis.model_review.reference_edit_count} 处人工参考修正。</p>}
            {piano ? <PianoSheet key={`${result.job.id}-${shown.tab.mode}`} score={shown.tab} levels={pianoLevels && {items: pianoLevels.items.map(item => ({...item, mark: <MakingStatus status={picked?.level === item.id && !item.ready ? 'active' : item.ready ? null : 'missing'}/>})), value: levelOf(shown.tab), busy: picked?.level}}
              onLevelChange={level => { if (level !== levelOf(shown.tab)) choosePiano(shown.tab.mode, level, true); }} visibleRows={3} title={result.video.suggestion?.title} artist={result.video.suggestion?.artist}
              audioUrl={result.files.audio ? workbenchFile(result.job.id, 'audio') : null} initialListening={listening.current} onListeningChange={rememberListening}/>
            : <TabSheet key={`${result.job.id}-${sheetKey}`} onEdition={onEdition} jobId={result.job.id} tab={editedTab} marks={marks} editor={tabEdits} visibleRows={4}
              audioUrl={result.files.audio ? workbenchFile(result.job.id, 'audio') : null} title={result.video.suggestion?.title}
              initialListening={listening.current} onListeningChange={rememberListening}/>}
          </section>
          <VersionSwitcher job={job} jobs={result.versions || recent} onOpen={id => openJob(id, false, true)}/>
          <Downloads job={result.job} level={piano ? levelOf(shown.tab) : 'none'} files={piano ? {...result.files, ...picked?.data?.files} : result.files}/>
        </div>}
      </div>
    </main>
    <ClassroomFooter onOpen={openFromHeader} onScores={() => search('')} onCommunity={community}/>
    <SongIsland visible={videoOutOfView} video={video} songMeta={songMeta} job={job} published={publication} onJumpTop={jumpToVideo}/>
    <PublishedDialog invite={invite} onOpen={openVersion} onClose={() => setInvite(null)} fallback={scoreRef}/>
  </>;
}
