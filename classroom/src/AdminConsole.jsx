import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  ArrowLeft,
  ArrowSquareOut,
  ArrowsClockwise,
  BookOpen,
  CaretDown,
  CaretRight,
  CaretUp,
  CheckCircle,
  Clock,
  Copy,
  Cpu,
  Envelope,
  FileAudio,
  House,
  Key,
  LinkSimple,
  Lock,
  MagnifyingGlass,
  MusicNotes,
  Phone,
  ShieldCheck,
  Sliders,
  Sparkle,
  SquaresFour,
  StopCircle,
  TerminalWindow,
  UserCircle,
  Users,
  Warning,
  WarningCircle,
  Waveform,
  X,
  XCircle,
} from '@phosphor-icons/react';
import { ClassroomHeader } from './ClassroomHeader.jsx';
import { PageHeader } from './PageLayout.jsx';
import { useAccount } from './account-context.js';
import { useCloudState, localDay } from './useCloudState.js';
import { lockPageScroll } from './overlay-lifecycle.js';
import {
  cancelWorkbenchJob,
  checkAdminAccess,
  fetchAdminJobDetail,
  fetchAdminOverview,
  setUserAdminRole,
} from './admin-api.js';
import { videoCover } from './workbench-api.js';
import './admin-console.css';

const assets = import.meta.env.BASE_URL + 'assets/';

const STATE_META = {
  done: { label: '已完成', tone: 'sage' },
  running: { label: '运行中', tone: 'orange' },
  queued: { label: '排队中', tone: 'sand' },
  failed: { label: '失败', tone: 'danger' },
  error: { label: '失败', tone: 'danger' },
  cancelled: { label: '已取消', tone: 'sand' },
  warning: { label: '告警', tone: 'orange' },
  pending: { label: '待执行', tone: 'sand' },
  skipped: { label: '已跳过', tone: 'sand' },
};

const EMBELLISH_STATUS_META = {
  model: { label: '模型挑选', tone: 'purple' },
  rules: { label: '仅规则加花', tone: 'sand' },
  fallback: { label: '规则回退', tone: 'orange' },
  error: { label: '调用失败', tone: 'danger' },
};

function formatDateTime(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
}

function formatShortTime(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false });
}

function formatDuration(seconds) {
  if (seconds === null || seconds === undefined || Number.isNaN(Number(seconds))) return '—';
  const total = Math.round(Number(seconds));
  if (total < 60) return `${total} 秒`;
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m} 分 ${String(s).padStart(2, '0')} 秒`;
}

function formatBytes(bytes) {
  if (!bytes) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
}

function formatNumber(n) {
  if (n === null || n === undefined) return '—';
  return Number(n).toLocaleString('zh-CN');
}

function formatPercent(ratio) {
  if (ratio === null || ratio === undefined) return '—';
  return `${Math.round(Number(ratio) * 100)}%`;
}

function StateBadge({ state }) {
  const meta = STATE_META[state] || { label: state || '未知', tone: 'sand' };
  return <span className={`admin-badge ${meta.tone}`}>{meta.label}</span>;
}

function UserAvatar({ user, size = 32 }) {
  const name = user.display_name || user.email || user.uid || '';
  if (user.photo_url) {
    return <img className="admin-avatar" style={{ width: size, height: size }} src={user.photo_url} alt="" />;
  }
  return (
    <span className="admin-avatar-fallback" style={{ width: size, height: size, fontSize: Math.round(size * 0.4) }} aria-hidden="true">
      {(name || '访').slice(0, 1).toUpperCase()}
    </span>
  );
}

function DeviceRow({ dev, transcriberLabels }) {
  const detail = String(dev.detail || '').trim();
  const lines = detail.split(/[；;]\s*/).map(line => line.trim()).filter(Boolean);
  const isLong = detail.length > 72 || lines.length > 1;
  const tone = dev.available ? 'online' : 'offline';
  return (
    <li className={`admin-device-row is-${tone}`}>
      <span className="admin-device-status" aria-hidden="true" />
      <div className="admin-device-body">
        <div className="admin-device-title">
          <strong>{dev.label}</strong>
          <span className={`admin-badge ${dev.available ? 'sage' : 'sand'}`}>{dev.available ? '在线可用' : '离线'}</span>
        </div>
        {!detail ? (
          <p className="admin-device-detail">暂无详细说明</p>
        ) : isLong ? (
          <details className="admin-device-more">
            <summary>
              <CaretRight size={12} weight="bold" />
              <span className="admin-device-summary-text">{lines[0] || detail}</span>
              <span className="admin-device-summary-hint">
                <span className="when-closed">{dev.available ? '展开详情' : '错误详情'}</span>
                <span className="when-open">收起</span>
              </span>
            </summary>
            <pre>{lines.join('\n')}</pre>
          </details>
        ) : (
          <p className="admin-device-detail">{detail}</p>
        )}
      </div>
      <div className="admin-device-tags">
        {dev.device && <span className="admin-badge orange">{dev.device}</span>}
        {(dev.transcribers || []).map(t => (
          <span key={t} className="admin-badge purple">
            {transcriberLabels?.[t] || t}
          </span>
        ))}
      </div>
    </li>
  );
}

function openHash(hash) {
  window.location.hash = hash;
}

function notifyToast(message, tone = 'info') {
  window.dispatchEvent(new CustomEvent('classroom:toast', { detail: { message, tone } }));
}

export default function AdminConsole() {
  const account = useAccount();
  const [saved] = useCloudState('favorites', []);
  const [checkins, setCheckins] = useCloudState('checkins', []);
  const signedIn = Boolean(account.user && !account.user.isAnonymous);

  const [access, setAccess] = useState({ loading: true, allowed: false, email: '', error: '' });
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [tab, setTab] = useState('overview');

  // Users tab state
  const [userSearch, setUserSearch] = useState('');
  const [userScope, setUserScope] = useState('registered');
  const [selectedUserUid, setSelectedUserUid] = useState(null);
  const [roleBusyUid, setRoleBusyUid] = useState('');

  // Jobs tab state
  const [jobSearch, setJobSearch] = useState('');
  const [jobStateFilter, setJobStateFilter] = useState('all');
  const [jobSourceFilter, setJobSourceFilter] = useState('all');
  const [selectedJobId, setSelectedJobId] = useState('');
  const [jobDetail, setJobDetail] = useState(null);
  const [jobDetailLoading, setJobDetailLoading] = useState(false);

  // Mode tasks tab state
  const [modeSearch, setModeSearch] = useState('');
  const [modeFilter, setModeFilter] = useState('all');

  // Embellishment tab state
  const [embellishSearch, setEmbellishSearch] = useState('');
  const [embellishModelFilter, setEmbellishModelFilter] = useState('all');
  const [expandedEmbellishId, setExpandedEmbellishId] = useState('');

  // Catalog tab state
  const [catalogSearch, setCatalogSearch] = useState('');

  useEffect(() => {
    const previous = document.title;
    document.title = '管理员控制台 · 谱芽岛';
    return () => {
      document.title = previous;
    };
  }, []);

  const selectedUser = useMemo(
    () => (data?.users || []).find(item => item.uid === selectedUserUid) || null,
    [data?.users, selectedUserUid],
  );

  useEffect(() => {
    if (!selectedUser) return undefined;
    const unlock = lockPageScroll();
    const onKeyDown = event => {
      if (event.key === 'Escape') setSelectedUserUid(null);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      unlock();
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [selectedUser]);

  const loadOverview = useCallback(async (force = false) => {
    setLoading(true);
    setError('');
    try {
      const result = await fetchAdminOverview({ refresh: force });
      setData(result);
    } catch (err) {
      setError(err.message || '加载管理数据失败。');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    if (!signedIn) {
      setAccess({ loading: false, allowed: false, email: '', error: '' });
      setData(null);
      return;
    }
    setAccess({ loading: true, allowed: false, email: account.user.email || '', error: '' });
    checkAdminAccess()
      .then(res => {
        if (!active) return;
        const allowed = Boolean(res?.is_admin);
        setAccess({ loading: false, allowed, email: res?.email || account.user.email || '', error: '' });
        if (allowed) {
          void loadOverview(false);
        }
      })
      .catch(err => {
        if (!active) return;
        setAccess({
          loading: false,
          allowed: false,
          email: account.user?.email || '',
          error: err.message || '权限校验失败。',
        });
      });
    return () => {
      active = false;
    };
  }, [signedIn, account.user?.uid, account.user?.email, loadOverview]);

  const inspectJob = async jobId => {
    if (selectedJobId === jobId) {
      setSelectedJobId('');
      setJobDetail(null);
      return;
    }
    setSelectedJobId(jobId);
    setJobDetail(null);
    setJobDetailLoading(true);
    try {
      const detail = await fetchAdminJobDetail(jobId);
      setJobDetail(detail);
    } catch (err) {
      notifyToast(err.message || '读取任务详情失败。', 'error');
    } finally {
      setJobDetailLoading(false);
    }
  };

  const handleToggleRole = async userRow => {
    setRoleBusyUid(userRow.uid);
    try {
      const updated = await setUserAdminRole(userRow.uid, !userRow.is_admin);
      setData(prev => {
        if (!prev) return prev;
        const nextUsers = prev.users.map(item => (item.uid === userRow.uid ? { ...item, ...updated } : item));
        const adminCount = nextUsers.filter(item => item.is_admin).length;
        return {
          ...prev,
          users: nextUsers,
          summary: { ...prev.summary, users_admin: adminCount },
        };
      });
      notifyToast(
        updated.is_admin
          ? `已将 ${updated.email || updated.uid} 设为管理员。`
          : `已取消 ${updated.email || updated.uid} 的管理员权限。`,
        'success',
      );
    } catch (err) {
      notifyToast(err.message || '更新管理员权限失败。', 'error');
    } finally {
      setRoleBusyUid('');
    }
  };

  const handleCancelJob = async jobId => {
    try {
      await cancelWorkbenchJob(jobId);
      notifyToast(`已发送取消指令（任务 ${jobId}）。`, 'info');
      void loadOverview(true);
    } catch (err) {
      notifyToast(err.message || '取消任务失败。', 'error');
    }
  };

  const copyText = text => {
    navigator.clipboard?.writeText(text).then(
      () => notifyToast('已复制到剪贴板。', 'success'),
      () => notifyToast('复制失败，请手动选中复制。', 'warning'),
    );
  };

  const filteredUsers = useMemo(() => {
    const list = data?.users || [];
    const q = userSearch.trim().toLowerCase();
    return list.filter(u => {
      if (userScope === 'registered' && u.is_anonymous) return false;
      if (userScope === 'admin' && !u.is_admin) return false;
      if (!q) return true;
      const hay = [
        u.uid,
        u.email,
        u.display_name,
        u.phone_number,
        ...(u.providers || []).map(p => `${p.provider_id} ${p.label} ${p.email}`),
        ...(u.songs || []).map(s => `${s.title} ${s.artist}`),
      ]
        .join(' ')
        .toLowerCase();
      return hay.includes(q);
    });
  }, [data?.users, userSearch, userScope]);

  const filteredJobs = useMemo(() => {
    const list = data?.jobs || [];
    const q = jobSearch.trim().toLowerCase();
    return list.filter(j => {
      if (jobStateFilter === 'published' && !j.published) return false;
      if (jobStateFilter === 'running' && !['running', 'queued'].includes(j.state)) return false;
      if (jobStateFilter === 'failed' && !['failed', 'error'].includes(j.state)) return false;
      if (!['all', 'published', 'running', 'failed'].includes(jobStateFilter) && j.state !== jobStateFilter) return false;
      const source = j.video?.source === 'upload' ? 'upload' : 'youtube';
      if (jobSourceFilter !== 'all' && source !== jobSourceFilter) return false;
      if (!q) return true;
      const hay = [
        j.id,
        j.song_title,
        j.artist,
        j.owner_name,
        j.owner_uid,
        j.transcriber_label,
        j.arranger_label,
        j.device_label,
        j.dettato_input_label,
      ]
        .join(' ')
        .toLowerCase();
      return hay.includes(q);
    });
  }, [data?.jobs, jobSearch, jobStateFilter, jobSourceFilter]);

  const filteredModeGroups = useMemo(() => {
    const groups = data?.mode_tasks?.groups || [];
    const q = modeSearch.trim().toLowerCase();
    return groups
      .map(group => {
        const runs = group.runs.filter(run => {
          if (modeFilter === 'muscriptor-large' && run.transcriber !== 'muscriptor-large') return false;
          if (modeFilter === 'dettato' && run.transcriber !== 'dettato') return false;
          if (['vocal', 'mix', 'mix-refined', 'vocal-refined'].includes(modeFilter) && run.dettato_input !== modeFilter) return false;
          return true;
        });
        return { ...group, runs };
      })
      .filter(group => {
        if (!group.runs.length) return false;
        if (!q) return true;
        const hay = `${group.song_title} ${group.artist} ${group.group_id} ${group.runs.map(r => `${r.job_id} ${r.transcriber_label} ${r.dettato_input_label}`).join(' ')}`.toLowerCase();
        return hay.includes(q);
      });
  }, [data?.mode_tasks?.groups, modeSearch, modeFilter]);

  const filteredEmbellishRuns = useMemo(() => {
    const runs = data?.embellishment?.runs || [];
    const q = embellishSearch.trim().toLowerCase();
    return runs.filter(run => {
      if (embellishModelFilter !== 'all' && run.model !== embellishModelFilter) return false;
      if (!q) return true;
      const hay = `${run.job_id} ${run.song_title} ${run.artist} ${run.model} ${run.model_label} ${run.summary}`.toLowerCase();
      return hay.includes(q);
    });
  }, [data?.embellishment?.runs, embellishSearch, embellishModelFilter]);

  const filteredCatalogSongs = useMemo(() => {
    const songs = data?.catalog?.songs || [];
    const q = catalogSearch.trim().toLowerCase();
    if (!q) return songs;
    return songs.filter(s => `${s.id} ${s.title} ${s.artist} ${s.instrument} ${s.key} ${(s.tags || []).join(' ')}`.toLowerCase().includes(q));
  }, [data?.catalog?.songs, catalogSearch]);

  const header = (
    <PageHeader>
      <ClassroomHeader
        idPrefix="admin-header"
        assets={assets}
        savedCount={saved.length}
        checkedIn={checkins.includes(localDay())}
        onHome={() => openHash('')}
        onResults={text => openHash('scores?q=' + encodeURIComponent(text || ''))}
        onCommunity={() => {
          sessionStorage.setItem('classroom.pendingHomeAction', JSON.stringify({ action: 'community', value: '推荐' }));
          openHash('');
        }}
        onOpen={value => {
          sessionStorage.setItem('classroom.pendingHomeAction', JSON.stringify({ action: 'open', value }));
          openHash('');
        }}
        onCheckIn={() => setCheckins(days => [...new Set([...days, localDay()])].slice(-1000))}
      />
    </PageHeader>
  );

  if (!signedIn) {
    return (
      <>
        {header}
        <main className="admin-page is-guard">
          <section className="admin-guard">
            <ShieldCheck size={42} weight="duotone" color="#d96a48" />
            <h1>管理员控制台</h1>
            <p>请使用管理员账号登录后查看全站用户、转换任务、模式任务、加花模型与曲库数据。</p>
            <div className="admin-hero-actions">
              <button className="admin-btn primary" onClick={account.openLogin}>
                <Lock size={15} />
                立即登录
              </button>
              <button className="admin-btn" onClick={() => openHash('')}>
                <ArrowLeft size={15} />
                返回首页
              </button>
            </div>
          </section>
        </main>
      </>
    );
  }

  if (access.loading) {
    return (
      <>
        {header}
        <main className="admin-page is-guard">
          <section className="admin-guard" role="status">
            <ShieldCheck size={38} weight="duotone" color="#d96a48" />
            <h1>正在校验管理员权限</h1>
            <p>正在核验当前账号 {account.user?.email || account.user?.uid} 的访问权限…</p>
          </section>
        </main>
      </>
    );
  }

  if (!access.allowed) {
    return (
      <>
        {header}
        <main className="admin-page is-guard">
          <section className="admin-guard" role="alert">
            <XCircle size={42} weight="duotone" color="#c9463b" />
            <h1>无权访问管理员控制台</h1>
            <p>
              当前登录账号（{access.email || account.user?.uid}）不在管理员名单中。
              {access.error ? ` 详情：${access.error}` : ''}
            </p>
            <div className="admin-hero-actions">
              <button className="admin-btn primary" onClick={() => openHash('')}>
                <ArrowLeft size={15} />
                返回首页
              </button>
            </div>
          </section>
        </main>
      </>
    );
  }

  const summary = data?.summary;
  const system = data?.system;

  const navItems = [
    { id: 'overview', label: '总览', Icon: SquaresFour, count: null, desc: '全站用户、转换任务与计算设备的实时概况' },
    { id: 'users', label: '用户管理', Icon: Users, count: summary?.users_registered, desc: '绑定方式、密码状态、头像、邮箱、歌曲与任务' },
    { id: 'jobs', label: '转换任务', Icon: Waveform, count: summary?.jobs_total, desc: '全部 AI 识谱转换任务的状态、模型、设备与运行日志' },
    { id: 'modes', label: '模式任务', Icon: Sliders, count: summary?.mode_groups_total, desc: '转录模型与 Dettato 四种模式的对比结果' },
    { id: 'embellish', label: '加花模型', Icon: Sparkle, count: summary?.embellish_runs_total, desc: '中转站大模型与本地规则加花引擎的配置与调用记录' },
    { id: 'catalog', label: '曲库与上传', Icon: BookOpen, count: summary?.catalog_songs_total, desc: '曲库歌曲、编配版本与本地上传音频' },
  ];
  const activeNav = navItems.find(item => item.id === tab) || navItems[0];
  const syncState = loading ? 'busy' : error ? 'error' : data ? 'ok' : 'idle';
  const syncLabel = { busy: '正在同步全站数据', error: '数据同步失败', ok: '数据已同步', idle: '等待同步' }[syncState];

  const registeredUsers = (data?.users || []).filter(u => !u.is_anonymous);
  const devices = system?.devices || [];
  const devicesOnline = devices.filter(dev => dev.available).length;
  const jobsTotal = Number(summary?.jobs_total) || 0;
  const jobSegments = summary
    ? [
        { id: 'done', label: '完成', value: Number(summary.jobs_done) || 0 },
        { id: 'running', label: '运行', value: Number(summary.jobs_running) || 0 },
        { id: 'failed', label: '失败', value: Number(summary.jobs_failed) || 0 },
      ]
    : [];
  const deviceRatio = summary?.devices_total ? Number(summary.devices_available) / Number(summary.devices_total) : 0;

  const kpis = summary
    ? [
        {
          id: 'users',
          label: '注册用户',
          Icon: Users,
          tone: 'coral',
          value: formatNumber(summary.users_registered),
          sub: `管理员 ${summary.users_admin} · 匿名访客 ${formatNumber(summary.users_anonymous)}`,
          go: 'users',
        },
        {
          id: 'jobs',
          label: '转换任务',
          Icon: Waveform,
          tone: 'orange',
          value: formatNumber(summary.jobs_total),
          sub: jobSegments.map(seg => `${seg.label} ${seg.value}`).join(' · '),
          bar: jobsTotal ? jobSegments.map(seg => ({ ...seg, ratio: seg.value / jobsTotal })) : null,
          go: 'jobs',
        },
        {
          id: 'modes',
          label: '模式对比组',
          Icon: Sliders,
          tone: 'teal',
          value: formatNumber(summary.mode_groups_total),
          sub: `已发布曲库 ${summary.jobs_published} 项`,
          go: 'modes',
        },
        {
          id: 'embellish',
          label: '加花模型调用',
          Icon: Sparkle,
          tone: 'purple',
          value: formatNumber(summary.embellish_runs_total),
          sub: `累计 ${formatNumber(summary.embellish_tokens_total)} Tokens`,
          go: 'embellish',
        },
        {
          id: 'catalog',
          label: '曲库乐谱',
          Icon: MusicNotes,
          tone: 'rose',
          value: formatNumber(summary.catalog_songs_total),
          sub: `编配版本 ${formatNumber(summary.catalog_versions_total)} · 上传 ${summary.uploads_total}`,
          go: 'catalog',
        },
        {
          id: 'devices',
          label: '计算设备',
          Icon: Cpu,
          tone: 'sage',
          value: `${summary.devices_available} / ${summary.devices_total}`,
          sub: `权重${system?.weights_ready ? '就绪' : '缺失'} · 中转密钥${system?.relay_ready ? '已配置' : '未配置'}`,
          meter: deviceRatio,
        },
      ]
    : [];

  return (
    <>
      {header}
      <main className="admin-page">
        <aside className="admin-sidebar" aria-label="管理员控制台导航">
          <div className="admin-sidebar-brand">
            <img src={`${assets}brand/puyadao-sprout-icon.png`} alt="" />
            <div>
              <strong>谱芽岛</strong>
              <span>管理员控制台</span>
            </div>
          </div>
          <div className="admin-nav" role="navigation" aria-label="控制台模块切换">
            <span className="admin-nav-label">工作区</span>
            {navItems.map(({ id, label, Icon, count }) => (
              <button
                key={id}
                type="button"
                className={`admin-nav-item ${tab === id ? 'is-active' : ''}`}
                aria-current={tab === id ? 'page' : undefined}
                onClick={() => setTab(id)}
              >
                <Icon size={18} weight={tab === id ? 'fill' : 'regular'} />
                <span>{label}</span>
                {count !== null && count !== undefined && <span className="admin-nav-count">{formatNumber(count)}</span>}
              </button>
            ))}
          </div>
          <div className="admin-sidebar-foot">
            <span className={`admin-sync-dot is-${syncState}`} aria-hidden="true" />
            <div>
              <strong title={access.email}>{access.email}</strong>
              <small>{syncLabel}</small>
            </div>
          </div>
        </aside>

        <div className="admin-main">
          <header className="admin-topbar" aria-label="管理员控制台总览栏">
            <div className="admin-topbar-title">
              <span className="admin-eyebrow">
                <ShieldCheck size={13} weight="bold" />
                管理员控制台
                <CaretRight size={10} weight="bold" />
                {activeNav.label}
              </span>
              <h1>{activeNav.label}</h1>
              <p>{activeNav.desc}</p>
              <div className="admin-hero-meta">
                <span className="admin-meta-email">
                  <UserCircle size={14} />
                  {access.email}
                </span>
                {system?.project_id && (
                  <span>
                    <Cpu size={14} />
                    项目 {system.project_id}
                  </span>
                )}
                {data?.generated_at && (
                  <span>
                    <Clock size={14} />
                    最近同步 {formatDateTime(data.generated_at)}
                  </span>
                )}
              </div>
            </div>
            <div className="admin-hero-actions">
              <button className="admin-btn primary" disabled={loading} onClick={() => void loadOverview(true)}>
                <ArrowsClockwise size={15} weight="bold" className={loading ? 'admin-spin' : undefined} />
                {loading ? '正在刷新…' : '刷新全站数据'}
              </button>
              <button className="admin-btn" onClick={() => openHash('transcribe')}>
                <Waveform size={15} />
                AI 识谱工作台
              </button>
              <button className="admin-btn" onClick={() => openHash('')}>
                <House size={15} />
                返回首页
              </button>
            </div>
          </header>

          {error && (
            <div className="admin-notice is-error" role="alert">
              <Warning size={18} weight="fill" />
              <span>{error}</span>
            </div>
          )}

          {system?.users_error && (
            <div className="admin-notice" role="status">
              <WarningCircle size={17} />
              <span>Firebase 用户列表同步提示：{system.users_error}</span>
            </div>
          )}

          {system?.catalog_error && (
            <div className="admin-notice" role="status">
              <WarningCircle size={17} />
              <span>曲库同步提示：{system.catalog_error}</span>
            </div>
          )}

          {loading && !data && (
            <section className="admin-panel">
              <div className="admin-empty" role="status">
                <ArrowsClockwise size={28} className="admin-spin" />
                <p>正在聚合用户、转换任务、模式任务、加花模型与曲库数据…</p>
              </div>
            </section>
          )}

          {data && tab === 'overview' && (
            <>
              <section className="admin-kpi-grid" aria-label="核心指标">
                {kpis.map(kpi => {
                  const Tag = kpi.go ? 'button' : 'article';
                  return (
                    <Tag
                      key={kpi.id}
                      type={kpi.go ? 'button' : undefined}
                      className={`admin-kpi-card tone-${kpi.tone}`}
                      onClick={kpi.go ? () => setTab(kpi.go) : undefined}
                      aria-label={kpi.go ? `${kpi.label} ${kpi.value}，${kpi.sub}，查看详情` : undefined}
                    >
                      <span className="admin-kpi-head">
                        <span className="admin-kpi-icon">
                          <kpi.Icon size={17} weight="duotone" />
                        </span>
                        <span className="admin-kpi-label">{kpi.label}</span>
                        {kpi.go && <CaretRight className="admin-kpi-go" size={14} weight="bold" />}
                      </span>
                      <strong className="admin-kpi-value">{kpi.value}</strong>
                      {kpi.bar && (
                        <span className="admin-kpi-bar" aria-hidden="true">
                          {kpi.bar.map(seg => (
                            <span key={seg.id} className={`seg-${seg.id}`} style={{ flexGrow: seg.ratio }} />
                          ))}
                        </span>
                      )}
                      {kpi.meter !== undefined && (
                        <span className="admin-kpi-meter" aria-hidden="true">
                          <span style={{ width: `${Math.round(kpi.meter * 100)}%` }} />
                        </span>
                      )}
                      <span className="admin-kpi-sub">{kpi.sub}</span>
                    </Tag>
                  );
                })}
              </section>

              <section className="admin-panel">
                <div className="admin-panel-head">
                  <div className="admin-panel-title">
                    <h2>
                      <Cpu size={18} weight="duotone" />
                      计算设备与模型运行环境
                    </h2>
                    <p>实时检测本机、局域网 GPU 与云端节点状态</p>
                  </div>
                  <div className="admin-chip-row">
                    <span className="admin-badge sage">在线 {devicesOnline}</span>
                    <span className="admin-badge sand">离线 {devices.length - devicesOnline}</span>
                  </div>
                </div>
                {devices.length ? (
                  <ul className="admin-device-list">
                    {devices.map(dev => (
                      <DeviceRow key={dev.id} dev={dev} transcriberLabels={system.transcribers} />
                    ))}
                  </ul>
                ) : (
                  <div className="admin-empty">
                    <Cpu size={26} />
                    <p>暂未检测到计算设备。</p>
                  </div>
                )}
              </section>

              <div className="admin-two-col">
                <section className="admin-panel">
                  <div className="admin-panel-head">
                    <div className="admin-panel-title">
                      <h2>
                        <Waveform size={18} weight="duotone" />
                        最新转换任务
                      </h2>
                      <p>最近 {Math.min(6, (data.jobs || []).length)} 项，共 {formatNumber(summary.jobs_total)} 项</p>
                    </div>
                    <button className="admin-btn compact" onClick={() => setTab('jobs')}>
                      查看全部
                      <CaretRight size={12} weight="bold" />
                    </button>
                  </div>
                  {(data.jobs || []).length ? (
                    <div className="admin-table-wrap">
                      <table className="admin-table is-compact">
                        <thead>
                          <tr>
                            <th>歌曲</th>
                            <th className="admin-col-hide-sm">模型 / 模式</th>
                            <th>状态</th>
                            <th className="admin-col-hide-sm">创建时间</th>
                            <th>
                              <span className="admin-visually-hidden">操作</span>
                            </th>
                          </tr>
                        </thead>
                        <tbody>
                          {(data.jobs || []).slice(0, 6).map(j => (
                            <tr key={j.id}>
                              <td>
                                <div className="admin-song-title">
                                  <strong title={j.song_title}>{j.song_title}</strong>
                                  <small>{j.artist || '未知歌手'}</small>
                                </div>
                              </td>
                              <td className="admin-col-hide-sm">
                                <div className="admin-cell-stack">
                                  <span>
                                    {j.transcriber_label}
                                    {j.dettato_input_label ? ` · ${j.dettato_input_label}` : ''}
                                  </span>
                                  <small title={j.arranger_label}>{j.arranger_label || '—'}</small>
                                </div>
                              </td>
                              <td>
                                <StateBadge state={j.state} />
                              </td>
                              <td className="admin-cell-muted admin-col-hide-sm">{formatShortTime(j.created_at)}</td>
                              <td className="admin-cell-action">
                                <button
                                  type="button"
                                  className="admin-icon-btn"
                                  title="在工作台打开"
                                  aria-label={`在工作台打开 ${j.song_title}`}
                                  onClick={() => openHash(`workbench?job=${j.id}`)}
                                >
                                  <ArrowSquareOut size={15} />
                                </button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <div className="admin-empty">
                      <Waveform size={26} />
                      <p>暂无转换任务。</p>
                    </div>
                  )}
                </section>

                <section className="admin-panel">
                  <div className="admin-panel-head">
                    <div className="admin-panel-title">
                      <h2>
                        <Users size={18} weight="duotone" />
                        注册用户快照
                      </h2>
                      <p>共 {formatNumber(summary.users_registered)} 位正式用户</p>
                    </div>
                    <button className="admin-btn compact" onClick={() => setTab('users')}>
                      查看全部
                      <CaretRight size={12} weight="bold" />
                    </button>
                  </div>
                  {registeredUsers.length ? (
                    <ul className="admin-people">
                      {registeredUsers.slice(0, 6).map(u => (
                        <li key={u.uid}>
                          <UserAvatar user={u} size={34} />
                          <div className="admin-people-main">
                            <strong>
                              <span>{u.display_name || '未设置昵称'}</span>
                              {u.is_admin && <span className="admin-badge coral">管理员</span>}
                            </strong>
                            <span className="admin-mono" title={u.email || u.uid}>{u.email || u.uid}</span>
                          </div>
                          <div className="admin-people-stats">
                            <span>
                              <b>{formatNumber(u.job_count)}</b>任务
                            </span>
                            <span>
                              <b>{formatNumber(u.song_count)}</b>歌曲
                            </span>
                          </div>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <div className="admin-empty">
                      <Users size={26} />
                      <p>暂无正式注册用户。</p>
                    </div>
                  )}
                </section>
              </div>
            </>
          )}

          {data && tab === 'users' && (
            <section className="admin-panel">
              <div className="admin-panel-head">
                <h2>
                  <Users size={18} weight="duotone" />
                  用户列表
                </h2>
                <p>共 {formatNumber(filteredUsers.length)} 条记录</p>
              </div>

              <div className="admin-toolbar">
                <label className="admin-search">
                  <MagnifyingGlass size={16} />
                  <input
                    type="search"
                    placeholder="搜索邮箱、昵称、UID、绑定方式或歌曲…"
                    value={userSearch}
                    onChange={e => setUserSearch(e.target.value)}
                  />
                </label>
                <div className="admin-filter-group" role="group" aria-label="用户筛选">
                  {[
                    { id: 'registered', label: `正式用户（${summary.users_registered}）` },
                    { id: 'admin', label: `管理员（${summary.users_admin}）` },
                    { id: 'all', label: `全部含匿名访客（${summary.users_total}）` },
                  ].map(item => (
                    <button
                      key={item.id}
                      type="button"
                      className={`admin-pill ${userScope === item.id ? 'is-active' : ''}`}
                      onClick={() => setUserScope(item.id)}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              </div>

              {!filteredUsers.length ? (
                <div className="admin-empty">
                  <Users size={30} />
                  <p>没有匹配的用户记录。</p>
                </div>
              ) : (
                <div className="admin-user-list">
                  {filteredUsers.map(u => {
                    const subtitle = u.email || u.phone_number || (u.is_anonymous ? '匿名访客会话' : '未绑定邮箱');
                    return (
                      <article
                        key={u.uid}
                        className="admin-user-card is-compact"
                        role="button"
                        tabIndex={0}
                        aria-label={`查看 ${u.display_name || u.email || u.uid} 详细信息`}
                        onClick={() => setSelectedUserUid(u.uid)}
                        onKeyDown={event => {
                          if (event.key === 'Enter' || event.key === ' ') {
                            event.preventDefault();
                            setSelectedUserUid(u.uid);
                          }
                        }}
                      >
                        <div className="admin-user-id">
                          {u.photo_url ? (
                            <img className="admin-avatar" src={u.photo_url} alt={`${u.display_name || u.email || u.uid} 头像`} />
                          ) : (
                            <div className="admin-avatar-fallback" aria-hidden="true">
                              {(u.display_name || u.email || '访').slice(0, 1).toUpperCase()}
                            </div>
                          )}
                          <div className="admin-user-name-block">
                            <div className="admin-user-name-row">
                              <strong>{u.display_name || (u.is_anonymous ? '匿名访客' : '未设置昵称')}</strong>
                              {u.is_admin && <span className="admin-badge coral">管理员</span>}
                              {u.built_in_admin && <span className="admin-badge purple">主管理员</span>}
                              {u.is_anonymous && <span className="admin-badge sand">匿名</span>}
                              {u.disabled && <span className="admin-badge danger">已禁用</span>}
                            </div>
                            <span className="admin-user-sub">{subtitle}</span>
                          </div>
                        </div>

                        <div className="admin-user-summary">
                          <div className="admin-chip-row">
                            <span className="admin-badge orange">发布歌曲 {u.song_count}</span>
                            <span className="admin-badge purple">转换任务 {u.job_count}</span>
                          </div>
                          <span className="admin-user-seen">最近登录 {formatShortTime(u.last_login_at)}</span>
                          <span className="admin-user-more" aria-hidden="true">
                            详情
                            <CaretRight size={14} weight="bold" />
                          </span>
                        </div>
                      </article>
                    );
                  })}
                </div>
              )}
            </section>
          )}

          {data && tab === 'jobs' && (
            <section className="admin-panel">
              <div className="admin-panel-head">
                <h2>
                  <Waveform size={18} weight="duotone" />
                  全部转换任务
                </h2>
                <p>共 {formatNumber(filteredJobs.length)} 项任务</p>
              </div>

              <div className="admin-toolbar">
                <label className="admin-search">
                  <MagnifyingGlass size={16} />
                  <input
                    type="search"
                    placeholder="搜索歌名、歌手、任务 ID、所属用户、模型…"
                    value={jobSearch}
                    onChange={e => setJobSearch(e.target.value)}
                  />
                </label>
                <div className="admin-filter-group">
                  {[
                    { id: 'all', label: '全部状态' },
                    { id: 'done', label: '已完成' },
                    { id: 'running', label: '运行/排队' },
                    { id: 'failed', label: '失败' },
                    { id: 'published', label: '已发布' },
                  ].map(item => (
                    <button
                      key={item.id}
                      type="button"
                      className={`admin-pill ${jobStateFilter === item.id ? 'is-active' : ''}`}
                      onClick={() => setJobStateFilter(item.id)}
                    >
                      {item.label}
                    </button>
                  ))}
                  {[
                    { id: 'all', label: '全部来源' },
                    { id: 'youtube', label: 'YouTube' },
                    { id: 'upload', label: '本地上传' },
                  ].map(item => (
                    <button
                      key={`src-${item.id}`}
                      type="button"
                      className={`admin-pill ${jobSourceFilter === item.id ? 'is-active' : ''}`}
                      onClick={() => setJobSourceFilter(item.id)}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              </div>

              {!filteredJobs.length ? (
                <div className="admin-empty">
                  <Waveform size={30} />
                  <p>没有匹配的转换任务。</p>
                </div>
              ) : (
                <div className="admin-table-wrap">
                  <table className="admin-table">
                    <thead>
                      <tr>
                        <th>歌曲与任务 ID</th>
                        <th>状态与步骤</th>
                        <th>转录模型 / 模式</th>
                        <th>加花模型</th>
                        <th>设备与所属用户</th>
                        <th>乐理与可弹性</th>
                        <th>耗时与时间</th>
                        <th>操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredJobs.map(j => {
                        const cover = videoCover(j.video);
                        const isSelected = selectedJobId === j.id;
                        return (
                          <React.Fragment key={j.id}>
                            <tr>
                              <td>
                                <div className="admin-song-cell">
                                  {cover ? (
                                    <img className="admin-thumb" src={cover} alt={j.song_title} />
                                  ) : (
                                    <div className="admin-thumb-empty">
                                      <FileAudio size={18} />
                                    </div>
                                  )}
                                  <div className="admin-song-title">
                                    <strong title={j.song_title}>{j.song_title}</strong>
                                    <small>{j.artist || '未知歌手'} · {j.video?.source === 'upload' ? '本地上传' : 'YouTube'}</small>
                                    <span className="admin-mono">{j.id}</span>
                                  </div>
                                </div>
                              </td>
                              <td>
                                <div style={{ display: 'grid', gap: 6 }}>
                                  <div className="admin-chip-row">
                                    <StateBadge state={j.state} />
                                    {j.published && <span className="admin-badge teal">已发布</span>}
                                  </div>
                                  <div className="admin-steps-bar" title={(j.steps || []).map(s => `${s.label}: ${s.state}`).join('\n')}>
                                    {(j.steps || []).map(s => (
                                      <span key={s.id} className={`admin-step-dot ${s.state}`} />
                                    ))}
                                  </div>
                                </div>
                              </td>
                              <td>
                                <div className="admin-chip-row">
                                  <span className="admin-badge purple">{j.transcriber_label}</span>
                                  {j.dettato_input_label && <span className="admin-badge teal">{j.dettato_input_label}</span>}
                                </div>
                              </td>
                              <td>
                                <span className="admin-badge orange is-wrap" title={j.arranger_label || undefined}>
                                  {j.arranger_label || '—'}
                                </span>
                              </td>
                              <td>
                                <div className="admin-cell-stack">
                                  <span className="admin-clamp-2" title={j.remote_device || j.device_label}>{j.remote_device || j.device_label}</span>
                                  <small title={j.owner_name || j.owner_uid}>{j.owner_name || j.owner_uid || '本机未绑定账号'}</small>
                                </div>
                              </td>
                              <td>
                                <div className="admin-nowrap">
                                  {j.analysis?.bpm ? `${Math.round(j.analysis.bpm)} BPM` : '—'}
                                  {j.analysis?.key ? ` · ${j.analysis.key}` : ''}
                                  {j.check?.capo !== null && j.check?.capo !== undefined ? ` · Capo ${j.check.capo}` : ''}
                                </div>
                                <div className="admin-cell-note">
                                  音符 {formatNumber(j.analysis?.raw_notes)} · 谱面 {formatNumber(j.check?.events)} · 告警 {j.check?.problems_count ?? 0}
                                </div>
                              </td>
                              <td>
                                <div className="admin-nowrap">{formatDuration(j.elapsed_seconds)}</div>
                                <div className="admin-cell-muted">{formatShortTime(j.created_at)}</div>
                              </td>
                              <td>
                                <div className="admin-chip-row">
                                  <button className="admin-btn compact" onClick={() => void inspectJob(j.id)}>
                                    <TerminalWindow size={13} />
                                    {isSelected ? '收起' : '详情'}
                                  </button>
                                  <button className="admin-btn compact" onClick={() => openHash(`workbench?job=${j.id}`)}>
                                    <ArrowSquareOut size={13} />
                                    工作台
                                  </button>
                                  {['queued', 'running'].includes(j.state) && (
                                    <button className="admin-btn compact danger" onClick={() => void handleCancelJob(j.id)}>
                                      <StopCircle size={13} />
                                      取消
                                    </button>
                                  )}
                                </div>
                              </td>
                            </tr>
                            {isSelected && (
                              <tr>
                                <td colSpan={8}>
                                  <div className="admin-detail-box">
                                    <div className="admin-detail-head">
                                      <h3>任务详情 · {j.song_title}（{j.id}）</h3>
                                      <div className="admin-chip-row">
                                        {j.comparison_parent && <span className="admin-badge sand">父任务：{j.comparison_parent}</span>}
                                        {j.dettato_source_job && <span className="admin-badge sand">Dettato 源：{j.dettato_source_job}</span>}
                                        <span className="admin-badge sand">产物文件：{j.files_count} 个</span>
                                      </div>
                                    </div>
                                    {j.error && (
                                      <div className="admin-notice is-error">
                                        <Warning size={16} />
                                        <span>错误信息：{j.error}</span>
                                      </div>
                                    )}
                                    <div className="admin-step-list">
                                      {(j.steps || []).map(s => (
                                        <div key={s.id} className="admin-step-row">
                                          <strong>{s.label}</strong>
                                          <StateBadge state={s.state} />
                                          <span style={{ color: 'var(--muted)' }}>{s.detail || '—'}</span>
                                          <span className="admin-mono">
                                            {s.started_at && s.finished_at ? formatDuration(s.finished_at - s.started_at) : `${Math.round((s.progress || 0) * 100)}%`}
                                          </span>
                                        </div>
                                      ))}
                                    </div>
                                    {j.files?.length > 0 && (
                                      <div className="admin-chip-row">
                                        {j.files.map(f => (
                                          <span key={f.name} className="admin-badge sand">
                                            {f.name}（{formatBytes(f.size)}）
                                          </span>
                                        ))}
                                      </div>
                                    )}
                                    {jobDetailLoading ? (
                                      <p style={{ fontSize: 12, color: 'var(--muted)' }}>正在读取运行日志…</p>
                                    ) : jobDetail?.log ? (
                                      <pre className="admin-log-pre">{jobDetail.log}</pre>
                                    ) : (
                                      <p style={{ fontSize: 12, color: 'var(--muted)' }}>该任务暂无日志文件。</p>
                                    )}
                                  </div>
                                </td>
                              </tr>
                            )}
                          </React.Fragment>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}

          {data && tab === 'modes' && (
            <section className="admin-panel">
              <div className="admin-panel-head">
                <h2>
                  <Sliders size={18} weight="duotone" />
                  歌曲模式对比组
                </h2>
                <p>共 {formatNumber(filteredModeGroups.length)} 组歌曲对比任务</p>
              </div>

              <div className="admin-chip-row">
                {Object.entries(data.mode_tasks?.transcriber_counts || {}).map(([key, count]) => (
                  <span key={key} className="admin-badge purple">
                    {system.transcribers?.[key] || key}：{count} 次
                  </span>
                ))}
                {Object.entries(data.mode_tasks?.dettato_mode_counts || {}).map(([key, count]) => (
                  <span key={key} className="admin-badge teal">
                    Dettato · {data.mode_tasks?.dettato_mode_labels?.[key] || key}：{count} 次
                  </span>
                ))}
                {Object.entries(data.mode_tasks?.device_counts || {}).map(([key, count]) => (
                  <span key={key} className="admin-badge orange">
                    设备 {key}：{count} 次
                  </span>
                ))}
              </div>

              <div className="admin-toolbar">
                <label className="admin-search">
                  <MagnifyingGlass size={16} />
                  <input
                    type="search"
                    placeholder="搜索歌曲名、歌手或任务 ID…"
                    value={modeSearch}
                    onChange={e => setModeSearch(e.target.value)}
                  />
                </label>
                <div className="admin-filter-group">
                  {[
                    { id: 'all', label: '全部模式' },
                    { id: 'muscriptor-large', label: 'MuScriptor Large' },
                    { id: 'dettato', label: 'Dettato 全部' },
                    { id: 'vocal', label: '分离人声' },
                    { id: 'mix', label: '完整混音' },
                    { id: 'mix-refined', label: '混音精修' },
                    { id: 'vocal-refined', label: '分离精修' },
                  ].map(item => (
                    <button
                      key={item.id}
                      type="button"
                      className={`admin-pill ${modeFilter === item.id ? 'is-active' : ''}`}
                      onClick={() => setModeFilter(item.id)}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              </div>

              {!filteredModeGroups.length ? (
                <div className="admin-empty">
                  <Sliders size={30} />
                  <p>没有匹配的模式任务。</p>
                </div>
              ) : (
                <div className="admin-user-list">
                  {filteredModeGroups.map(group => (
                    <article key={group.group_id} className="admin-mode-group">
                      <div className="admin-mode-group-head">
                        <div className="admin-song-cell">
                          {group.thumbnail ? (
                            <img className="admin-thumb" src={group.thumbnail} alt={group.song_title} />
                          ) : (
                            <div className="admin-thumb-empty">
                              <MusicNotes size={18} />
                            </div>
                          )}
                          <div className="admin-song-title">
                            <strong>{group.song_title}</strong>
                            <small>
                              {group.artist || '未知歌手'} · {formatDuration(group.duration)} · 共 {group.runs.length} 个模式版本
                            </small>
                          </div>
                        </div>
                        <span className="admin-mono">组 ID：{group.group_id}</span>
                      </div>

                      <div className="admin-table-wrap">
                        <table className="admin-table">
                          <thead>
                            <tr>
                              <th>任务 ID</th>
                              <th>转录模型 / 模式</th>
                              <th>状态</th>
                              <th>设备</th>
                              <th>BPM / 调性</th>
                              <th>音符 / 谱面事件</th>
                              <th>校时与复核</th>
                              <th>耗时</th>
                              <th>操作</th>
                            </tr>
                          </thead>
                          <tbody>
                            {group.runs.map(run => (
                              <tr key={run.job_id}>
                                <td className="admin-mono">{run.job_id}</td>
                                <td>
                                  <div className="admin-chip-row">
                                    <span className="admin-badge purple">{run.transcriber_label}</span>
                                    {run.dettato_input_label && <span className="admin-badge teal">{run.dettato_input_label}</span>}
                                  </div>
                                </td>
                                <td>
                                  <StateBadge state={run.state} />
                                </td>
                                <td>
                                  <div className="admin-cell-stack">
                                    <span className="admin-clamp-2" title={run.device_label}>{run.device_label}</span>
                                  </div>
                                </td>
                                <td>
                                  {run.bpm ? `${Math.round(run.bpm)} BPM` : '—'}
                                  {run.key ? ` · ${run.key}` : ''}
                                </td>
                                <td>
                                  原始 {formatNumber(run.raw_notes)}
                                  {run.lead_notes ? ` · 主旋律 ${formatNumber(run.lead_notes)}` : ''} · 谱面 {formatNumber(run.events)}
                                </td>
                                <td>
                                  <div className="admin-chip-row">
                                    <span className="admin-badge sand">校时：{run.timing_status || '—'}</span>
                                    <span className="admin-badge sand">复核：{run.model_review_status || '—'}</span>
                                  </div>
                                </td>
                                <td>{formatDuration(run.elapsed_seconds)}</td>
                                <td>
                                  <button className="admin-btn compact" onClick={() => openHash(`workbench?job=${run.job_id}`)}>
                                    <ArrowSquareOut size={13} />
                                    打开
                                  </button>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </section>
          )}

          {data && tab === 'embellish' && (
            <>
              <section className="admin-panel">
                <div className="admin-panel-head">
                  <h2>
                    <Sparkle size={18} weight="duotone" />
                    加花模型配置与调用统计
                  </h2>
                  <p>覆盖所有中转站大模型与本地规则加花引擎</p>
                </div>
                <div className="admin-model-grid">
                  {(data.embellishment?.models || []).map(model => (
                    <article key={model.id} className="admin-model-card">
                      <div className="admin-device-top">
                        <strong>{model.label}</strong>
                        <div className="admin-chip-row">
                          {model.is_default && <span className="admin-badge coral">默认</span>}
                          <span className={`admin-badge ${model.key_configured ? 'sage' : 'danger'}`}>
                            {model.key_configured ? '密钥就绪' : '未配置密钥'}
                          </span>
                        </div>
                      </div>
                      <div className="admin-mono">
                        ID: {model.id}
                        {model.endpoint_host ? ` · ${model.endpoint_host}` : ''}
                        {model.key_env ? ` · ${model.key_env}` : ''}
                      </div>
                      <div className="admin-model-metrics">
                        <div>
                          <small>总调用次数</small>
                          <strong>{formatNumber(model.runs)}</strong>
                        </div>
                        <div>
                          <small>模型采纳 / 回退</small>
                          <strong>
                            {model.model_applied} / {model.fallback_count}
                          </strong>
                        </div>
                        <div>
                          <small>平均保留率</small>
                          <strong>{formatPercent(model.avg_keep_ratio)}</strong>
                        </div>
                        <div>
                          <small>Token 消耗</small>
                          <strong>{formatNumber(model.total_tokens)}</strong>
                        </div>
                      </div>
                    </article>
                  ))}
                </div>
              </section>

              <section className="admin-panel">
                <div className="admin-panel-head">
                  <h2>
                    <Sparkle size={18} weight="duotone" />
                    加花执行记录明细
                  </h2>
                  <p>共 {formatNumber(filteredEmbellishRuns.length)} 条记录</p>
                </div>

                <div className="admin-toolbar">
                  <label className="admin-search">
                    <MagnifyingGlass size={16} />
                    <input
                      type="search"
                      placeholder="搜索歌名、任务 ID、模型或加花说明…"
                      value={embellishSearch}
                      onChange={e => setEmbellishSearch(e.target.value)}
                    />
                  </label>
                  <div className="admin-filter-group">
                    <button
                      type="button"
                      className={`admin-pill ${embellishModelFilter === 'all' ? 'is-active' : ''}`}
                      onClick={() => setEmbellishModelFilter('all')}
                    >
                      全部模型
                    </button>
                    {(data.embellishment?.models || []).map(m => (
                      <button
                        key={m.id}
                        type="button"
                        className={`admin-pill ${embellishModelFilter === m.id ? 'is-active' : ''}`}
                        onClick={() => setEmbellishModelFilter(m.id)}
                      >
                        {m.label}（{m.runs}）
                      </button>
                    ))}
                  </div>
                </div>

                {!filteredEmbellishRuns.length ? (
                  <div className="admin-empty">
                    <Sparkle size={30} />
                    <p>没有匹配的加花记录。</p>
                  </div>
                ) : (
                  <div className="admin-user-list">
                    {filteredEmbellishRuns.map(run => {
                      const statusMeta = EMBELLISH_STATUS_META[run.status] || { label: run.status, tone: 'sand' };
                      const expanded = expandedEmbellishId === run.id;
                      return (
                        <article key={run.id} className="admin-embellish-card">
                          <div className="admin-user-main">
                            <div>
                              <div className="admin-user-name-row">
                                <strong>{run.song_title}</strong>
                                <span className="admin-badge purple">{run.model_label}</span>
                                <span className={`admin-badge ${statusMeta.tone}`}>{statusMeta.label}</span>
                                <span className="admin-badge sand">版本：{run.variant}</span>
                              </div>
                              <div className="admin-mono" style={{ marginTop: 4 }}>
                                任务 {run.job_id} · 保留 {run.kept_count}
                                {run.candidate_count ? ` / ${run.candidate_count}（${formatPercent(run.keep_ratio)}）` : ''}
                                {run.usage?.total_tokens ? ` · Tokens ${formatNumber(run.usage.total_tokens)}（入 ${formatNumber(run.usage.prompt_tokens)} / 出 ${formatNumber(run.usage.completion_tokens)}）` : ''}
                                · {formatDateTime(run.updated_at)}
                              </div>
                            </div>
                            <div className="admin-chip-row">
                              {run.sections?.length > 0 && (
                                <button
                                  type="button"
                                  className="admin-btn compact"
                                  onClick={() => setExpandedEmbellishId(expanded ? '' : run.id)}
                                >
                                  {expanded ? <CaretUp size={13} /> : <CaretDown size={13} />}
                                  分段编配说明（{run.sections.length}）
                                </button>
                              )}
                              <button className="admin-btn compact" onClick={() => openHash(`workbench?job=${run.job_id}`)}>
                                <ArrowSquareOut size={13} />
                                打开工作台
                              </button>
                            </div>
                          </div>

                          {run.summary && <div className="admin-embellish-summary">{run.summary}</div>}
                          {run.error && (
                            <div className="admin-notice is-error">
                              <Warning size={15} />
                              <span>{run.error}</span>
                            </div>
                          )}
                          {expanded && run.sections?.length > 0 && (
                            <div className="admin-section-tags">
                              {run.sections.map((sec, idx) => (
                                <span key={idx} className="admin-section-tag">
                                  第 {sec.bars?.[0]}–{sec.bars?.[1]} 小节：{sec.note}
                                </span>
                              ))}
                            </div>
                          )}
                        </article>
                      );
                    })}
                  </div>
                )}
              </section>
            </>
          )}

          {data && tab === 'catalog' && (
            <>
              <section className="admin-panel">
                <div className="admin-panel-head">
                  <h2>
                    <BookOpen size={18} weight="duotone" />
                    曲库歌曲与编配版本
                  </h2>
                  <p>
                    共 {formatNumber(filteredCatalogSongs.length)} 首歌曲 · 总计 {formatNumber(data.catalog?.versions_count)} 个编配版本
                  </p>
                </div>

                <div className="admin-toolbar">
                  <label className="admin-search">
                    <MagnifyingGlass size={16} />
                    <input
                      type="search"
                      placeholder="搜索曲库歌曲名、歌手、乐器、调性或标签…"
                      value={catalogSearch}
                      onChange={e => setCatalogSearch(e.target.value)}
                    />
                  </label>
                </div>

                <div className="admin-table-wrap">
                  <table className="admin-table">
                    <thead>
                      <tr>
                        <th>歌曲与 ID</th>
                        <th>乐器 / 难度</th>
                        <th>调性 / 速度</th>
                        <th>风格 / 语言</th>
                        <th>编配版本</th>
                        <th>来源与发布者</th>
                        <th>操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredCatalogSongs.map(song => (
                        <tr key={song.id}>
                          <td>
                            <div className="admin-song-title">
                              <strong>{song.title}</strong>
                              <small>{song.artist}</small>
                              <span className="admin-mono">{song.id}</span>
                            </div>
                          </td>
                          <td>
                            <div className="admin-chip-row">
                              <span className="admin-badge orange">{song.instrument}</span>
                              <span className="admin-badge sand">{song.level} 星</span>
                              {song.home && <span className="admin-badge coral">首页推荐</span>}
                            </div>
                          </td>
                          <td>
                            {song.key} · {song.bpm} BPM
                          </td>
                          <td>
                            {song.style} / {song.language}
                          </td>
                          <td>{song.version_count} 个版本</td>
                          <td>
                            {song.source ? (
                              <div>
                                <div>{song.source.platform}</div>
                                <div className="admin-mono">{song.source.published_by_name || song.source.published_by}</div>
                              </div>
                            ) : (
                              <span style={{ color: 'var(--muted)' }}>官方曲库</span>
                            )}
                          </td>
                          <td>
                            <button className="admin-btn compact" onClick={() => openHash(`song?id=${encodeURIComponent(song.id)}`)}>
                              <ArrowSquareOut size={13} />
                              查看曲谱
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              <section className="admin-panel">
                <div className="admin-panel-head">
                  <h2>
                    <FileAudio size={18} weight="duotone" />
                    本地上传音频缓存
                  </h2>
                  <p>共 {formatNumber(data.uploads?.length || 0)} 个文件</p>
                </div>
                {!(data.uploads || []).length ? (
                  <div className="admin-empty">
                    <FileAudio size={28} />
                    <p>当前暂无本地上传的音频文件。</p>
                  </div>
                ) : (
                  <div className="admin-table-wrap">
                    <table className="admin-table">
                      <thead>
                        <tr>
                          <th>标题 / 文件名</th>
                          <th>上传 ID</th>
                          <th>时长</th>
                          <th>文件大小</th>
                          <th>上传时间</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.uploads.map(up => (
                          <tr key={up.upload_id}>
                            <td>
                              <div className="admin-song-title">
                                <strong>{up.title}</strong>
                                <small>{up.filename}</small>
                              </div>
                            </td>
                            <td className="admin-mono">{up.upload_id}</td>
                            <td>{formatDuration(up.duration)}</td>
                            <td>{formatBytes(up.size_bytes)}</td>
                            <td>{formatDateTime(up.created_at)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </>
          )}
        </div>
      </main>
      {selectedUser &&
        createPortal(
          <div
            className="admin-modal-backdrop"
            role="presentation"
            onPointerDown={event => {
              if (event.target === event.currentTarget) setSelectedUserUid(null);
            }}
          >
            <div className="admin-user-modal" role="dialog" aria-modal="true" aria-labelledby="admin-user-modal-title">
              <div className="admin-user-modal-head">
                <div className="admin-user-id">
                  {selectedUser.photo_url ? (
                    <img
                      className="admin-avatar is-lg"
                      src={selectedUser.photo_url}
                      alt={`${selectedUser.display_name || selectedUser.email || selectedUser.uid} 头像`}
                    />
                  ) : (
                    <div className="admin-avatar-fallback is-lg" aria-hidden="true">
                      {(selectedUser.display_name || selectedUser.email || '访').slice(0, 1).toUpperCase()}
                    </div>
                  )}
                  <div className="admin-user-name-block">
                    <div className="admin-user-name-row">
                      <h2 id="admin-user-modal-title">
                        {selectedUser.display_name || (selectedUser.is_anonymous ? '匿名访客' : '未设置昵称')}
                      </h2>
                      {selectedUser.is_admin && <span className="admin-badge coral">管理员</span>}
                      {selectedUser.built_in_admin && <span className="admin-badge purple">主管理员</span>}
                      {selectedUser.is_anonymous && <span className="admin-badge sand">匿名</span>}
                      {selectedUser.disabled && <span className="admin-badge danger">已禁用</span>}
                    </div>
                    <div className="admin-chip-row">
                      <span className="admin-mono">UID: {selectedUser.uid}</span>
                      <button
                        type="button"
                        className="admin-btn compact"
                        onClick={() => copyText(selectedUser.uid)}
                        title="复制 UID"
                      >
                        <Copy size={12} />
                        复制
                      </button>
                    </div>
                  </div>
                </div>

                <div className="admin-user-modal-head-actions">
                  {!selectedUser.is_anonymous && (
                    <button
                      type="button"
                      className={`admin-btn compact ${selectedUser.is_admin ? 'danger' : 'primary'}`}
                      disabled={
                        roleBusyUid === selectedUser.uid ||
                        (selectedUser.is_admin && (selectedUser.built_in_admin || selectedUser.uid === account.user?.uid))
                      }
                      title={
                        selectedUser.is_admin && (selectedUser.built_in_admin || selectedUser.uid === account.user?.uid)
                          ? '主管理员或当前登录管理员不可取消权限'
                          : undefined
                      }
                      onClick={() => void handleToggleRole(selectedUser)}
                    >
                      <ShieldCheck size={14} />
                      {roleBusyUid === selectedUser.uid
                        ? '处理中…'
                        : selectedUser.is_admin
                          ? '取消管理员'
                          : '设为管理员'}
                    </button>
                  )}
                  <button
                    type="button"
                    className="admin-modal-close"
                    aria-label="关闭用户详情"
                    onClick={() => setSelectedUserUid(null)}
                  >
                    <X size={18} />
                  </button>
                </div>
              </div>

              <div className="admin-user-modal-body">
                <div className="admin-user-grid is-modal">
                  <div className="admin-field">
                    <span className="admin-field-label">
                      <Envelope size={13} />
                      邮箱与手机
                    </span>
                    <div className="admin-field-value">
                      {selectedUser.email ? (
                        <>
                          <div>{selectedUser.email}</div>
                          <div className="admin-chip-row" style={{ marginTop: 4 }}>
                            <span className={`admin-badge ${selectedUser.email_verified ? 'sage' : 'sand'}`}>
                              {selectedUser.email_verified ? '邮箱已验证' : '未验证'}
                            </span>
                          </div>
                        </>
                      ) : (
                        <span>未绑定邮箱</span>
                      )}
                      {selectedUser.phone_number && (
                        <div style={{ marginTop: 4, display: 'flex', alignItems: 'center', gap: 4 }}>
                          <Phone size={12} />
                          {selectedUser.phone_number}
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="admin-field">
                    <span className="admin-field-label">
                      <LinkSimple size={13} />
                      绑定方式
                    </span>
                    <div className="admin-chip-row">
                      {selectedUser.providers?.length ? (
                        selectedUser.providers.map((p, idx) => (
                          <span key={`${p.provider_id}-${idx}`} className="admin-badge teal" title={p.raw_id || p.email}>
                            {p.label}
                          </span>
                        ))
                      ) : (
                        <span className="admin-badge sand">{selectedUser.is_anonymous ? '匿名会话' : '无绑定方式'}</span>
                      )}
                    </div>
                    {selectedUser.photo_url && (
                      <div className="admin-mono" style={{ marginTop: 4 }} title={selectedUser.photo_url}>
                        头像链接已关联
                      </div>
                    )}
                  </div>

                  <div className="admin-field">
                    <span className="admin-field-label">
                      <Key size={13} />
                      密码状态
                    </span>
                    <div className="admin-field-value">
                      <span className={`admin-badge ${selectedUser.password?.has_password ? 'sage' : 'sand'}`}>
                        {selectedUser.password?.has_password ? '已设置密码' : '未设置密码'}
                      </span>
                      <div style={{ marginTop: 4, fontSize: 11, color: 'var(--a-muted)' }}>
                        {selectedUser.password?.label}
                      </div>
                      {selectedUser.password?.hash_preview && (
                        <div className="admin-mono" style={{ marginTop: 2 }}>
                          摘要：{selectedUser.password.hash_preview}
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="admin-field">
                    <span className="admin-field-label">
                      <Clock size={13} />
                      账号活动与歌曲数
                    </span>
                    <div className="admin-field-value">
                      <div>注册：{formatDateTime(selectedUser.created_at)}</div>
                      <div>最近登录：{formatDateTime(selectedUser.last_login_at)}</div>
                      <div className="admin-chip-row" style={{ marginTop: 4 }}>
                        <span className="admin-badge orange">发布歌曲 {selectedUser.song_count}</span>
                        <span className="admin-badge purple">转换任务 {selectedUser.job_count}</span>
                      </div>
                    </div>
                  </div>
                </div>

                <div className="admin-user-expand">
                  <div className="admin-sublist">
                    <div className="admin-sublist-title">
                      <MusicNotes size={14} />
                      该用户关联歌曲（{selectedUser.song_count}）
                    </div>
                    {selectedUser.songs?.length ? (
                      selectedUser.songs.map(song => (
                        <div key={song.id} className="admin-subrow">
                          <div>
                            <strong>{song.title}</strong>
                            <span style={{ marginLeft: 8, color: 'var(--a-muted)' }}>
                              {song.artist} · {song.instrument || '吉他'} {song.key ? `· ${song.key}` : ''}
                            </span>
                          </div>
                          <button
                            type="button"
                            className="admin-btn compact"
                            onClick={() => {
                              setSelectedUserUid(null);
                              openHash(`song?id=${encodeURIComponent(song.id)}`);
                            }}
                          >
                            <ArrowSquareOut size={13} />
                            查看曲谱
                          </button>
                        </div>
                      ))
                    ) : (
                      <div className="admin-subrow" style={{ color: 'var(--a-muted)' }}>
                        暂无已发布到曲库的歌曲记录。
                      </div>
                    )}
                  </div>

                  <div className="admin-sublist">
                    <div className="admin-sublist-title">
                      <Waveform size={14} />
                      该用户的转换任务（{selectedUser.job_count}）
                    </div>
                    {selectedUser.jobs?.length ? (
                      selectedUser.jobs.map(job => (
                        <div key={job.id} className="admin-subrow">
                          <div>
                            <strong>{job.title}</strong>
                            <span style={{ marginLeft: 8, color: 'var(--a-muted)' }}>
                              {job.transcriber}
                              {job.dettato_input ? ` / ${job.dettato_input}` : ''} · {job.arranger} ·{' '}
                              {formatDateTime(job.created_at)}
                            </span>
                          </div>
                          <div className="admin-chip-row">
                            <StateBadge state={job.state} />
                            <button
                              type="button"
                              className="admin-btn compact"
                              onClick={() => {
                                setSelectedUserUid(null);
                                openHash(`workbench?job=${job.id}`);
                              }}
                            >
                              <ArrowSquareOut size={13} />
                              打开工作台
                            </button>
                          </div>
                        </div>
                      ))
                    ) : (
                      <div className="admin-subrow" style={{ color: 'var(--a-muted)' }}>
                        暂无关联的转谱工作台任务。
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </div>,
          document.body,
        )}
    </>
  );
}
