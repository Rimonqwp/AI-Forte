import React, { useEffect, useRef, useState } from 'react';
import { ArrowRight, ArrowUp, ArrowsOutSimple, BookOpen, CaretRight, Check, CheckCircle, CheckSquare, CircleNotch, FileAudio, GraduationCap, Guitar, Headphones, Heart, LockKey, MusicNotes, Sliders, Sparkle, UploadSimple, UsersThree, Warning, Waveform, X, YoutubeLogo } from '@phosphor-icons/react';
import { ClassroomHeader } from './ClassroomHeader.jsx';
import { PageHeader } from './PageLayout.jsx';
import { ClassroomFooter } from './ClassroomFooter.jsx';
import { useCloudState, localDay } from './useCloudState.js';
import { AUDIO_ACCEPT, openWorkbench, uploadAudio, youtubeId } from './workbench-api.js';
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
const SHOWCASES = [
  {
    id: 'transcribe',
    index: '01',
    Icon: Waveform,
    eyebrow: '音频解析与云端转录',
    title: '上传一首歌，云端自动拆解旋律与和声',
    desc: '无论是本地 MP3、FLAC、WAV、酷狗离线加密文件，还是视频链接，上传后即交由云端 GPU 模型自动分离声部，识别速度（BPM）、调性与节拍骨架。',
    points: [
      '自动提取主旋律与低音走向，过滤伴奏杂音干扰',
      '同步识别曲速、调式与拍号，省去手动测速定调',
      '自动读取音频内嵌歌名与封面，直接建档入库',
    ],
    image: 'transcribe/showcase-transcribe.png',
    caption: 'AI 声部分离与音频转谱',
    alt: '暖纸感界面：音频波形拆分为旋律、低音与吉他和声轨，并流向乐谱与六线谱',
  },
  {
    id: 'fingerstyle',
    index: '02',
    Icon: Guitar,
    eyebrow: '吉他指弹智能编配',
    title: '不只是单音扒谱，直接生成可弹的指弹六线谱',
    desc: '针对真实吉他手型与把位逻辑进行编配优化：保留原曲主旋律的同时，自动补齐低音根音、分解和弦伴奏，并按需加入击弦、勾弦与滑音等指弹技巧。',
    points: [
      '自动匹配合理把位与和弦按法，避免反人类跨品',
      '支持切换标准编配与加花模型，兼顾上手与表现力',
      '清晰呈现六线谱、和弦图与技巧记号，拿到就能练',
    ],
    image: 'transcribe/showcase-fingerstyle.png',
    caption: '吉他指弹六线谱与和弦编配',
    alt: '暖米色纸张上的吉他指弹六线谱界面，包含顶部和弦图与击弦、勾弦、滑音标记',
  },
  {
    id: 'workbench',
    index: '03',
    Icon: Sliders,
    eyebrow: '原曲对照试听与精修工作台',
    title: '边听原曲边改谱，调到顺手再一键发布',
    desc: '转好的谱子会自动进入转谱工作台。你可以把原曲和合成吉他声轨叠在一起对照听，放慢速度循环难点小节，点选任意音符微调品位，满意后直接发布到谱芽岛曲库。',
    points: [
      '原曲与合成吉他双轨同步播放，错音一听便知',
      '支持多档变速与区间循环，方便逐句核对细节',
      '点击即可修改品位与弦位，完成后一键发布分享',
    ],
    image: 'transcribe/showcase-workbench.png',
    caption: '转谱工作台对照试听与逐音精修',
    alt: '暖纸感转谱工作台界面，展示原曲与吉他双轨波形、播放条和可编辑的六线谱品位弹窗',
  },
];
const AUDIENCES = [
  {
    Icon: GraduationCap,
    title: '自学弹唱与指弹新手',
    text: '遇到网上找不到谱的冷门好歌，不再卡在第一步；先用 AI 拿到基础指弹谱，再放慢速度对照练习。',
  },
  {
    Icon: UsersThree,
    title: '扒谱爱好者与翻弹创作者',
    text: '把耗时最长的初稿扒谱交给云端 GPU，把精力留给编配加花、音色打磨与录制作品。',
  },
  {
    Icon: BookOpen,
    title: '音乐老师与日常备课',
    text: '学生点歌也能快速出谱，在工作台微调把位和难度后，直接分享给学生作为随堂练习谱。',
  },
];
const hasFiles = event => [...(event.dataTransfer?.types || [])].includes('Files');

export default function TranscribePage({initialLink = ''}) {
  const [saved] = useCloudState('favorites', []);
  const [checkins, setCheckins] = useCloudState('checkins', []);
  const [upload, setUpload] = useState(null);
  const [error, setError] = useState('');
  const [link, setLink] = useState(initialLink);
  const [dragging, setDragging] = useState(false);
  // 'split' shows file and link side by side; 'file' or 'link' stretches that one and keeps the other small.
  const [mode, setMode] = useState(initialLink ? 'link' : 'split');
  const [lightbox, setLightbox] = useState(null);
  const fileInput = useRef(null);
  const linkInput = useRef(null);
  const dragDepth = useRef(0);
  const view = upload || dragging ? 'file' : mode;

  useEffect(() => { if (mode === 'link') linkInput.current?.focus({preventScroll: true}); }, [mode]);
  useEffect(() => {
    if (!lightbox) return;
    const onKey = event => { if (event.key === 'Escape') setLightbox(null); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [lightbox]);
  const chooseFile = () => {
    if (view === 'link') { setMode('file'); return; }
    setMode('file'); fileInput.current?.click();
  };

  useEffect(() => { const previous = document.title; document.title = 'AI 识谱 · 谱芽岛'; return () => { document.title = previous; }; }, []);

  const send = async file => {
    if (!file || upload) return;
    const fromHash = window.location.hash;
    setError(''); setUpload({name: file.name, progress: 0});
    try {
      const info = await uploadAudio(file, progress => setUpload({name: file.name, progress}));
      if (window.location.hash !== fromHash) return;
      setUpload({name: file.name, progress: 1, done: true});
      window.location.hash = 'workbench?upload=' + info.upload_id;
    } catch (failure) {
      setUpload(null);
      if (window.location.hash !== fromHash) return;
      if (failure.offline) {
        window.dispatchEvent(new CustomEvent('classroom:toast', {detail: {message: failure.message, tone: 'error'}}));
      } else {
        setError(failure.message);
      }
    }
  };
  const openLink = event => {
    event.preventDefault();
    const value = link.trim();
    if (!youtubeId(value)) { setError('请粘贴 YouTube 单个视频的链接，例如 https://www.youtube.com/watch?v=…'); return; }
    openWorkbench(value);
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
            <p><Guitar size={18} weight="duotone"/>支持吉他指弹六线谱和双手钢琴谱：吉他谱保留原曲旋律，加入低音、分解和弦与击勾滑等技巧；钢琴谱可选独奏改编或还原原曲钢琴。尤克里里即将上线。</p>
            <p><Headphones size={18} weight="duotone"/>转好的谱子会保存在转谱工作台，可以试听、对照原曲、修改错音，检查后发布到曲库。</p>
            <p><LockKey size={18} weight="duotone"/><span>酷狗 <code>.kgm / .kgma / .vpr</code> 支持 v2 / v3 离线转换，<code>.kge</code> 支持 v3。新版 <code>.kgg</code> 和 KGM v5 需要原下载设备的歌曲密钥，可先用 KGG Decryptor 转为 MP3 / FLAC。网易云 NCM、QQ 音乐 QMC 仍需先转换。</span></p>
          </div>
        </section>

        <section className="glass-panel tp-showcase" aria-labelledby="tp-showcase-title">
          <div className="section-heading tp-showcase-heading">
            <h2 id="tp-showcase-title"><Sparkle size={30} weight="duotone"/>产品能力一览 · 从音频到可弹六线谱</h2>
            <p>把繁琐的听音扒谱变成四步轻松体验，快速预览核心工作流</p>
          </div>
          <div className="tp-feature-list">
            {SHOWCASES.map((item, idx) => (
              <article className={`tp-feature-row${idx % 2 === 1 ? ' is-reversed' : ''}`} key={item.id}>
                <button
                  type="button"
                  className="tp-shot"
                  onClick={() => setLightbox(item)}
                  aria-label={`查看大图：${item.caption}`}
                >
                  <span className="tp-shot-bar" aria-hidden="true">
                    <i/><i/><i/>
                    <span>{item.caption}</span>
                  </span>
                  <span className="tp-shot-media">
                    <img src={assets + item.image} loading="lazy" decoding="async" alt={item.alt}/>
                    <span className="tp-shot-zoom" aria-hidden="true"><ArrowsOutSimple size={15} weight="bold"/>查看大图</span>
                  </span>
                </button>
                <div className="tp-feature-copy">
                  <div className="tp-feature-eyebrow">
                    <span className="tp-feature-num">{item.index}</span>
                    <item.Icon size={17} weight="duotone" aria-hidden="true"/>
                    <span>{item.eyebrow}</span>
                  </div>
                  <h3>{item.title}</h3>
                  <p>{item.desc}</p>
                  <ul className="tp-feature-points">
                    {item.points.map(point => (
                      <li key={point}><Check size={15} weight="bold" aria-hidden="true"/><span>{point}</span></li>
                    ))}
                  </ul>
                </div>
              </article>
            ))}
          </div>
        </section>

        <section className="glass-panel tp-audience" aria-labelledby="tp-audience-title">
          <div className="section-heading tp-showcase-heading">
            <h2 id="tp-audience-title"><UsersThree size={30} weight="duotone"/>适合哪些人使用</h2>
            <p>无论刚拿起吉他，还是经常帮学生和粉丝扒谱，都能直接用上</p>
          </div>
          <div className="tp-audience-grid">
            {AUDIENCES.map(({Icon, title, text}) => (
              <article className="tp-audience-card" key={title}>
                <span className="tp-audience-icon" aria-hidden="true"><Icon size={24} weight="duotone"/></span>
                <h3>{title}</h3>
                <p>{text}</p>
              </article>
            ))}
          </div>
          <div className="tp-cta-bar">
            <div>
              <strong>手边正好有一首想弹的歌？</strong>
              <p>回到顶部拖入音频或粘贴链接，几分钟就能在工作台试听你的第一份 AI 吉他谱。</p>
            </div>
            <div className="tp-cta-actions">
              <button type="button" className="coral-button" onClick={() => window.scrollTo({top: 0, behavior: 'smooth'})}>
                <ArrowUp size={16} weight="bold"/>去上传歌曲
              </button>
              <a className="outline-button" href="#workbench">
                打开转谱工作台<CaretRight size={15}/>
              </a>
            </div>
          </div>
        </section>
      </div>
    </main>
    {lightbox && (
      <div className="tp-lightbox" role="dialog" aria-modal="true" aria-label={lightbox.caption} onClick={event => { if (event.target === event.currentTarget) setLightbox(null); }}>
        <div className="tp-lightbox-frame">
          <div className="tp-lightbox-head">
            <span>{lightbox.index} · {lightbox.caption}</span>
            <button type="button" className="tp-lightbox-close" aria-label="关闭大图预览" onClick={() => setLightbox(null)}><X size={20}/></button>
          </div>
          <img src={assets + lightbox.image} alt={lightbox.alt}/>
        </div>
      </div>
    )}
    <ClassroomFooter onOpen={openFromHeader} onScores={() => search('')} onCommunity={community}/>
  </>;
}
