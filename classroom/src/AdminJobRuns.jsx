import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowClockwise,
  ArrowLeft,
  ArrowSquareOut,
  CaretRight,
  CheckCircle,
  Circle,
  CircleNotch,
  CloudArrowUp,
  Copy,
  User,
  MagnifyingGlass,
  MinusCircle,
  Sparkle,
  StopCircle,
  TerminalWindow,
  Trash,
  Warning,
  WarningCircle,
  Waveform,
  XCircle,
  YoutubeLogo,
} from '@phosphor-icons/react';
import { fetchAdminJobDetail } from './admin-api.js';
import { writeContent } from './content-api.js';
import { uploadCover } from './upload-cover.js';
import { loadCatalog } from './useCatalog.js';
import { workbenchRequest } from './workbench-api.js';
import { originalSinger } from './original-singer.js';
import { guitarDetails } from './version-copy.js';
import './admin-job-runs.css';

const RUN_FILTERS = [
  { id: 'all', label: '全部' },
  { id: 'active', label: '进行中' },
  { id: 'failed', label: '失败' },
  { id: 'done', label: '已完成' },
];

const ACTIVE_STATES = new Set(['running', 'queued']);
const FAILED_STATES = new Set(['failed', 'error', 'cancelled']);

function matchesFilter(state, filter) {
  if (filter === 'all') return true;
  if (filter === 'active') return ACTIVE_STATES.has(state);
  if (filter === 'failed') return FAILED_STATES.has(state);
  return state === filter;
}

function toDate(value) {
  if (value == null || value === '') return null;
  const date = typeof value === 'number' ? new Date(value < 1e12 ? value * 1000 : value) : new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

function pad(n) {
  return String(n).padStart(2, '0');
}

function formatStamp(value) {
  const date = toDate(value);
  if (!date) return '—';
  return `${pad(date.getMonth() + 1)}/${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function formatClock(value) {
  const date = toDate(value);
  if (!date) return '';
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

function formatSeconds(seconds) {
  if (seconds == null || !Number.isFinite(Number(seconds))) return '—';
  const total = Number(seconds);
  if (total < 1) return '<1 秒';
  if (total < 60) return `${Math.round(total)} 秒`;
  const minutes = Math.floor(total / 60);
  const rest = Math.round(total % 60);
  if (minutes < 60) return rest ? `${minutes} 分 ${rest} 秒` : `${minutes} 分`;
  const hours = Math.floor(minutes / 60);
  return `${hours} 时 ${minutes % 60} 分`;
}

function modeLabel(run, full) {
  const transcriber = full?.transcriber_label || run.transcriber || '';
  const input = full?.dettato_input_label || run.dettato_input || '';
  return [transcriber, input].filter(Boolean).join(' · ') || '工作台任务';
}

function musicFacts(run, full, withCapo = true) {
  const bpm = full?.analysis?.bpm ?? run.bpm;
  const key = full?.analysis?.key || run.keyName;
  const capo = withCapo ? full?.check?.capo : null;
  return [bpm ? `${Math.round(bpm)} BPM` : '', key, capo ? `Capo ${capo}` : ''].filter(Boolean).join(' · ');
}

function classifyLogLine(line) {
  if (/traceback|exception|error|失败|错误|✗|fatal/i.test(line)) return 'is-error';
  if (/warn|告警|警告|回退|fallback|retry|重试/i.test(line)) return 'is-warn';
  if (/完成|done|success|✓|已导出|finished/i.test(line)) return 'is-ok';
  return '';
}

function StepIcon({ state }) {
  if (state === 'done') return <CheckCircle size={18} weight="fill" />;
  if (state === 'running') return <CircleNotch size={18} weight="bold" className="ajr-spin" />;
  if (state === 'warning') return <WarningCircle size={18} weight="fill" />;
  if (state === 'failed' || state === 'error') return <XCircle size={18} weight="fill" />;
  if (state === 'skipped') return <MinusCircle size={18} weight="fill" />;
  return <Circle size={18} />;
}

function StepBar({ steps = [] }) {
  if (!steps.length) return <span className="ajr-muted">—</span>;
  const done = steps.filter(s => ['done', 'skipped', 'warning'].includes(s.state)).length;
  return (
    <span className="ajr-stepbar" title={steps.map(s => `${s.label}：${s.state}`).join('\n')}>
      <span className="ajr-stepbar-track" aria-hidden="true">
        {steps.map(s => (
          <span key={s.id} className={`ajr-stepbar-seg state-${s.state}`} />
        ))}
      </span>
      <span className="ajr-stepbar-count">
        {done}/{steps.length}
      </span>
    </span>
  );
}

function LogViewer({ log, onCopy }) {
  const [query, setQuery] = useState('');
  const [issuesOnly, setIssuesOnly] = useState(false);
  const bodyRef = useRef(null);

  const lines = useMemo(
    () =>
      String(log || '')
        .split('\n')
        .map((text, idx) => ({ no: idx + 1, text, tone: classifyLogLine(text) })),
    [log],
  );
  const issueCount = lines.filter(l => l.tone === 'is-error' || l.tone === 'is-warn').length;
  const visible = lines.filter(line => {
    if (issuesOnly && line.tone !== 'is-error' && line.tone !== 'is-warn') return false;
    if (query && !line.text.toLowerCase().includes(query.toLowerCase())) return false;
    return true;
  });

  useEffect(() => {
    const el = bodyRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [log]);

  if (!log) {
    return (
      <div className="ajr-empty-panel">
        <TerminalWindow size={22} />
        <span>该任务还没有运行日志。</span>
      </div>
    );
  }

  return (
    <div className="ajr-log">
      <div className="ajr-log-toolbar">
        <span className="ajr-log-file">
          <TerminalWindow size={13} />
          log.txt · 最近 {lines.length} 行
        </span>
        <label className="ajr-log-search">
          <MagnifyingGlass size={12} />
          <input type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="筛选日志" aria-label="筛选日志内容" />
        </label>
        <button
          type="button"
          className={`ajr-log-chip ${issuesOnly ? 'is-on' : ''}`}
          aria-pressed={issuesOnly}
          onClick={() => setIssuesOnly(v => !v)}
        >
          <Warning size={12} />
          仅告警 / 错误（{issueCount}）
        </button>
        <button type="button" className="ajr-log-chip" onClick={() => onCopy(log)}>
          <Copy size={12} />
          复制
        </button>
      </div>
      <div className="ajr-log-body" ref={bodyRef} role="log" aria-label="运行日志">
        {visible.length ? (
          visible.map(line => (
            <div key={line.no} className={`ajr-log-line ${line.tone}`}>
              <span className="ajr-log-no">{line.no}</span>
              <span className="ajr-log-text">{line.text || ' '}</span>
            </div>
          ))
        ) : (
          <div className="ajr-log-none">没有匹配的日志行。</div>
        )}
      </div>
    </div>
  );
}

function EmbellishmentList({ runs }) {
  if (!runs.length) {
    return (
      <div className="ajr-empty-panel">
        <Sparkle size={22} />
        <span>该任务暂无加花模型运行记录。</span>
      </div>
    );
  }
  return (
    <div className="ajr-emb-list">
      {runs.map(emb => (
        <article key={emb.id} className="ajr-emb">
          <div className="ajr-emb-head">
            <div className="admin-chip-row">
              <span className="admin-badge purple">{emb.model_label}</span>
              <span className="admin-badge sand">版本：{emb.variant}</span>
              <span className="admin-badge orange">
                保留 {emb.kept_count}/{emb.candidate_count ?? '—'}
                {emb.keep_ratio != null ? `（${Math.round(emb.keep_ratio * 100)}%）` : ''}
              </span>
            </div>
            {emb.usage?.total_tokens > 0 && (
              <span className="ajr-mono ajr-muted">
                {emb.usage.total_tokens.toLocaleString('zh-CN')} tokens · 入 {emb.usage.prompt_tokens} / 出 {emb.usage.completion_tokens}
              </span>
            )}
          </div>
          {emb.summary && <p className="ajr-emb-summary">{emb.summary}</p>}
          {emb.error && <p className="ajr-emb-error">错误：{emb.error}</p>}
          {emb.sections?.length > 0 && (
            <details className="ajr-emb-sections">
              <summary>分段编配说明（{emb.sections.length}）</summary>
              <ul>
                {emb.sections.map((sec, idx) => (
                  <li key={idx}>
                    <b>
                      第 {sec.bars?.[0]}–{sec.bars?.[1]} 小节
                    </b>
                    <span>{sec.note}</span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </article>
      ))}
    </div>
  );
}

function ProblemList({ problems, total }) {
  if (!problems.length) {
    return (
      <div className="ajr-empty-panel is-ok">
        <CheckCircle size={22} weight="duotone" />
        <span>可弹性检查没有发现告警。</span>
      </div>
    );
  }
  return (
    <div className="ajr-problems">
      {problems.map((item, idx) => {
        const [kind, step, message] = Array.isArray(item) ? item : [item?.kind, item?.step, item?.message || JSON.stringify(item)];
        return (
          <div key={idx} className="ajr-problem">
            <WarningCircle size={14} weight="fill" />
            <span className="ajr-mono">{kind || '告警'}</span>
            {step != null && <span className="ajr-muted">第 {step} 步</span>}
            <span>{message}</span>
          </div>
        );
      })}
      {total > problems.length && <p className="ajr-muted">仅显示前 {problems.length} 条，共 {total} 条告警。</p>}
    </div>
  );
}

export function AdminJobRuns({
  groups,
  title,
  fullJobMap,
  StateBadge,
  Thumb,
  busyAction,
  onCopy,
  onNavigate,
  onDeleteJob,
  owners = null,
  onOpenOwner,
  onCancelJob,
  onPublished,
}) {
  const [filter, setFilter] = useState('all');
  const [ownerFilter, setOwnerFilter] = useState('all');
  const [query, setQuery] = useState('');
  const [selectedGroupKey, setSelectedGroupKey] = useState('');
  const [selectedRunId, setSelectedRunId] = useState('');
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState('');
  const [reloadTick, setReloadTick] = useState(0);
  const [panel, setPanel] = useState('log');
  const [confirmDeleteId, setConfirmDeleteId] = useState('');
  const [publishingId, setPublishingId] = useState('');

  const ownerGroups = useMemo(
    () => (owners && ownerFilter !== 'all' ? groups.filter(g => g.owner?.id === ownerFilter) : groups),
    [groups, owners, ownerFilter],
  );

  const counts = useMemo(() => {
    const result = { all: 0, active: 0, failed: 0, done: 0 };
    for (const g of ownerGroups) {
      for (const r of g.runs) {
        for (const f of RUN_FILTERS) if (matchesFilter(r.state, f.id)) result[f.id] += 1;
      }
    }
    return result;
  }, [ownerGroups]);

  const visibleGroups = useMemo(() => {
    const q = query.trim().toLowerCase();
    return ownerGroups
      .map(g => {
        const groupHit = !q || `${g.primary.title} ${g.primary.artist} ${g.owner?.name || ''} ${g.owner?.email || ''}`.toLowerCase().includes(q);
        const runs = g.runs.filter(r => {
          if (!matchesFilter(r.state, filter)) return false;
          if (groupHit) return true;
          const full = fullJobMap.get(r.jobId);
          return `${r.jobId} ${modeLabel(r, full)}`.toLowerCase().includes(q);
        });
        return { ...g, visibleRuns: runs };
      })
      .filter(g => g.visibleRuns.length);
  }, [ownerGroups, filter, query, fullJobMap]);

  const activeGroup = groups.find(g => g.groupKey === selectedGroupKey) || null;
  const currentRun = activeGroup ? activeGroup.runs.find(r => r.jobId === selectedRunId) || activeGroup.primary : null;

  useEffect(() => {
    if (selectedGroupKey && !activeGroup) {
      setSelectedGroupKey('');
      setSelectedRunId('');
    }
  }, [selectedGroupKey, activeGroup]);

  useEffect(() => {
    if (!selectedRunId) {
      setDetail(null);
      setDetailError('');
      return undefined;
    }
    let cancelled = false;
    setDetailLoading(true);
    setDetailError('');
    fetchAdminJobDetail(selectedRunId)
      .then(res => {
        if (!cancelled) setDetail(res);
      })
      .catch(err => {
        if (!cancelled) setDetailError(err.message || '加载任务详情失败。');
      })
      .finally(() => {
        if (!cancelled) setDetailLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedRunId, reloadTick]);

  const openRun = (groupKey, jobId) => {
    setSelectedGroupKey(groupKey);
    setSelectedRunId(jobId);
    setConfirmDeleteId('');
    if (jobId !== selectedRunId) setDetail(null);
  };

  const closeDetail = () => {
    setSelectedGroupKey('');
    setSelectedRunId('');
    setConfirmDeleteId('');
  };

  const deleteRun = async jobId => {
    const remaining = activeGroup?.runs.filter(r => r.jobId !== jobId) || [];
    const ok = await onDeleteJob(jobId);
    if (!ok) return;
    setConfirmDeleteId('');
    if (remaining.length) setSelectedRunId(remaining[0].jobId);
    else closeDetail();
  };

  const songHash = group => group.runs.find(r => r.songHash)?.songHash || '';

  if (activeGroup && currentRun) {
    const full = fullJobMap.get(currentRun.jobId);
    const job = detail?.job?.id === currentRun.jobId ? detail.job : null;
    const info = job || full || {};
    const steps = info.steps || [];
    const embRuns = (detail?.job?.id === currentRun.jobId && detail.embellishments) || [];
    const problems = info.check?.problems || [];
    const problemsTotal = info.check?.problems_count ?? problems.length;
    const deleting = busyAction === `del-job:${currentRun.jobId}`;
    const hash = songHash(activeGroup);
    const resolvedSongHash = hash || (info.published?.song_id ? `song?id=${encodeURIComponent(info.published.song_id)}` : '');
    const videoInfo = info.video || full?.video || activeGroup.runs.map(r => fullJobMap.get(r.jobId)?.video).find(Boolean) || null;
    const youtubeUrl = videoInfo && videoInfo.source !== 'upload' && !videoInfo.upload_id
      ? (videoInfo.url || (videoInfo.video_id ? `https://www.youtube.com/watch?v=${videoInfo.video_id}` : ''))
      : '';
    const isRunPublished = Boolean(currentRun.published || info.published?.song_id);
    const canPublishRun = (info.state || currentRun.state) === 'done' && !isRunPublished;
    const isPublishing = publishingId === currentRun.jobId;

    const handlePublishForUser = async () => {
      if (isPublishing) return;
      setPublishingId(currentRun.jobId);
      try {
        const res = await workbenchRequest(`/jobs/${currentRun.jobId}/result`);
        const { video, tab, analysis, embellish, job: resultJob } = res;
        if (!video || !tab) throw new Error('该任务缺少可发布的谱面结果。');
        const isUpload = video.source === 'upload' || Boolean(video.upload_id);
        const songDraft = resultJob?.song_draft || {};
        const arrDraft = resultJob?.arrangement_draft || {};
        const title = String(songDraft.title || video.suggestion?.title || video.title || currentRun.title || '未命名曲谱').trim().slice(0, 100);
        const artist = String(songDraft.artist || video.suggestion?.artist || video.channel || currentRun.artist || '未知歌手').trim().slice(0, 100);
        const original = originalSinger(artist, songDraft.original_artist ?? video.suggestion?.original_artist).slice(0, 100);
        const lyricist = String(songDraft.lyricist || video.suggestion?.lyricist || '').trim().slice(0, 100);
        const composer = String(songDraft.composer || video.suggestion?.composer || '').trim().slice(0, 100);
        const allowedLanguages = new Set(['华语', '粤语', '英语', '日语', '韩语', '其他']);
        const language = allowedLanguages.has(songDraft.language) ? songDraft.language : '华语';
        const style = String(songDraft.style || '流行').trim().slice(0, 20) || '流行';
        const rawTags = String(songDraft.tags || '指弹, 流行')
          .split(/[,，、\s]+/)
          .map(t => t.trim())
          .filter(t => t && t.length <= 12);
        const tags = ['官方 AI 乐谱', ...rawTags.filter(t => t !== '官方 AI 乐谱')].slice(0, 8);
        const rawSubtitle = String(arrDraft.subtitle || `${modeLabel(currentRun, info)} 指弹版`).trim().slice(0, 60);
        const subtitle = rawSubtitle.length >= 2 ? rawSubtitle : 'AI 指弹版';
        const description = guitarDetails(subtitle).slice(0, 120);
        const level = Math.max(1, Math.min(5, Math.round(Number(arrDraft.level ?? tab.level ?? 3) || 3)));
        const keyName = String(analysis?.key?.name || 'C').trim().slice(0, 12) || 'C';
        const duration = Math.max(1, Math.min(600, Math.round(Number(video.duration || 1) || 1)));
        const source = isUpload
          ? {
              platform: 'upload',
              video_id: video.upload_id,
              video_title: String(video.file_name || video.title || title).trim().slice(0, 300),
              channel: String(video.channel || '').trim().slice(0, 200),
              duration,
              upload_date: null,
            }
          : {
              platform: 'youtube',
              video_id: video.video_id,
              video_title: String(video.title || title).trim().slice(0, 300),
              channel: String(video.channel || '').trim().slice(0, 200),
              channel_url: /^https:\/\/www\.youtube\.com\/[A-Za-z0-9@/_.-]{1,200}$/.test(video.channel_url || '') ? video.channel_url : '',
              duration,
              upload_date: /^\d{4}-\d{2}-\d{2}$/.test(video.upload_date || '') ? video.upload_date : null,
              thumbnail: /^https:\/\/i\.ytimg\.com\/vi\/[^/]+\/(maxresdefault|hqdefault)\.jpg$/.test(video.thumbnail || '')
                ? video.thumbnail
                : `https://i.ytimg.com/vi/${video.video_id}/hqdefault.jpg`,
            };
        const body = {
          song: { title, artist, ...(original && { original_artist: original }), lyricist, composer, language, style, tags },
          source,
          arrangement: { subtitle, description, level, key: keyName },
          score: tab,
          models: {
            transcription: resultJob?.options?.transcriber || 'muscriptor-large',
            arrangement: embellish?.status === 'model' ? embellish.model : 'rules',
          },
          ...(isUpload && { cover: await uploadCover(video, title, artist) }),
        };
        const published = await writeContent('/workbench/publish', 'POST', body);
        await workbenchRequest(`/jobs/${currentRun.jobId}/published`, {
          method: 'POST',
          body: JSON.stringify({ song_id: published.song_id, arrangement_id: published.arrangement_id }),
        }).catch(() => {});
        await loadCatalog().catch(() => {});
        window.dispatchEvent(new CustomEvent('classroom:toast', { detail: { message: '已帮用户发布到曲库（官方 AI 乐谱）。', tone: 'info' } }));
        setReloadTick(t => t + 1);
        await onPublished?.(published);
      } catch (err) {
        window.dispatchEvent(new CustomEvent('classroom:toast', { detail: { message: err?.message || '发布失败，请稍后重试。', tone: 'error' } }));
      } finally {
        setPublishingId('');
      }
    };

    const facts = [
      ['转录模型', modeLabel(currentRun, info)],
      ['加花模型', String(info.arranger_label || currentRun.arranger || '').replace(/[（(][^）)]*中转站[^）)]*[）)]/g, '').trim() || '—'],
      ['执行设备', info.remote_device || info.device_label || '—'],
      ['处理耗时', formatSeconds(info.elapsed_seconds)],
      ['乐理信息', musicFacts(currentRun, info) || '—'],
      [
        '音符与谱面',
        info.analysis
          ? `音符 ${info.analysis.raw_notes ?? '—'} · 事件 ${info.check?.events ?? '—'}`
          : '—',
      ],
      ['创建时间', formatStamp(info.created_at || currentRun.time)],
      ['更新时间', formatStamp(info.updated_at)],
    ];

    return (
      <div className="ajr ajr-detail">
        <div className="ajr-detail-top">
          <button type="button" className="admin-btn compact" onClick={closeDetail}>
            <ArrowLeft size={14} />
            返回列表
          </button>
          <Thumb src={activeGroup.primary.cover} FallbackIcon={Waveform} className="ajr-detail-cover" />
          <div className="ajr-detail-title">
            <strong title={activeGroup.primary.title}>{activeGroup.primary.title}</strong>
            <small>
              {[activeGroup.primary.artist, `${activeGroup.runs.length} 个任务`].filter(Boolean).join(' · ')}
            </small>
          </div>
          {activeGroup.owner && (
            <button
              type="button"
              className="ajr-owner is-button"
              disabled={!onOpenOwner || !activeGroup.owner.uid}
              onClick={() => onOpenOwner?.(activeGroup.owner.uid)}
              title={onOpenOwner && activeGroup.owner.uid ? '查看这位用户' : undefined}
            >
              <User size={13} />
              {activeGroup.owner.name}
            </button>
          )}
          {youtubeUrl && (
            <a
              className="ajr-yt-link"
              href={youtubeUrl}
              target="_blank"
              rel="noreferrer"
              title={`定位到 YouTube 原视频：${youtubeUrl}`}
            >
              <YoutubeLogo size={15} weight="fill" />
              <span className="ajr-mono">{youtubeUrl}</span>
              <ArrowSquareOut size={12} />
            </a>
          )}
          {canPublishRun && (
            <button
              type="button"
              className="admin-btn compact primary"
              disabled={isPublishing}
              onClick={handlePublishForUser}
            >
              <CloudArrowUp size={14} />
              {isPublishing ? '发布中…' : '帮用户发布'}
            </button>
          )}
          {resolvedSongHash && (
            <button type="button" className="admin-btn compact" onClick={() => onNavigate(resolvedSongHash)}>
              <ArrowSquareOut size={13} />
              查看曲谱
            </button>
          )}
        </div>

        <div className="ajr-detail-grid">
          <div className="ajr-runnav" role="navigation" aria-label="本曲任务">
            <div className="ajr-runnav-label">本曲任务（{activeGroup.runs.length}）</div>
            {activeGroup.runs.map(run => {
              const runFull = fullJobMap.get(run.jobId);
              const active = run.jobId === currentRun.jobId;
              return (
                <button
                  key={run.jobId}
                  type="button"
                  className={`ajr-runnav-item ${active ? 'is-active' : ''}`}
                  aria-current={active ? 'true' : undefined}
                  onClick={() => openRun(activeGroup.groupKey, run.jobId)}
                >
                  <span className={`ajr-dot state-${run.state}`} aria-hidden="true" />
                  <span className="ajr-runnav-main">
                    <strong>{modeLabel(run, runFull)}</strong>
                    <small className="ajr-mono">{run.jobId.slice(0, 12)}</small>
                    <small>
                      {formatSeconds(runFull?.elapsed_seconds)} · {formatStamp(run.time)}
                    </small>
                  </span>
                  <StateBadge state={run.state} />
                </button>
              );
            })}
          </div>

          <section className="ajr-inspector" aria-live="polite">
            <header className="ajr-insp-head">
              <div className="ajr-insp-title">
                <div className="admin-chip-row">
                  <h5>{modeLabel(currentRun, info)}</h5>
                  <StateBadge state={info.state || currentRun.state} />
                  <span className={`admin-badge ${currentRun.published ? 'teal' : 'sand'}`}>
                    {currentRun.published ? '已发布' : '未发布'}
                  </span>
                </div>
                <button type="button" className="ajr-id" onClick={() => onCopy(currentRun.jobId)} title="复制任务 ID">
                  <span className="ajr-mono">{currentRun.jobId}</span>
                  <Copy size={12} />
                </button>
              </div>
              <div className="ajr-insp-actions">
                <button
                  type="button"
                  className="aum-icon-btn"
                  title="刷新任务状态与日志"
                  aria-label="刷新任务状态与日志"
                  disabled={detailLoading}
                  onClick={() => setReloadTick(t => t + 1)}
                >
                  <ArrowClockwise size={14} className={detailLoading ? 'ajr-spin' : ''} />
                </button>
                <button
                  type="button"
                  className="admin-btn compact primary"
                  onClick={() => onNavigate(`workbench?job=${encodeURIComponent(currentRun.jobId)}`)}
                >
                  <ArrowSquareOut size={13} />
                  打开工作台
                </button>
                {onCancelJob && ACTIVE_STATES.has(currentRun.state) && (
                  <button
                    type="button"
                    className="admin-btn compact"
                    title="停止这个正在运行或排队的任务"
                    onClick={() => void onCancelJob(currentRun.jobId)}
                  >
                    <StopCircle size={13} />
                    取消任务
                  </button>
                )}
                <button
                  type="button"
                  className="admin-btn compact danger"
                  title="删除此任务（按住 Shift 点击可直接删除）"
                  disabled={ACTIVE_STATES.has(currentRun.state) || deleting}
                  onClick={event => {
                    if (event.shiftKey) {
                      void deleteRun(currentRun.jobId);
                      return;
                    }
                    setConfirmDeleteId(confirmDeleteId === currentRun.jobId ? '' : currentRun.jobId);
                  }}
                >
                  <Trash size={13} />
                  删除
                </button>
              </div>
            </header>

            {confirmDeleteId === currentRun.jobId && (
              <div className="aum-inline-confirm">
                <span>
                  确认删除任务「{currentRun.title}」（{currentRun.jobId}）及其产物文件？
                </span>
                <div className="admin-chip-row">
                  <button type="button" className="admin-btn compact" onClick={() => setConfirmDeleteId('')}>
                    取消
                  </button>
                  <button type="button" className="admin-btn compact danger" disabled={deleting} onClick={() => deleteRun(currentRun.jobId)}>
                    {deleting ? '删除中…' : '确认删除'}
                  </button>
                </div>
              </div>
            )}

            {detailError && (
              <div className="aum-feedback is-error" style={{ margin: 0 }}>
                <Warning size={15} weight="fill" />
                <span>{detailError}</span>
              </div>
            )}

            {info.error && (
              <div className="ajr-error">
                <XCircle size={16} weight="fill" />
                <div>
                  <strong>失败原因</strong>
                  <p>{info.error}</p>
                </div>
              </div>
            )}

            <dl className="ajr-facts">
              {facts.map(([label, value]) => (
                <div key={label}>
                  <dt>{label}</dt>
                  <dd title={value}>{value}</dd>
                </div>
              ))}
            </dl>

            <div className="ajr-section">
              <div className="ajr-section-head">
                <h6>处理流程</h6>
                <StepBar steps={steps} />
              </div>
              {steps.length ? (
                <ol className="ajr-timeline">
                  {steps.map(step => {
                    const duration =
                      step.started_at && step.finished_at ? step.finished_at - step.started_at : null;
                    return (
                      <li key={step.id} className={`ajr-tl-item state-${step.state}`}>
                        <span className="ajr-tl-icon">
                          <StepIcon state={step.state} />
                        </span>
                        <div className="ajr-tl-main">
                          <div className="ajr-tl-row">
                            <strong>{step.label}</strong>
                            <StateBadge state={step.state} />
                            {step.state === 'running' && step.progress > 0 && (
                              <span className="ajr-muted">{Math.round(step.progress * 100)}%</span>
                            )}
                          </div>
                          {step.detail && <p>{step.detail}</p>}
                        </div>
                        <div className="ajr-tl-time">
                          <span>{duration != null ? formatSeconds(duration) : ''}</span>
                          <small className="ajr-mono">{formatClock(step.started_at)}</small>
                        </div>
                      </li>
                    );
                  })}
                </ol>
              ) : (
                <p className="ajr-muted">该任务没有记录处理步骤。</p>
              )}
            </div>

            <div className="ajr-section">
              <div className="ajr-panel-tabs" role="tablist" aria-label="任务记录">
                {[
                  { id: 'log', label: '运行日志', Icon: TerminalWindow },
                  { id: 'emb', label: `加花模型（${embRuns.length}）`, Icon: Sparkle },
                  { id: 'problems', label: `谱面告警（${problemsTotal}）`, Icon: WarningCircle },
                ].map(({ id, label, Icon }) => (
                  <button
                    key={id}
                    type="button"
                    role="tab"
                    aria-selected={panel === id}
                    className={`ajr-panel-tab ${panel === id ? 'is-active' : ''}`}
                    onClick={() => setPanel(id)}
                  >
                    <Icon size={14} />
                    {label}
                  </button>
                ))}
              </div>
              {detailLoading && !detail ? (
                <div className="ajr-empty-panel">
                  <CircleNotch size={20} className="ajr-spin" />
                  <span>正在加载日志与模型记录…</span>
                </div>
              ) : panel === 'log' ? (
                <LogViewer log={detail?.job?.id === currentRun.jobId ? detail.log : ''} onCopy={onCopy} />
              ) : panel === 'emb' ? (
                <EmbellishmentList runs={embRuns} />
              ) : (
                <ProblemList problems={problems} total={problemsTotal} />
              )}
            </div>
          </section>
        </div>
      </div>
    );
  }

  return (
    <div className="ajr">
      <div className="ajr-toolbar">
        <h4>
          <Waveform size={16} weight="duotone" />
          {title}
        </h4>
        <div className="ajr-toolbar-tools">
          <div className="ajr-seg" role="tablist" aria-label="按状态筛选任务">
            {RUN_FILTERS.map(f => (
              <button
                key={f.id}
                type="button"
                role="tab"
                aria-selected={filter === f.id}
                className={`ajr-seg-btn ${filter === f.id ? 'is-active' : ''}`}
                onClick={() => setFilter(f.id)}
              >
                {f.label}
                <span>{counts[f.id]}</span>
              </button>
            ))}
          </div>
          {owners && (
            <label className="ajr-owner-filter">
              <User size={13} />
              <select value={ownerFilter} onChange={e => setOwnerFilter(e.target.value)} aria-label="按用户筛选">
                <option value="all">全部用户（{owners.length}）</option>
                {owners.map(o => (
                  <option key={o.id} value={o.id}>
                    {o.name}（{o.count}）
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="ajr-search">
            <MagnifyingGlass size={13} />
            <input
              type="search"
              value={query}
              onChange={e => setQuery(e.target.value)}
              placeholder={owners ? '歌名、歌手、用户或任务 ID' : '歌名、歌手或任务 ID'}
              aria-label={owners ? '搜索歌名、歌手、用户或任务 ID' : '搜索歌名、歌手或任务 ID'}
            />
          </label>
        </div>
      </div>

      {visibleGroups.length ? (
        <div className="ajr-groups" role="list">
          {visibleGroups.map(group => {
            const runs = group.visibleRuns;
            const doneCount = runs.filter(r => r.state === 'done').length;
            const failedCount = runs.filter(r => FAILED_STATES.has(r.state)).length;
            const activeCount = runs.filter(r => ACTIVE_STATES.has(r.state)).length;
            const firstError = runs.map(r => fullJobMap.get(r.jobId)?.error).find(Boolean);
            const shownModes = runs.slice(0, 4);
            const open = () => openRun(group.groupKey, runs[0].jobId);
            return (
              <div
                key={group.groupKey}
                role="listitem"
                tabIndex={0}
                className={`ajr-song ${failedCount ? 'has-failed' : ''} ${activeCount ? 'has-active' : ''}`}
                aria-label={`查看《${group.primary.title}》的 ${runs.length} 个任务与日志`}
                onClick={open}
                onKeyDown={event => {
                  if (event.target !== event.currentTarget) return;
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    open();
                  }
                }}
              >
                <Thumb src={group.primary.cover} FallbackIcon={Waveform} className="ajr-song-cover" />
                <div className="ajr-song-main">
                  <div className="ajr-song-title">
                    <strong title={group.primary.title}>{group.primary.title}</strong>
                    <span className={`admin-badge ${group.published ? 'teal' : 'sand'}`}>{group.published ? '已发布' : '未发布'}</span>
                  </div>
                  <small className="ajr-song-sub">
                    {group.owner && (
                      <span className="ajr-owner">
                        <User size={11} />
                        {group.owner.name}
                      </span>
                    )}
                    {[group.primary.artist, `最近 ${formatStamp(group.latestTime)}`].filter(Boolean).join(' · ')}
                  </small>
                  <div className="ajr-song-modes">
                    {shownModes.map(run => {
                      const full = fullJobMap.get(run.jobId);
                      const label = full?.dettato_input_label || run.dettato_input || full?.transcriber_label || run.transcriber || '任务';
                      return (
                        <span key={run.jobId} className={`ajr-mode-chip state-${run.state}`} title={`${modeLabel(run, full)} · ${run.jobId}`}>
                          <i aria-hidden="true" />
                          {label}
                        </span>
                      );
                    })}
                    {runs.length > shownModes.length && <span className="ajr-mode-chip is-more">+{runs.length - shownModes.length}</span>}
                  </div>
                  {firstError && (
                    <small className="ajr-song-error" title={firstError}>
                      <XCircle size={12} weight="fill" />
                      {firstError}
                    </small>
                  )}
                </div>
                <div className="ajr-song-stats" aria-label="任务状态统计">
                  <span className="ajr-song-total">
                    <b>{runs.length}</b>个任务
                  </span>
                  <span className="ajr-song-counts">
                    {doneCount > 0 && (
                      <span className="is-done" title="已完成">
                        <CheckCircle size={13} weight="fill" />
                        {doneCount}
                      </span>
                    )}
                    {activeCount > 0 && (
                      <span className="is-active" title="进行中">
                        <CircleNotch size={13} weight="bold" />
                        {activeCount}
                      </span>
                    )}
                    {failedCount > 0 && (
                      <span className="is-failed" title="失败">
                        <XCircle size={13} weight="fill" />
                        {failedCount}
                      </span>
                    )}
                  </span>
                </div>
                <CaretRight size={16} className="ajr-song-caret" aria-hidden="true" />
              </div>
            );
          })}
        </div>
      ) : (
        <p className="aum-muted-note">{groups.length ? '没有符合筛选条件的任务。' : '暂无符合条件的工作台制作记录。'}</p>
      )}
    </div>
  );
}
