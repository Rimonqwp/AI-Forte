import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowSquareOut, CheckCircle, Clock, CloudArrowUp, DownloadSimple, FolderOpen, Guitar, Link, MagnifyingGlass, MusicNotes, PianoKeys, Sparkle, Star, Warning, X, XCircle, CircleNotch, Robot, ListChecks } from '@phosphor-icons/react';
import { ClassroomHeader } from './ClassroomHeader.jsx';
import { PageHeader } from './PageLayout.jsx';
import { ClassroomFooter } from './ClassroomFooter.jsx';
import { CustomSelect } from './CustomSelect.jsx';
import { TabSheet, TECH_LABEL } from './TabSheet.jsx';
import { useAccount } from './account-context.js';
import { writeContent } from './content-api.js';
import { loadCatalog } from './useCatalog.js';
import { useCloudState, localDay } from './useCloudState.js';
import { DEVICE_NAMES, MODEL_NAMES, workbenchFile, workbenchRequest, youtubeId } from './workbench-api.js';
import { familyVersions, versionInfo } from './workbench-versions.js';
import './workbench.css';

const assets = import.meta.env.BASE_URL + 'assets/';
const INSTRUMENTS = [
  {id: 'guitar', label: '吉他', detail: '指弹六线谱 · 旋律 + 低音 + 加花', Icon: Guitar},
  {id: 'piano', label: '钢琴', detail: '暂未支持', Icon: PianoKeys, disabled: true},
  {id: 'ukulele', label: '尤克里里', detail: '暂未支持', Icon: Guitar, disabled: true},
];
const LANGUAGES = ['华语', '粤语', '英语', '日语', '韩语', '其他'];
const DOWNLOADS = [
  ['gp5', 'Guitar Pro（GP5）'], ['midi', '指弹 MIDI'], ['melody-midi', '旋律 MIDI'], ['accompaniment-midi', '伴奏 MIDI'],
  ['text', '文字六线谱'], ['rules-gp5', '规则全加花版 GP5'], ['muscriptor-midi', 'MuScriptor 原始转录 MIDI'], ['notes', '转录音符 JSON'],
  ['timing-midi', '节奏校正 MIDI'], ['model-midi', '模型复核 MIDI'],
];
const STATE_LABEL = {queued: '排队中', running: '处理中', done: '已完成', failed: '失败', cancelled: '已取消'};

const params = hash => new URLSearchParams(hash.split('?')[1] || '');
const setHashQuietly = query => history.replaceState(null, '', '#workbench' + (query ? '?' + query : ''));
const minutes = seconds => `${Math.floor(seconds / 60)}:${String(Math.round(seconds % 60)).padStart(2, '0')}`;

function StepIcon({state, size = 20}) {
  if (state === 'done') return <CheckCircle size={size} weight="fill" className="wb-step-done"/>;
  if (state === 'running') return <CircleNotch size={size} className="wb-spin"/>;
  if (state === 'failed') return <XCircle size={size} weight="fill" className="wb-step-failed"/>;
  if (state === 'warning') return <Warning size={size} weight="fill" className="wb-step-warning"/>;
  if (state === 'skipped') return <CheckCircle size={size} className="wb-step-skipped"/>;
  if (state === 'cancelled') return <XCircle size={size} className="wb-step-pending"/>;
  return <Clock size={size} className="wb-step-pending"/>;
}

function VideoCard({video}) {
  return <section className="wb-video glass-panel" aria-label="视频信息">
    <img className="wb-video-cover" src={video.thumbnail} alt={`${video.title} 的视频封面`}/>
    <div className="wb-video-copy">
      <h2>{video.title}</h2>
      <p className="wb-video-meta"><span>频道：{video.channel || '未知'}</span><span>时长：{minutes(video.duration || 0)}</span>
        {video.upload_date && <span>上传：{video.upload_date}</span>}{Number.isFinite(video.view_count) && <span>{video.view_count.toLocaleString('zh-CN')} 次观看</span>}</p>
      <p className="wb-video-guess">识别为：<strong>《{video.suggestion?.title || video.title}》</strong>{video.suggestion?.artist && <> · {video.suggestion.artist}</>}<small>（发布前可以修改）</small></p>
      <a className="wb-video-link" href={video.url} target="_blank" rel="noreferrer">在 YouTube 打开<ArrowSquareOut size={14}/></a>
      {!video.allowed && <p className="wb-error" role="alert"><Warning size={16}/>{video.reason || '这个视频不能转换。'}</p>}
    </div>
  </section>;
}

function OptionsCard({health, instrument, setInstrument, device, setDevice, arranger, setArranger, relayKey, setRelayKey, onStart, starting, disabled}) {
  const model = health?.arrangers?.find(item => item.id === arranger);
  const needsKey = arranger !== 'rules' && !(model ? model.key : health?.relay_key);
  const devices = health?.devices || [{id: 'mac', label: '本机 Mac（Apple 芯片）', available: true, detail: ''}];
  const chosen = devices.find(item => item.id === device) || devices[0];
  return <section className="wb-options glass-panel" aria-labelledby="wb-options-heading">
    <h2 id="wb-options-heading"><ListChecks size={24}/>转换设置</h2>
    <div className="wb-field">
      <span className="wb-label">要转换的乐器</span>
      <div className="wb-instruments" role="radiogroup" aria-label="要转换的乐器">
        {INSTRUMENTS.map(({id, label, detail, Icon, disabled: off}) => <button key={id} type="button" role="radio" aria-checked={instrument === id} disabled={off}
          className={`wb-instrument${instrument === id ? ' selected' : ''}`} onClick={() => setInstrument(id)}><Icon size={26}/><strong>{label}</strong><small>{detail}</small></button>)}
      </div>
    </div>
    <div className="wb-field-row">
      <div className="wb-field">
        <span className="wb-label">转录设备 · MuScriptor large</span>
        <CustomSelect label="转录设备" value={chosen.id} onChange={setDevice}
          options={devices.map(item => ({value: item.id, label: item.available ? item.label : `${item.label} · 未连接`, disabled: !item.available && item.id !== chosen.id}))}/>
        {chosen.detail && <small className={`wb-device-detail${chosen.available ? '' : ' is-off'}`}>{chosen.detail}</small>}
      </div>
      <div className="wb-field">
        <span className="wb-label" id="wb-arranger-label">加花模型</span>
        <CustomSelect label="加花模型" value={arranger} onChange={setArranger}
          options={(health?.arrangers || [{id: 'claude-opus-5-5', label: 'Claude Opus 5.5（中转站）'}, {id: 'rules', label: '仅规则加花（不调用模型）'}]).map(item => ({value: item.id, label: item.label}))}/>
      </div>
    </div>
    {needsKey && <label className="wb-field wb-key">
      <span className="wb-label">中转站密钥</span>
      <input type="password" autoComplete="off" value={relayKey} onChange={event => setRelayKey(event.target.value)} placeholder="只用于这一次任务，不会保存"/>
      <small>本机 .env 里没有 {model?.key_env || 'WORKBENCH_RELAY_KEY'}。留空也可以开始，加花会改用规则结果并在结果里注明。</small>
    </label>}
    {chosen.id === 'gpu' && chosen.available && <p className="wb-note">音频会经局域网传到那台电脑转录，转好的音符和 MIDI 自动传回本机的任务文件夹。</p>}
    {chosen.id === 'gcp' && chosen.available && <p className="wb-note">每首歌单独启动一台 RTX PRO 6000（新加坡）：等 GPU 开机一般 1–4 分钟，不计费；之后下载权重约 1 分钟再转录，转完自动关机。按运行时间计费，约 3.8 美元/小时，一首 4 分钟的歌约 0.2 美元。</p>}
    {chosen.id === 'cloud' && chosen.available && <p className="wb-note">音频会经加密的 SSH 隧道上传到云服务器转录，转好的音符和 MIDI 自动传回本机的任务文件夹；云服务器按开机时间计费，用完记得关机。</p>}
    <p className="wb-note">只会把音符、和弦和加花候选发给中转站，不发送音频或链接。MuScriptor 权重为 CC BY-NC 4.0，仅限非商业用途；请只转换你有权使用的音乐。</p>
    <button type="button" className="coral-button wb-start" onClick={onStart} disabled={disabled || starting || !chosen.available}>{starting ? <CircleNotch size={18} className="wb-spin"/> : <Sparkle size={18} weight="fill"/>}开始转换</button>
  </section>;
}

const STEP_STATE_LABEL = {done: '已完成', running: '进行中', failed: '失败', warning: '需留意', skipped: '已跳过', pending: '待处理'};

function Progress({job, onCancel}) {
  const active = ['queued', 'running'].includes(job.state);
  const started = job.started_at || job.created_at;
  const [now, setNow] = useState(Date.now() / 1000);
  useEffect(() => { if (!active) return undefined; const timer = setInterval(() => setNow(Date.now() / 1000), 1000); return () => clearInterval(timer); }, [active]);
  return <section className="wb-progress glass-panel" aria-labelledby="wb-progress-heading" aria-live="polite">
    <div className="wb-section-heading"><h2 id="wb-progress-heading"><CircleNotch size={24} className={active ? 'wb-spin' : ''}/>处理进度 <small>{STATE_LABEL[job.state]}{active && ` · 已用 ${minutes(now - started)}`}</small></h2>
      {active && <button type="button" className="outline-button" onClick={onCancel}><X size={14}/>取消任务</button>}</div>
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
  return <section className="wb-summary glass-panel" aria-labelledby="wb-summary-heading">
    <div className="wb-section-heading"><h2 id="wb-summary-heading"><CheckCircle size={24}/>转换结果</h2>
      <span className={`wb-check ${check.problems.length ? 'bad' : 'good'}`}>{check.problems.length ? <Warning size={16}/> : <CheckCircle size={16} weight="fill"/>}
        可弹性检查：{check.problems.length ? `${check.problems.length} 个问题` : '0 个问题'}</span></div>
    <dl className="wb-facts">
      <div><dt>速度</dt><dd>{Math.round(analysis.bpm)} BPM</dd></div>
      <div><dt>调性</dt><dd>{analysis.key.name} {analysis.key.mode === 'major' ? '大调' : '小调'}</dd></div>
      <div><dt>变调夹</dt><dd>第 {tab.capo} 品</dd></div>
      <div><dt>小节</dt><dd>{tab.bars}</dd></div>
      <div><dt>音符</dt><dd>{tab.events.length}<small>旋律 {roles.melody || 0} · 低音 {roles.bass || 0} · 内声部 {roles.fill || 0} · 装饰 {roles.ornament || 0}</small></dd></div>
      <div><dt>手位</dt><dd>最高 {check.max_fret} 品<small>同时拨弦最多 {check.max_plucks} 个{check.max_harmonic_fret ? ` · 泛音 ${check.max_harmonic_fret} 品` : ''}</small></dd></div>
      <div><dt>难度估计</dt><dd className="wb-stars" aria-label={`${tab.level} 星`}>{Array.from({length: 5}, (_, i) => <Star key={i} size={15} weight={i < tab.level ? 'fill' : 'regular'}/>)}</dd></div>
    </dl>
    {analysis.model_review?.status === 'applied' && Number.isInteger(analysis.model_review.removed_notes) && analysis.model_review.removed_notes >= 0 &&
      <p className="wb-note">模型自动复核：移除 {analysis.model_review.removed_notes} 个疑似接缝短错音，保留不确定音符。</p>}
    {analysis.model_review?.status === 'unavailable' && <p className="wb-note">模型自动复核未完成，已保留原转录。</p>}
    {analysis.model_review?.status === 'not_needed' && <p className="wb-note">模型自动复核：没有需要复核的接缝短音。</p>}
    {Number.isInteger(analysis.model_review?.reference_edit_count) && analysis.model_review.reference_edit_count >= 0 &&
      <p className="wb-note">人工参考修正：本版按确认的参考调整了 {analysis.model_review.reference_edit_count} 处。</p>}
    {analysis.timing?.status === 'applied' && Number.isInteger(analysis.timing.changed_notes) && analysis.timing.changed_notes >= 0 &&
      <p className="wb-note">节奏校正：本版调整了 {analysis.timing.changed_notes} 个音符的起止时间。</p>}
    {analysis.timing?.status === 'unavailable' && <p className="wb-note">音频节奏校正未执行，保留校正前的起止时间。</p>}
    {vocalAlignment?.status === 'applied' && Number.isInteger(vocalAlignment.changed_boundaries) && vocalAlignment.changed_boundaries >= 0 &&
      <p className="wb-note">人声校时：调整了 {vocalAlignment.changed_boundaries} 个换音边界。</p>}
    {vocalAlignment?.status === 'unavailable' && <p className="wb-note">人声校时未完成，已保留原换音时间。</p>}
    {analysis.piano_cleanup && <p className="wb-note">钢琴保守纠错：修正 {analysis.piano_cleanup.corrected_notes ?? 0} 个音，移除 {analysis.piano_cleanup.removed_notes ?? 0} 个疑似多余音，保留 {analysis.piano_cleanup.uncertain_notes ?? 0} 个不确定音。</p>}
    {tab.melody_info?.octave_shift ? <p className="wb-note">人声旋律整体{tab.melody_info.octave_shift > 0 ? '升高' : '降低'}一个八度，好让旋律落在低音之上。</p> : null}
    <div className={`wb-ai ${model ? '' : 'is-fallback'}`}>
      <h3><Robot size={20}/>{model ? `${MODEL_NAMES[embellish.model] || embellish.model} 的加花思路` : bare ? '不加花的版本' : '加花说明'}</h3>
      {model ? <>
        <p>{embellish.summary}</p>
        {embellish.sections?.length > 0 && <ul>{embellish.sections.map(section => <li key={section.bars.join('-')}><strong>第 {section.bars[0]}–{section.bars[1]} 小节</strong>{section.note}</li>)}</ul>}
      </> : bare ? <p>只保留旋律、低音和内声部的基础指法，去掉了泛音、击勾弦、滑弦、揉弦和装饰音，方便对照加花前后的差别。</p>
        : <p>{job.options?.arranger === 'rules' || embellish.model === null ? '这个版本没有调用加花模型；' : (embellish.error || '没有调用加花模型；')}所有通过检查的规则加花都保留在谱里。</p>}
      {embellish.restored?.length > 0 && <p className="wb-note">为了通过可弹性检查，自动恢复了 {embellish.restored.length} 个模型没有选的加花。</p>}
      <div className="wb-kinds">{Object.entries(kinds).map(([kind, count]) => <span key={kind}><b>{TECH_LABEL[kind]}</b>{count.kept}/{count.total}</span>)}</div>
    </div>
    {check.hardest?.length > 0 && <p className="wb-note">最值得先练的小节：{check.hardest.slice(0, 5).map(([bar]) => `第 ${bar} 小节`).join('、')}。检查按中级水平的经验规则判断，没有真人试弹。</p>}
  </section>;
}

function Downloads({jobId, files}) {
  return <section className="wb-downloads glass-panel" aria-labelledby="wb-downloads-heading">
    <h2 id="wb-downloads-heading"><FolderOpen size={22}/>本机缓存的文件</h2>
    <p className="wb-note">全部文件都保留在项目的 <code>.runtime/workbench/{jobId}/</code>：原始音频、转录结果、规则全加花版、不加花版和最终版。</p>
    <div className="wb-download-list">{DOWNLOADS.filter(([name]) => files[name]).map(([name, label]) =>
      <a key={name} className="outline-button" href={workbenchFile(jobId, name)} download><DownloadSimple size={15}/>{label}</a>)}</div>
  </section>;
}

function PublishForm({result, onPublished}) {
  const {video, tab, analysis, embellish, job} = result;
  const account = useAccount();
  const signedIn = !!account.user && !account.user.isAnonymous;
  const [form, setForm] = useState(() => ({
    title: video.suggestion?.title || video.title, artist: video.suggestion?.artist || video.channel || '',
    lyricist: video.suggestion?.lyricist || '', composer: video.suggestion?.composer || '', language: '华语', style: '流行',
    tags: '指弹, 流行', subtitle: embellish.status === 'model' ? `指弹版（${MODEL_NAMES[embellish.model] || 'AI'} 加花）` : '指弹版（规则加花）',
    description: '旋律保留原曲音高，加入低音、分解和弦与击勾滑泛音。', level: tab.level, reviewed: false,
  }));
  const [state, setState] = useState({busy: false, error: ''});
  const change = (name, value) => setForm(previous => ({...previous, [name]: value}));
  const submit = async event => {
    event.preventDefault();
    if (!signedIn) { account.openLogin(); return; }
    setState({busy: true, error: ''});
    try {
      const body = {
        song: {title: form.title, artist: form.artist, lyricist: form.lyricist, composer: form.composer, language: form.language, style: form.style,
          tags: form.tags.split(/[,，、\s]+/).map(tag => tag.trim()).filter(Boolean).slice(0, 8)},
        source: {video_id: video.video_id, video_title: video.title, channel: video.channel, channel_url: video.channel_url,
          duration: Math.round(video.duration), upload_date: video.upload_date, thumbnail: video.thumbnail},
        arrangement: {subtitle: form.subtitle, description: form.description, level: Number(form.level), key: analysis.key.name},
        score: tab,
        models: {transcription: 'muscriptor-large', arrangement: embellish.status === 'model' ? embellish.model : 'rules'},
      };
      const published = await writeContent('/workbench/publish', 'POST', body);
      await workbenchRequest(`/jobs/${job.id}/published`, {method: 'POST', body: JSON.stringify({song_id: published.song_id, arrangement_id: published.arrangement_id})}).catch(() => {});
      await loadCatalog();
      onPublished(published);
    } catch (error) {
      setState({busy: false, error: error.status === 401 || error.status === 403 ? '请先登录正式账号再发布。' : error.message});
      return;
    }
    setState({busy: false, error: ''});
  };
  const field = (name, label, props = {}) => <label className="wb-input"><span>{label}</span><input value={form[name]} onChange={event => change(name, event.target.value)} {...props}/></label>;
  return <form className="wb-publish glass-panel" onSubmit={submit} aria-labelledby="wb-publish-heading">
    <h2 id="wb-publish-heading"><CloudArrowUp size={24}/>检查无误后发布到曲库</h2>
    <div className="wb-publish-layout">
      <figure className="wb-publish-cover"><img src={video.thumbnail} alt="乐谱封面预览"/><figcaption>封面取自视频缩略图</figcaption></figure>
      <div className="wb-publish-fields">
        {field('title', '歌名', {required: true, maxLength: 100})}
        {field('artist', '原唱 / 演出者', {required: true, maxLength: 100})}
        {field('lyricist', '作词', {maxLength: 100, placeholder: '视频说明没有写，可留空'})}
        {field('composer', '作曲', {maxLength: 100, placeholder: '视频说明没有写，可留空'})}
        <div className="wb-input"><span>语言</span><CustomSelect label="语言" value={form.language} onChange={value => change('language', value)} options={LANGUAGES}/></div>
        {field('style', '风格', {required: true, maxLength: 20})}
        {field('tags', '标签（逗号分隔，最多 8 个）', {maxLength: 120})}
        {field('subtitle', '版本名称', {required: true, minLength: 2, maxLength: 40})}
        <label className="wb-input wb-wide"><span>版本简介</span><textarea value={form.description} maxLength={120} rows={2} onChange={event => change('description', event.target.value)}/></label>
        <div className="wb-input"><span>难度</span><div className="wb-level" role="radiogroup" aria-label="难度">{[1, 2, 3, 4, 5].map(level =>
          <button type="button" key={level} role="radio" aria-checked={Number(form.level) === level} aria-label={`${level} 星`} onClick={() => change('level', level)}><Star size={20} weight={level <= form.level ? 'fill' : 'regular'}/></button>)}</div></div>
        <div className="wb-input"><span>编配作者</span><p className="wb-fixed">
          {signedIn && <img className="wb-author-avatar" src={account.user.photoURL || account.user.providerData?.find(item => item.photoURL)?.photoURL || assets + 'avatar-musician.png'} referrerPolicy="no-referrer"
            onError={event => { event.currentTarget.onerror = null; event.currentTarget.src = assets + 'avatar-musician.png'; }} alt=""/>}
          <span>{signedIn ? (() => {
            const username = account.user.displayName || account.user.providerData?.find(item => item.displayName)?.displayName || account.user.email?.split('@')[0] || '我的账号';
            return account.user.email ? `${account.user.email} / ${username}` : username;
          })() : '登录后自动使用你的账号名'}</span>
        </p></div>
      </div>
    </div>
    <p className="wb-note">发布后会写入数据库：歌名、原唱、作词、作曲、视频来源与频道、编配作者、转录与加花模型、完整六线谱。其他人可以在曲库搜索歌名、歌手、作词作曲、频道或编配作者找到它。</p>
    <label className="wb-confirm"><input type="checkbox" checked={form.reviewed} onChange={event => change('reviewed', event.target.checked)}/>我已经试听并检查过谱面，确认可以公开发布</label>
    {state.error && <p className="wb-error" role="alert"><Warning size={16}/>{state.error}</p>}
    <button type="submit" className="coral-button wb-start" disabled={!form.reviewed || state.busy}>{state.busy ? <CircleNotch size={18} className="wb-spin"/> : <CloudArrowUp size={18}/>}{signedIn ? '发布到曲库' : '登录后发布'}</button>
  </form>;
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

const isActiveJob = job => job.state === 'running' || job.state === 'queued';

function RecentJobs({jobs, current, onOpen}) {
  if (!jobs.length) return null;
  return <section className="wb-recent glass-panel" aria-labelledby="wb-recent-heading">
    <h2 id="wb-recent-heading"><Clock size={22}/>最近的转换</h2>
    <ul>{jobs.map(job => {
      const stateLabel = STATE_LABEL[job.state] || job.state;
      const mode = versionInfo(job) ? `${versionInfo(job).name} · ${versionInfo(job).label}` : '';
      const time = new Date(job.created_at * 1000).toLocaleString('zh-CN', {hour12: false});
      return <li key={job.id}><button type="button" className={job.id === current ? 'active' : ''} onClick={() => onOpen(job.id)}>
        <span className={`wb-recent-status state-${job.state}`} title={stateLabel} aria-label={stateLabel}><StepIcon state={job.state} size={16}/></span>
        <img src={job.video.thumbnail} alt=""/>
        <span className="wb-recent-body">
          <strong>{job.video.suggestion?.title || job.video.title}</strong>
          {mode && <small>{mode}</small>}
          <small>{time}{job.published ? ' · 已发布' : ''}</small>
        </span>
      </button></li>;
    })}</ul>
  </section>;
}

export default function Workbench({hash}) {
  const query = params(hash);
  const [url, setUrl] = useState(query.get('url') || '');
  const [video, setVideo] = useState(null);
  const [videoState, setVideoState] = useState({busy: false, error: ''});
  const [health, setHealth] = useState(null);
  const [offline, setOffline] = useState('');
  const [instrument, setInstrument] = useState('guitar');
  const [arranger, setArranger] = useState('claude-opus-5-5');
  const [device, setDevice] = useState('gcp');
  const [relayKey, setRelayKey] = useState('');
  const [starting, setStarting] = useState(false);
  const [jobId, setJobId] = useState(query.get('job') || null);
  const [job, setJob] = useState(null);
  const [result, setResult] = useState(null);
  const [published, setPublished] = useState(null);
  const [recent, setRecent] = useState([]);
  const [variant, setVariant] = useState({job: null, id: 'final', data: null, busy: null, error: ''});
  const resultJob = useRef(null);
  const [saved] = useCloudState('favorites', []);
  const [checkins, setCheckins] = useCloudState('checkins', []);
  const resultRef = useRef(null);

  useEffect(() => { const previous = document.title; document.title = '转谱工作台 · 谱芽岛'; return () => { document.title = previous; }; }, []);
  const recentRequest = useRef(0);
  const refreshRecent = React.useCallback(async () => {
    const request = ++recentRequest.current;
    try {
      const data = await workbenchRequest('/jobs?limit=50');
      if (request === recentRequest.current) setRecent(data.items);
    } catch { /* Keep the last successful list while the service is unavailable. */ }
  }, []);
  const refreshHealth = () => workbenchRequest('/health').then(data => { setHealth(data); setOffline(''); }).catch(error => setOffline(error.message));
  useEffect(() => { refreshHealth(); refreshRecent(); }, []);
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

  const lookUp = async text => {
    const value = (text ?? url).trim();
    if (!youtubeId(value)) { setVideoState({busy: false, error: '请粘贴 YouTube 单个视频的链接，例如 https://www.youtube.com/watch?v=…'}); return; }
    setVideoState({busy: true, error: ''}); setVideo(null); setJob(null); setJobId(null); setResult(null); setPublished(null);
    setHashQuietly('url=' + encodeURIComponent(value));
    try { setVideo(await workbenchRequest('/video?url=' + encodeURIComponent(value))); setVideoState({busy: false, error: ''}); }
    catch (error) { setVideoState({busy: false, error: error.message}); if (error.offline) setOffline(error.message); }
  };
  useEffect(() => { if (query.get('url') && !query.get('job')) lookUp(query.get('url')); }, []);

  const start = async () => {
    setStarting(true);
    try {
      const created = await workbenchRequest('/jobs', {method: 'POST', body: JSON.stringify({url: video.url, instrument, arranger, device, relay_key: relayKey || null})});
      setRelayKey('');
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
        if (stopped) return;
        setJob(current);
        if (!video) setVideo(current.video);
        if (current.published) setPublished(current.published);
        if (current.state === 'done') {
          const data = await workbenchRequest(`/jobs/${jobId}/result`);
          if (!stopped) { setResult(data); setVideo(data.video); refreshRecent(); }
          return;
        }
        if (['failed', 'cancelled'].includes(current.state)) { refreshRecent(); return; }
      } catch (error) { if (!stopped) setVideoState({busy: false, error: error.message}); }
      timer = setTimeout(poll, 1500);
    };
    poll();
    return () => { stopped = true; clearTimeout(timer); };
  }, [jobId]);

  useEffect(() => { if (result) requestAnimationFrame(() => resultRef.current?.scrollIntoView({behavior: 'smooth', block: 'start'})); }, [result?.job?.id]);

  // The embellishment version on show: the job's own result unless another one was picked for this job.
  const picked = result && variant.job === result.job.id ? variant : null;
  const shown = useMemo(() => result && (picked?.data || {tab: result.tab, check: result.check, embellish: result.embellish}),
    [result, picked?.data]);
  useEffect(() => { resultJob.current = result?.job.id ?? null; }, [result]);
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

  const marks = useMemo(() => {
    if (!result) return null;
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

  const openJob = id => { setVideo(null); setResult(null); setPublished(null); setJob(null); setJobId(id); setHashQuietly('job=' + id); };
  const cancel = () => workbenchRequest(`/jobs/${jobId}/cancel`, {method: 'POST'}).catch(error => setVideoState({busy: false, error: error.message}));
  const home = () => { window.location.hash = ''; };
  const search = text => { window.location.hash = 'scores?q=' + encodeURIComponent((text || '').trim()); };
  const openFromHeader = value => { sessionStorage.setItem('classroom.pendingHomeAction', JSON.stringify({action: 'open', value})); home(); };
  const community = category => { sessionStorage.setItem('classroom.pendingHomeAction', JSON.stringify({action: 'community', value: category})); home(); };
  const running = job && ['queued', 'running'].includes(job.state);

  return <>
    <PageHeader>
    <ClassroomHeader assets={assets} isSearchPage savedCount={saved.length} onHome={home} onResults={search} onCommunity={community} onOpen={openFromHeader}
      checkedIn={checkins.includes(localDay())} onCheckIn={() => setCheckins(items => [...new Set([...items, localDay()])].slice(-1000))}/>
    </PageHeader>
    <main className="workbench-page">
      <section className="wb-hero" aria-labelledby="wb-title">
        <img className="wb-hero-art" src={assets + 'hero-classroom-v3.png'} alt="" aria-hidden="true" onError={event => { event.currentTarget.style.display = 'none'; }}/>
        <div className="wb-hero-inner">
          <h1 id="wb-title"><MusicNotes size={34} weight="duotone"/>转谱工作台</h1>
          <p>贴上 YouTube 链接，MuScriptor 在本机 Mac 或 RTX 4060 Ti 上转录，大模型（默认 Claude Opus 5.5）挑选加花，检查后发布到谱芽岛曲库。</p>
          <form className="search-form wb-url-form" onSubmit={event => { event.preventDefault(); lookUp(); }}>
            <Link size={20}/><input value={url} onChange={event => setUrl(event.target.value)} placeholder="粘贴 YouTube 视频链接" aria-label="YouTube 视频链接" inputMode="url"/>
            <button type="submit" className="coral-button" disabled={videoState.busy}>{videoState.busy ? <CircleNotch size={18} className="wb-spin"/> : <MagnifyingGlass size={18}/>}读取</button>
          </form>
          <ol className="wb-flow" aria-label="工作流程">{['读取视频信息', '选择乐器和加花模型', '转录与编配', '检查后发布'].map((text, i) => <li key={text}><b>{i + 1}</b>{text}</li>)}</ol>
        </div>
      </section>
      <div className="wb-shell">
        {offline && <p className="wb-error wb-banner" role="alert"><Warning size={18}/>{offline}</p>}
        {videoState.error && <p className="wb-error wb-banner" role="alert"><Warning size={18}/>{videoState.error}</p>}
        <div className="wb-columns">
          <div className="wb-main">
            {video && <VideoCard video={video}/>}
            {video && !job && <OptionsCard health={health} instrument={instrument} setInstrument={setInstrument} device={device} setDevice={setDevice} arranger={arranger} setArranger={setArranger}
              relayKey={relayKey} setRelayKey={setRelayKey} onStart={start} starting={starting} disabled={!video.allowed || !!offline}/>}
            {job && <Progress job={job} onCancel={cancel}/>}
            {job && !running && job.state !== 'done' && video && <button type="button" className="outline-button wb-retry" onClick={() => { setJob(null); setJobId(null); setHashQuietly('url=' + encodeURIComponent(video.url)); }}>重新设置并开始</button>}
            {!video && !job && !videoState.busy && <section className="wb-empty glass-panel"><Guitar size={40} weight="duotone"/><h2>从一首喜欢的歌开始</h2><p>在上面粘贴 YouTube 链接，或在首页搜索框里粘贴链接，都会来到这里。整首歌（最长 10 分钟）在 Mac 上转录大约需要 3–10 分钟，也可以交给局域网里的 RTX 4060 Ti。</p></section>}
          </div>
          <aside className="wb-side"><RecentJobs jobs={[...recent].sort((a, b) => Number(isActiveJob(b)) - Number(isActiveJob(a))).slice(0, 8)} current={jobId} onOpen={openJob}/></aside>
        </div>
        {!result && <VersionSwitcher job={job} jobs={recent} onOpen={openJob}/>}
        {result && <div ref={resultRef} className="wb-result">
          <VersionSwitcher job={job} jobs={result.versions || recent} onOpen={openJob}/>
          <Summary result={{...result, ...shown}}/>
          <section className="wb-tab glass-panel" aria-labelledby="wb-tab-heading">
            <h2 id="wb-tab-heading"><Guitar size={24}/>六线谱预览 <small>点击小节跳播，按住拖动可选段试听</small></h2>
            <TabSheet key={result.job.id} jobId={result.job.id} tab={shown.tab} marks={marks}
              embellishment={result.embellishments?.length > 1 ? {options: result.embellishments, value: picked?.id || 'final',
                busy: picked?.busy, error: picked?.error, onChange: chooseEmbellishment} : null} audioUrl={result.files.audio ? workbenchFile(result.job.id, 'audio') : null} title={result.video.suggestion?.title}/>
          </section>
          <Downloads jobId={result.job.id} files={result.files}/>
          {published ? <section className="wb-published glass-panel" role="status"><CheckCircle size={30} weight="fill"/><div><h2>已发布到曲库</h2><p>封面、歌名和作者信息已写入数据库，曲库搜索和歌曲页面会显示这份六线谱。</p></div>
            <a className="coral-button" href={'#song?id=' + encodeURIComponent(published.song_id)}>查看歌曲页面</a></section>
            : <PublishForm result={result} onPublished={value => { setPublished(value); refreshRecent(); }}/>}
        </div>}
      </div>
    </main>
    <ClassroomFooter onOpen={openFromHeader} onScores={() => search('')} onCommunity={community}/>
  </>;
}
