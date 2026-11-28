import React, { useEffect, useRef, useState } from 'react';
import { ArrowRight, CaretRight, CheckCircle, CheckSquare, CircleNotch, FileAudio, Guitar, Headphones, Heart, LockKey, MusicNotes, Sparkle, UploadSimple, Warning, YoutubeLogo } from '@phosphor-icons/react';
import { ClassroomHeader } from './ClassroomHeader.jsx';
import { PageHeader } from './PageLayout.jsx';
import { ClassroomFooter } from './ClassroomFooter.jsx';
import { useCloudState, localDay } from './useCloudState.js';
import { AUDIO_ACCEPT, uploadAudio, youtubeId } from './workbench-api.js';
import './transcribe-page.css';

// "AI 识谱" on the home page: one place to hand over a song, by file or by link. The upload happens here;
// choosing instrument and models, transcribing, listening and publishing continue in the workbench.
const assets = import.meta.env.BASE_URL + 'assets/';
const FORMATS = ['MP3', 'FLAC', 'M4A', 'WAV', 'OGG', 'APE', 'KGM', 'KGMA', 'VPR'];
const STEPS = [
  {Icon: UploadSimple, title: '上传歌曲', text: '拖入文件或粘贴链接'},
  {Icon: Guitar, title: '选择乐器', text: '吉他指弹 · 加花模型'},
  {Icon: Sparkle, title: 'AI 转谱', text: '云端 GPU 转录与编配'},
  {Icon: Headphones, title: '试听发布', text: '对照原曲检查后发布'},
];
const PROMISES = ['上传即可识谱', '云端 GPU 转录', '对照原曲修改'];
const TIPS = ['歌曲最长 10 分钟', '文件 300 MB 以内', '自动读取歌名与封面', '转好后可试听再发布'];
const hasFiles = event => [...(event.dataTransfer?.types || [])].includes('Files');

export default function TranscribePage() {
  const [saved] = useCloudState('favorites', []);
  const [checkins, setCheckins] = useCloudState('checkins', []);
  const [upload, setUpload] = useState(null);
  const [error, setError] = useState('');
  const [link, setLink] = useState('');
  const [dragging, setDragging] = useState(false);
  // 'split' shows file and link side by side; 'file' or 'link' stretches that one and keeps the other small.
  const [mode, setMode] = useState('split');
  const fileInput = useRef(null);
  const linkInput = useRef(null);
  const dragDepth = useRef(0);
  const view = upload || dragging ? 'file' : mode;

  useEffect(() => { if (mode === 'link') linkInput.current?.focus(); }, [mode]);
  const chooseFile = () => {
    if (view === 'link') { setMode('file'); return; }
    setMode('file'); fileInput.current?.click();
  };

  useEffect(() => { const previous = document.title; document.title = 'AI 识谱 · 谱芽岛'; return () => { document.title = previous; }; }, []);

  const send = async file => {
    if (!file || upload) return;
    setError(''); setUpload({name: file.name, progress: 0});
    try {
      const info = await uploadAudio(file, progress => setUpload({name: file.name, progress}));
      setUpload({name: file.name, progress: 1, done: true});
      window.location.hash = 'workbench?upload=' + info.upload_id;
    } catch (failure) {
      setUpload(null); setError(failure.message);
    }
  };
  const openLink = event => {
    event.preventDefault();
    const value = link.trim();
    if (!youtubeId(value)) { setError('请粘贴 YouTube 单个视频的链接，例如 https://www.youtube.com/watch?v=…'); return; }
    window.location.hash = 'workbench?url=' + encodeURIComponent(value);
  };

  // The whole page accepts a dropped file, not only the drop zone.
  useEffect(() => {
    const enter = event => { if (hasFiles(event)) { event.preventDefault(); dragDepth.current += 1; setDragging(true); } };
    const over = event => { if (hasFiles(event)) event.preventDefault(); };
    const leave = () => { dragDepth.current = Math.max(0, dragDepth.current - 1); if (!dragDepth.current) setDragging(false); };
    const drop = event => {
      if (!hasFiles(event)) return;
      event.preventDefault(); dragDepth.current = 0; setDragging(false); setMode('file');
      send(event.dataTransfer.files?.[0]);
    };
    window.addEventListener('dragenter', enter); window.addEventListener('dragover', over);
    window.addEventListener('dragleave', leave); window.addEventListener('drop', drop);
    return () => {
      window.removeEventListener('dragenter', enter); window.removeEventListener('dragover', over);
      window.removeEventListener('dragleave', leave); window.removeEventListener('drop', drop);
    };
  });

  const home = () => { window.location.hash = ''; };
  const search = text => { window.location.hash = 'scores?q=' + encodeURIComponent((text || '').trim()); };
  const openFromHeader = value => { sessionStorage.setItem('classroom.pendingHomeAction', JSON.stringify({action: 'open', value})); home(); };
  const community = category => { sessionStorage.setItem('classroom.pendingHomeAction', JSON.stringify({action: 'community', value: category})); home(); };
  const percent = Math.round((upload?.progress || 0) * 100);

  return <>
    <PageHeader>
      <ClassroomHeader assets={assets} isSearchPage savedCount={saved.length} onHome={home} onResults={search} onCommunity={community} onOpen={openFromHeader}
        checkedIn={checkins.includes(localDay())} onCheckIn={() => setCheckins(items => [...new Set([...items, localDay()])].slice(-1000))}/>
    </PageHeader>
    <main className={`transcribe-page${dragging ? ' is-dragging' : ''}`}>
      {/* Same artwork, heading, note and panel geometry as the home and score-library heroes, so arriving here
          from home only swaps the words and the panel's controls. */}
      <section className="hero library-home-hero tp-hero" aria-labelledby="tp-title">
        <div className="hero-art-frame">
          <img className="hero-art" src={assets + 'hero-classroom-v3.png'} alt="" aria-hidden="true"/>
        </div>
        <div className="hero-content">
          <div className="hero-heading">
            <MusicNotes className="hero-note-decoration" size={42} weight="duotone" aria-hidden="true"/>
            <Heart className="hero-heart-decoration" size={24} aria-hidden="true"/>
            <h1 id="tp-title"><span className="hero-title-lead">AI 识谱，</span><span className="hero-title-end">把喜欢的歌<em>变成吉他谱</em></span></h1>
            <div className="hero-promises">{PROMISES.map(text => <span key={text}><CheckCircle size={20} weight="bold"/>{text}</span>)}</div>
          </div>
          <aside className="learning-note">
            <h2>转谱前看一看：<Heart size={20}/></h2>
            {TIPS.map(text => <p key={text}><CheckSquare size={18}/>{text}</p>)}
          </aside>

          <section className="search-panel tp-panel" aria-label="上传歌曲或粘贴链接">
            <h2><Sparkle size={30} weight="duotone"/>上传歌曲，AI 帮你转成吉他谱</h2>
            <div className="hot-search tp-formats"><b><FileAudio size={18} weight="duotone"/>支持格式：</b>{FORMATS.map(name => <span key={name}>{name}</span>)}</div>
            {/* File and link share one row: both start at half width; the chosen one stretches and the other
                shrinks to a round button that switches back. A file dragged over the page always takes the row. */}
            <div className="tp-source" data-view={view}>
              <div className="tp-slot tp-slot-file">
                <button type="button" className={`tp-drop${dragging ? ' is-dragging' : ''}${upload ? ' is-busy' : ''}${view === 'link' ? ' is-compact' : ''}`} disabled={!!upload}
                  onClick={chooseFile} aria-describedby="tp-drop-hint" aria-label={view === 'link' ? '改用上传文件' : undefined} title={view === 'link' ? '改用上传文件' : undefined}>
                  {upload ? <>
                    <span className="tp-drop-icon" aria-hidden="true">{upload.done ? <CheckCircle size={20} weight="fill"/> : <CircleNotch size={20} className="tp-spin"/>}</span>
                    <span className="tp-drop-text"><b>{upload.done ? '上传完成，正在打开转谱工作台…' : upload.progress < 1 ? `正在上传 ${percent}%` : '正在读取音频…'}</b><small>{upload.name}</small></span>
                    <span className="tp-progress" role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}><i style={{width: `${percent}%`}}/></span>
                  </> : <>
                    <span className="tp-drop-icon" aria-hidden="true"><UploadSimple size={20} weight="bold"/></span>
                    {view === 'split' && <span className="tp-drop-text"><b>上传歌曲文件</b><small>拖入或点击选择</small></span>}
                    {view === 'file' && <>
                      <span className="tp-drop-text"><b>{dragging ? '松开鼠标，上传这首歌' : '把歌曲文件拖到这里'}</b><small>或点击从电脑里选择</small></span>
                      <span className="coral-button tp-drop-button">选择文件</span>
                    </>}
                  </>}
                </button>
              </div>
              <div className="tp-slot tp-slot-link">
                {view === 'link' ? <form className="search-form tp-link" onSubmit={openLink}>
                  <YoutubeLogo size={21} weight="duotone"/>
                  <input ref={linkInput} value={link} onChange={event => { setLink(event.target.value); setError(''); }}
                    onKeyDown={event => { if (event.key === 'Escape' && !link.trim()) { event.preventDefault(); setMode('split'); } }}
                    placeholder="粘贴 YouTube 视频链接 https://www.youtube.com/watch?v=…" aria-label="YouTube 视频链接" inputMode="url"/>
                  <button type="submit" className="coral-button">读取</button>
                </form> : <button type="button" className={`tp-link-toggle${view === 'file' ? ' is-compact' : ''}`} disabled={!!upload}
                  onClick={() => setMode('link')} aria-label={view === 'file' ? '改用视频链接' : undefined} title={view === 'file' ? '改用视频链接' : undefined}>
                  <span className="tp-drop-icon" aria-hidden="true"><YoutubeLogo size={20} weight="duotone"/></span>
                  {view === 'split' && <span className="tp-drop-text"><b>粘贴视频链接</b><small>YouTube 单个视频</small></span>}
                </button>}
              </div>
            </div>
            <input ref={fileInput} type="file" accept={AUDIO_ACCEPT} hidden onChange={event => { send(event.target.files?.[0]); event.target.value = ''; }}/>
            {error && <p className="tp-error" role="alert"><Warning size={16} weight="fill"/>{error}</p>}
            <p className="search-help" id="tp-drop-hint">最长 10 分钟 · 300 MB 以内 · 文件可以直接拖到页面任意位置</p>
          </section>
        </div>
      </section>

      <div className="content-shell tp-content">
        <section className="glass-panel tp-guide" aria-labelledby="tp-steps-title">
          <div className="section-heading"><h2 id="tp-steps-title"><MusicNotes size={30} weight="duotone"/>识谱流程</h2>
            <a className="more-scores" href="#workbench">打开转谱工作台<CaretRight size={14}/></a></div>
          <ol className="tp-steps">{STEPS.map(({Icon, title, text}, index) => <li key={title}>
            <span className="tp-step-icon"><Icon size={24} weight="duotone"/></span>
            <span><b>{index + 1}. {title}</b><small>{text}</small></span>
            {index < STEPS.length - 1 && <ArrowRight className="tp-step-arrow" size={16} aria-hidden="true"/>}
          </li>)}</ol>
          <div className="tp-notes">
            <p><Guitar size={18} weight="duotone"/>目前支持吉他指弹六线谱：保留原曲旋律，加入低音、分解和弦与击勾滑等技巧，钢琴和尤克里里即将上线。</p>
            <p><Headphones size={18} weight="duotone"/>转好的谱子会保存在转谱工作台，可以试听、对照原曲、修改错音，检查后发布到曲库。</p>
            <p><LockKey size={18} weight="duotone"/><span>酷狗 <code>.kgm / .kgma / .vpr</code> 支持 v2 / v3 离线转换，<code>.kge</code> 支持 v3。新版 <code>.kgg</code> 和 KGM v5 需要原下载设备的歌曲密钥，可先用 KGG Decryptor 转为 MP3 / FLAC。网易云 NCM、QQ 音乐 QMC 仍需先转换。</span></p>
          </div>
        </section>
      </div>
    </main>
    <ClassroomFooter onOpen={openFromHeader} onScores={() => search('')} onCommunity={community}/>
  </>;
}
