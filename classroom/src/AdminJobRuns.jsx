import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowClockwise,
  ArrowLeft,
  ArrowSquareOut,
  CheckCircle,
  Circle,
  CircleNotch,
  Copy,
  MagnifyingGlass,
  MinusCircle,
  Sparkle,
  TerminalWindow,
  Trash,
  Warning,
  WarningCircle,
  Waveform,
  XCircle,
} from '@phosphor-icons/react';
import { fetchAdminJobDetail } from './admin-api.js';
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
}) {
  const [filter, setFilter] = useState('all');
  const [query, setQuery] = useState('');
  const [selectedGroupKey, setSelectedGroupKey] = useState('');
  const [selectedRunId, setSelectedRunId] = useState('');
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState('');
  const [reloadTick, setReloadTick] = useState(0);
  const [panel, setPanel] = useState('log');
  const [confirmDeleteId, setConfirmDeleteId] = useState('');

  const counts = useMemo(() => {
    const result = { all: 0, active: 0, failed: 0, done: 0 };
    for (const g of groups) {
      for (const r of g.runs) {
        for (const f of RUN_FILTERS) if (matchesFilter(r.state, f.id)) result[f.id] += 1;
      }
    }
    return result;
  }, [groups]);

  const visibleGroups = useMemo(() => {
    const q = query.trim().toLowerCase();
    return groups
      .map(g => {
        const groupHit = !q || `${g.primary.title} ${g.primary.artist}`.toLowerCase().includes(q);
        const runs = g.runs.filter(r => {
          if (!matchesFilter(r.state, filter)) return false;
          if (groupHit) return true;
          const full = fullJobMap.get(r.jobId);
          return `${r.jobId} ${modeLabel(r, full)}`.toLowerCase().includes(q);
        });
        return { ...g, visibleRuns: runs };
      })
      .filter(g => g.visibleRuns.length);
  }, [groups, filter, query, fullJobMap]);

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
    const facts = [
      ['转录模型', modeLabel(currentRun, info)],
      ['加花模型', info.arranger_label || currentRun.arranger || '—'],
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
          {hash && (
            <button type="button" className="admin-btn compact" onClick={() => onNavigate(hash)}>
              <ArrowSquareOut size={13} />
              歌曲页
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
          <label className="ajr-search">
            <MagnifyingGlass size={13} />
            <input
              type="search"
              value={query}
              onChange={e => setQuery(e.target.value)}
              placeholder="歌名、歌手或任务 ID"
              aria-label="搜索歌名、歌手或任务 ID"
            />
          </label>
        </div>
      </div>

      {visibleGroups.length ? (
        <div className="ajr-groups">
          {visibleGroups.map(group => {
            const hash = songHash(group);
            const failed = group.runs.filter(r => FAILED_STATES.has(r.state)).length;
            const active = group.runs.filter(r => ACTIVE_STATES.has(r.state)).length;
            return (
              <section key={group.groupKey} className="ajr-group">
                <header className="ajr-group-head">
                  <Thumb src={group.primary.cover} FallbackIcon={Waveform} className="ajr-group-cover" />
                  <div className="ajr-group-title">
                    <strong title={group.primary.title}>{group.primary.title}</strong>
                    <small>
                      {[group.primary.artist, `${group.runs.length} 个任务`, `最近 ${formatStamp(group.latestTime)}`]
                        .filter(Boolean)
                        .join(' · ')}
                    </small>
                  </div>
                  <div className="admin-chip-row ajr-group-badges">
                    {active > 0 && <span className="admin-badge orange">{active} 进行中</span>}
                    {failed > 0 && <span className="admin-badge danger">{failed} 失败</span>}
                    <span className={`admin-badge ${group.published ? 'teal' : 'sand'}`}>{group.published ? '已发布' : '未发布'}</span>
                    {hash && (
                      <button type="button" className="admin-btn compact" onClick={() => onNavigate(hash)}>
                        <ArrowSquareOut size={13} />
                        歌曲页
                      </button>
                    )}
                  </div>
                </header>

                <div className="ajr-table" role="table" aria-label={`${group.primary.title} 的任务`}>
                  <div className="ajr-tr ajr-th" role="row">
                    <span role="columnheader">状态</span>
                    <span role="columnheader">转录模式</span>
                    <span role="columnheader">任务 ID</span>
                    <span role="columnheader">处理步骤</span>
                    <span role="columnheader">乐理</span>
                    <span role="columnheader">耗时</span>
                    <span role="columnheader">创建时间</span>
                    <span role="columnheader" className="ajr-th-actions">
                      操作
                    </span>
                  </div>
                  {group.visibleRuns.map(run => {
                    const full = fullJobMap.get(run.jobId);
                    return (
                      <div
                        key={run.jobId}
                        role="row"
                        tabIndex={0}
                        className={`ajr-tr ajr-row state-${run.state}`}
                        aria-label={`查看任务 ${run.jobId} 的状态与日志`}
                        onClick={() => openRun(group.groupKey, run.jobId)}
                        onKeyDown={event => {
                          if (event.target !== event.currentTarget) return;
                          if (event.key === 'Enter' || event.key === ' ') {
                            event.preventDefault();
                            openRun(group.groupKey, run.jobId);
                          }
                        }}
                      >
                        <span role="cell">
                          <StateBadge state={run.state} />
                        </span>
                        <span role="cell" className="ajr-cell-mode">
                          <strong>{full?.transcriber_label || run.transcriber || '—'}</strong>
                          {(full?.dettato_input_label || run.dettato_input) && (
                            <small>{full?.dettato_input_label || run.dettato_input}</small>
                          )}
                        </span>
                        <span role="cell" className="ajr-cell-id">
                          <span className="ajr-mono" title={run.jobId}>
                            {run.jobId.slice(0, 12)}
                          </span>
                          <button
                            type="button"
                            className="ajr-mini-btn"
                            title="复制任务 ID"
                            aria-label={`复制任务 ID ${run.jobId}`}
                            onClick={event => {
                              event.stopPropagation();
                              onCopy(run.jobId);
                            }}
                          >
                            <Copy size={12} />
                          </button>
                        </span>
                        <span role="cell">
                          <StepBar steps={full?.steps} />
                        </span>
                        <span role="cell" className="ajr-cell-muted">
                          {musicFacts(run, full, false) || '—'}
                        </span>
                        <span role="cell" className="ajr-cell-num">
                          {formatSeconds(full?.elapsed_seconds)}
                        </span>
                        <span role="cell" className="ajr-cell-num ajr-cell-muted">
                          {formatStamp(run.time)}
                        </span>
                        <span role="cell" className="ajr-cell-actions">
                          <button
                            type="button"
                            className="ajr-mini-btn is-labeled"
                            onClick={event => {
                              event.stopPropagation();
                              openRun(group.groupKey, run.jobId);
                            }}
                          >
                            <TerminalWindow size={13} />
                            日志
                          </button>
                          <button
                            type="button"
                            className="ajr-mini-btn"
                            title="在工作台打开"
                            aria-label={`在工作台打开任务 ${run.jobId}`}
                            onClick={event => {
                              event.stopPropagation();
                              onNavigate(`workbench?job=${encodeURIComponent(run.jobId)}`);
                            }}
                          >
                            <ArrowSquareOut size={13} />
                          </button>
                        </span>
                        {FAILED_STATES.has(run.state) && full?.error && (
                          <span className="ajr-row-error" role="cell">
                            <XCircle size={12} weight="fill" />
                            {full.error}
                          </span>
                        )}
                      </div>
                    );
                  })}
                </div>
              </section>
            );
          })}
        </div>
      ) : (
        <p className="aum-muted-note">{groups.length ? '没有符合筛选条件的任务。' : '暂无符合条件的工作台制作记录。'}</p>
      )}
    </div>
  );
}
