import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowSquareOut,
  ArrowsClockwise,
  BookOpen,
  CaretRight,
  Clock,
  Cpu,
  GraphicsCard,
  House,
  MagnifyingGlass,
  MusicNotes,
  PencilSimple,
  ShieldCheck,
  Sparkle,
  SquaresFour,
  UserCircle,
  Users,
  Warning,
  WarningCircle,
  Waveform,
} from '@phosphor-icons/react';
import { ClassroomHeader } from './ClassroomHeader.jsx';
import { PageHeader } from './PageLayout.jsx';
import { useAccount } from './account-context.js';
import { useCloudState, localDay } from './useCloudState.js';
import { useCatalog } from './useCatalog.js';
import { AdminUserDetailModal } from './AdminUserDetailModal.jsx';
import { UserTagBadges } from './AdminUserTags.jsx';
import { AdminUserBatchDialog } from './AdminUserBatchDialog.jsx';
import { AdminSettingsPanel } from './AdminSettingsPanel.jsx';
import { AdminJobRuns } from './AdminJobRuns.jsx';
import { AdminCatalogPanel } from './AdminCatalogPanel.jsx';
import {
  cancelWorkbenchJob,
  checkAdminAccess,
  deleteAdminJob,
  fetchAdminOverview,
  setUserAdminRole,
} from './admin-api.js';
import { remoteCoverFallback } from './song-cover.js';
import { videoCover, workbenchFile } from './workbench-api.js';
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

function formatNumber(n) {
  if (n === null || n === undefined) return '—';
  return Number(n).toLocaleString('zh-CN');
}

function StateBadge({ state }) {
  const meta = STATE_META[state] || { label: state || '未知', tone: 'sand' };
  return <span className={`admin-badge ${meta.tone}`}>{meta.label}</span>;
}

function plainArranger(label) {
  return String(label || '').replace(/[（(][^）)]*中转站[^）)]*[）)]/g, '').trim();
}

function jobCover(job) {
  const video = job.video || {};
  const cover = videoCover(video);
  if (cover) return cover;
  if (video.source === 'upload') return workbenchFile(job.id, 'thumbnail');
  return video.video_id ? `https://i.ytimg.com/vi/${video.video_id}/hqdefault.jpg` : '';
}

function Thumb({ src, FallbackIcon = MusicNotes, className = 'aum-thumb' }) {
  const [broken, setBroken] = useState(false);
  useEffect(() => {
    setBroken(false);
  }, [src]);
  if (!src || broken) {
    return (
      <span className={`${className} is-blank`} aria-hidden="true">
        <FallbackIcon size={18} />
      </span>
    );
  }
  return (
    <img
      className={className}
      src={src}
      alt=""
      loading="lazy"
      onError={event => {
        if (!remoteCoverFallback(event)) setBroken(true);
      }}
    />
  );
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
  const raw = String(hash || '').replace(/^#/, '');
  if (raw.startsWith('song?')) {
    const params = new URLSearchParams(raw.split('?')[1] || '');
    const id = params.get('id');
    if (id) {
      window.dispatchEvent(new CustomEvent('classroom:open-song', {
        detail: { id, versionId: params.get('version') || undefined },
      }));
      return;
    }
  }
  window.location.hash = hash;
}

function returnHomeWithoutAdminAccess() {
  if (window.location.hash !== '#admin' && !window.location.hash.startsWith('#admin?')) return;
  const url = new URL(window.location.href);
  url.hash = '';
  window.history.replaceState(window.history.state, '', url);
  window.dispatchEvent(new HashChangeEvent('hashchange'));
}

function notifyToast(message, tone = 'info') {
  window.dispatchEvent(new CustomEvent('classroom:toast', { detail: { message, tone } }));
}

export default function AdminConsole() {
  const account = useAccount();
  const catalog = useCatalog();
  const [saved] = useCloudState('favorites', []);
  const [checkins, setCheckins] = useCloudState('checkins', []);
  const signedIn = Boolean(account.user && !account.user.isAnonymous);

  const [access, setAccess] = useState({ loading: true, allowed: false, email: '', error: '' });
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [tab, setTab] = useState('overview');
  const mainContent = useRef(null);

  useEffect(() => {
    mainContent.current?.scrollTo({ top: 0, behavior: 'instant' });
  }, [tab]);

  // Users tab state
  const [userSearch, setUserSearch] = useState('');
  const [userScope, setUserScope] = useState('registered');
  const [selectedUserUid, setSelectedUserUid] = useState(null);
  const [roleBusyUid, setRoleBusyUid] = useState('');
  const [checkedUids, setCheckedUids] = useState(() => new Set());
  const [batchOpen, setBatchOpen] = useState(false);

  // Jobs tab state
  const [busyAction, setBusyAction] = useState('');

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

  const mergedCatalogSongs = useMemo(() => {
    const map = new Map();
    for (const s of catalog.songs || []) {
      if (s?.id) map.set(s.id, s);
    }
    for (const s of data?.catalog?.songs || []) {
      if (s?.id && !map.has(s.id)) map.set(s.id, s);
    }
    return [...map.values()];
  }, [catalog.songs, data?.catalog?.songs]);

  const refreshInFlight = useRef(null);
  const loadOverview = useCallback((force = false, { silent = false } = {}) => {
    if (silent && refreshInFlight.current) return refreshInFlight.current;
    const request = (async () => {
      if (!silent) {
        setLoading(true);
        setError('');
      }
      try {
        const result = await fetchAdminOverview({ refresh: force });
        if (refreshInFlight.current === request) setData(result);
        if (silent) setError('');
      } catch (err) {
        if (!silent) setError(err.message || '加载管理数据失败。');
      } finally {
        if (refreshInFlight.current === request) {
          refreshInFlight.current = null;
          setLoading(false);
        }
      }
    })();
    refreshInFlight.current = request;
    return request;
  }, []);

  const refreshUserTags = useCallback(async () => {
    // A poll already in progress may contain tag data from before the edit.
    await refreshInFlight.current;
    return loadOverview(false, { silent: true });
  }, [loadOverview]);

  useEffect(() => {
    if (!access.allowed) return undefined;
    const poll = () => {
      if (document.visibilityState === 'visible') {
        void loadOverview(false, { silent: true });
      }
    };
    const timer = window.setInterval(poll, 15000);
    const onVisible = () => {
      if (document.visibilityState === 'visible') {
        void loadOverview(false, { silent: true });
      }
    };
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('focus', poll);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisible);
      window.removeEventListener('focus', poll);
    };
  }, [access.allowed, loadOverview]);

  useEffect(() => {
    let active = true;
    if (!signedIn) {
      setAccess({ loading: false, allowed: false, email: '', error: '' });
      setData(null);
      returnHomeWithoutAdminAccess();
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
        } else {
          returnHomeWithoutAdminAccess();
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
        returnHomeWithoutAdminAccess();
      });
    return () => {
      active = false;
    };
  }, [signedIn, account.user?.uid, account.user?.email, loadOverview]);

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
      void loadOverview(true, { silent: true });
    } catch (err) {
      notifyToast(err.message || '取消任务失败。', 'error');
    }
  };

  const handleDeleteJob = async jobId => {
    setBusyAction(`del-job:${jobId}`);
    try {
      await deleteAdminJob(jobId);
      await loadOverview(true, { silent: true });
      notifyToast(`已删除转换任务 ${jobId}。`, 'success');
      return true;
    } catch (err) {
      notifyToast(err.message || '删除任务失败。', 'error');
      return false;
    } finally {
      setBusyAction('');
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
        ...(u.custom_tags || []).map(tag => tag.name),
        ...(u.providers || []).map(p => `${p.provider_id} ${p.label} ${p.email}`),
        !u.is_anonymous ? (u.email_login_enabled ?? u.password?.has_password ? '邮箱登录已开启' : '未开启邮箱登录') : '',
        ...(u.songs || []).map(s => `${s.title} ${s.artist}`),
      ]
        .join(' ')
        .toLowerCase();
      return hay.includes(q);
    });
  }, [data?.users, userSearch, userScope]);

  // Batch selection keeps users chosen under other filters; only users still in the data count.
  const checkedUsers = useMemo(
    () => (data?.users || []).filter(u => checkedUids.has(u.uid)),
    [data?.users, checkedUids],
  );
  useEffect(() => {
    if (!checkedUsers.length) setBatchOpen(false);
  }, [checkedUsers.length]);
  const visibleChecked = filteredUsers.filter(u => checkedUids.has(u.uid)).length;
  const allVisibleChecked = filteredUsers.length > 0 && visibleChecked === filteredUsers.length;
  const toggleChecked = uid => setCheckedUids(current => {
    const next = new Set(current);
    if (next.has(uid)) next.delete(uid);
    else next.add(uid);
    return next;
  });
  const toggleAllVisible = () => setCheckedUids(current => {
    const next = new Set(current);
    for (const u of filteredUsers) {
      if (allVisibleChecked) next.delete(u.uid);
      else next.add(u.uid);
    }
    return next;
  });
  const finishBatch = result => {
    const failed = result.failed?.length || 0;
    notifyToast(
      failed ? `已更新 ${result.updated} 位用户，${failed} 位未能修改账号设置。` : `已批量更新 ${result.updated} 位用户。`,
      failed ? 'warning' : 'success',
    );
    void refreshUserTags();
  };

  const jobMap =useMemo(() => new Map((data?.jobs || []).map(j => [j.id, j])), [data?.jobs]);

  // Every user's workbench jobs, grouped per user and song (all modes of one song sit together).
  const jobGroups = useMemo(() => {
    const users = data?.users || [];
    const byUid = new Map(users.map(u => [u.uid, u]));
    const primaryAdminUid = users.find(u => u.built_in_admin)?.uid || '';
    const groups = new Map();
    for (const j of data?.jobs || []) {
      const uid = j.owner_uid || primaryAdminUid;
      const user = byUid.get(uid);
      const owner = {
        id: uid || 'unbound',
        uid: user ? uid : '',
        name: user?.display_name || user?.email || j.owner_name || (uid ? uid.slice(0, 10) : '未绑定账号'),
        email: user?.email || '',
      };
      const root = j.video?.video_id || j.video?.upload_id || j.comparison_parent || j.dettato_source_job || j.id;
      const key = `${owner.id}:${root}`;
      const songId = j.published?.song_id || '';
      const run = {
        key: `job:${j.id}`,
        jobId: j.id,
        title: j.song_title || j.id,
        artist: j.artist || '',
        state: j.state,
        published: Boolean(songId),
        cover: jobCover(j),
        time: j.created_at || '',
        transcriber: j.transcriber_label,
        dettato_input: j.dettato_input_label,
        arranger: plainArranger(j.arranger_label),
        songHash: songId ? `song?id=${encodeURIComponent(songId)}` : '',
      };
      const group = groups.get(key);
      if (group) group.runs.push(run);
      else groups.set(key, { groupKey: key, owner, runs: [run] });
    }
    const rank = r => (r.published ? 4 : r.state === 'done' ? 3 : r.state === 'running' ? 2 : r.state === 'queued' ? 1 : 0);
    return [...groups.values()]
      .map(group => {
        const runs = [...group.runs].sort((a, b) => rank(b) - rank(a) || String(b.time).localeCompare(String(a.time)));
        const latestTime = runs.reduce((acc, r) => (String(r.time) > String(acc) ? r.time : acc), runs[0].time);
        return { ...group, primary: runs[0], runs, published: runs.some(r => r.published), latestTime };
      })
      .sort((a, b) => String(b.latestTime).localeCompare(String(a.latestTime)));
  }, [data?.jobs, data?.users]);

  const jobOwners = useMemo(() => {
    const owners = new Map();
    for (const group of jobGroups) {
      const item = owners.get(group.owner.id) || { ...group.owner, count: 0 };
      item.count += group.runs.length;
      owners.set(group.owner.id, item);
    }
    return [...owners.values()].sort((a, b) => b.count - a.count);
  }, [jobGroups]);

  const modeChips = useMemo(() => {
    const mt = data?.mode_tasks || {};
    const deviceLabels = new Map((data?.system?.devices || []).map(d => [d.id, d.label]));
    return [
      ...Object.entries(mt.transcriber_counts || {}).map(([key, count]) => ({
        key: `t:${key}`, tone: 'purple', count, label: data?.system?.transcribers?.[key] || key,
      })),
      ...Object.entries(mt.dettato_mode_counts || {}).map(([key, count]) => ({
        key: `d:${key}`, tone: 'teal', count, label: `Dettato · ${mt.dettato_mode_labels?.[key] || key}`,
      })),
      ...Object.entries(mt.device_counts || {}).map(([key, count]) => ({
        key: `v:${key}`, tone: 'orange', count, label: deviceLabels.get(key) || `设备 ${key}`,
      })),
    ];
  }, [data?.mode_tasks, data?.system]);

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

  if (!signedIn) return null;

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

  if (!access.allowed) return null;

  const summary = data?.summary;
  const system = data?.system;

  const navItems = [
    { id: 'overview', label: '总览', Icon: SquaresFour, count: null, desc: '全站用户、转换任务与计算设备的实时概况' },
    { id: 'users', label: '用户管理', Icon: Users, count: summary?.users_registered, desc: '绑定方式、密码状态、头像、邮箱、歌曲与任务' },
    { id: 'jobs', label: '制作任务', Icon: Waveform, count: summary?.jobs_total, desc: '全部用户的 AI 识谱制作任务：按歌曲查看各模式的状态、任务 ID 与运行日志' },
    { id: 'catalog', label: '曲库与上传', Icon: BookOpen, count: summary?.catalog_songs_total, desc: '曲库歌曲、编配版本与本地上传音频' },
    { id: 'settings', label: '模型与显卡', Icon: GraphicsCard, count: null, desc: '管理 AI 识谱工作台可选的加花模型与转录显卡：启用、命名、排序、默认与连接方式' },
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
          label: '制作任务',
          Icon: Waveform,
          tone: 'orange',
          value: formatNumber(summary.jobs_total),
          sub: jobSegments.map(seg => `${seg.label} ${seg.value}`).join(' · '),
          bar: jobsTotal ? jobSegments.map(seg => ({ ...seg, ratio: seg.value / jobsTotal })) : null,
          go: 'jobs',
        },
        {
          id: 'embellish',
          label: '加花模型调用',
          Icon: Sparkle,
          tone: 'purple',
          value: formatNumber(summary.embellish_runs_total),
          sub: `累计 ${formatNumber(summary.embellish_tokens_total)} Tokens`,
          go: 'settings',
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
          go: 'settings',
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

        <div className="admin-main" ref={mainContent} role="region" aria-label="管理员控制台内容" tabIndex={0}>
          <header className="admin-topbar" aria-label="管理员控制台总览栏">
            <div className="admin-topbar-title">
              <span className="admin-eyebrow">
                <ShieldCheck size={13} weight="bold" />
                管理员控制台
                <CaretRight size={10} weight="bold" />
                {activeNav.label}
              </span>
              <h1>{activeNav.label}</h1>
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
                <p>正在聚合用户、制作任务、加花模型与曲库数据…</p>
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
                        最新制作任务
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
                                  <small title={String(j.arranger_label || '').replace(/[（(][^）)]*中转站[^）)]*[）)]/g, '').trim()}>{String(j.arranger_label || '').replace(/[（(][^）)]*中转站[^）)]*[）)]/g, '').trim() || '—'}</small>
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
                    placeholder="搜索邮箱、昵称、UID、标签、绑定方式或歌曲…"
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
                  <div className={`admin-user-batchbar${checkedUsers.length ? ' is-active' : ''}`}>
                    <label className="aub-check">
                      <input
                        type="checkbox"
                        checked={allVisibleChecked}
                        ref={node => { if (node) node.indeterminate = visibleChecked > 0 && !allVisibleChecked; }}
                        onChange={toggleAllVisible}
                      />
                      全选当前列表（{filteredUsers.length}）
                    </label>
                    <span className="aub-count">
                      {checkedUsers.length ? `已选 ${checkedUsers.length} 位用户` : '勾选用户后可批量编辑标签、等级、账号状态与管理员权限'}
                    </span>
                    {checkedUsers.length > 0 && (
                      <div className="aub-bar-actions">
                        <button type="button" className="admin-btn compact" onClick={() => setCheckedUids(new Set())}>
                          清除选择
                        </button>
                        <button type="button" className="admin-btn primary compact" onClick={() => setBatchOpen(true)}>
                          <PencilSimple size={13} />
                          批量编辑
                        </button>
                      </div>
                    )}
                  </div>
                  {filteredUsers.map(u => {
                    const subtitle = u.email || u.phone_number || (u.is_anonymous ? '匿名访客会话' : '未绑定邮箱');
                    const checked = checkedUids.has(u.uid);
                    return (
                      <article
                        key={u.uid}
                        className={`admin-user-card is-compact${checked ? ' is-selected' : ''}`}
                        role="button"
                        tabIndex={0}
                        aria-label={`查看 ${u.display_name || u.email || u.uid} 详细信息`}
                        onClick={() => setSelectedUserUid(u.uid)}
                        onKeyDown={event => {
                          if (event.target !== event.currentTarget) return;
                          if (event.key === 'Enter' || event.key === ' ') {
                            event.preventDefault();
                            setSelectedUserUid(u.uid);
                          }
                        }}
                      >
                        <label className="admin-user-select" onClick={event => event.stopPropagation()}>
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggleChecked(u.uid)}
                            aria-label={`选择 ${u.display_name || u.email || u.uid}`}
                          />
                        </label>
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
                              <span className="aum-level-pill is-sm">Lv.{u.level ?? 6}</span>
                              {u.is_admin && <span className="admin-badge coral">管理员</span>}
                              {u.built_in_admin && <span className="admin-badge purple">主管理员</span>}
                              {u.is_anonymous && <span className="admin-badge sand">匿名</span>}
                              {!u.is_anonymous && (
                                <span className={`admin-badge ${(u.email_login_enabled ?? u.password?.has_password) ? 'sage' : 'sand'}`}>
                                  {(u.email_login_enabled ?? u.password?.has_password) ? '邮箱登录已开启' : '未开启邮箱登录'}
                                </span>
                              )}
                              {u.disabled && <span className="admin-badge danger">已禁用</span>}
                              <UserTagBadges tags={u.custom_tags} />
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
                <div className="admin-panel-title">
                  <h2>
                    <Waveform size={18} weight="duotone" />
                    全部制作任务
                  </h2>
                  <p>按用户与歌曲汇总，点进歌曲查看每个模式的任务 ID、处理流程与运行日志</p>
                </div>
              </div>
              {modeChips.length > 0 && (
                <div className="admin-chip-row admin-job-mix" aria-label="模型、模式与设备使用次数">
                  {modeChips.map(chip => (
                    <span key={chip.key} className={`admin-badge ${chip.tone}`}>
                      {chip.label}：{chip.count} 次
                    </span>
                  ))}
                </div>
              )}
              <AdminJobRuns
                groups={jobGroups}
                owners={jobOwners}
                title={`${formatNumber(jobGroups.length)} 首歌曲 · ${formatNumber((data.jobs || []).length)} 项任务`}
                fullJobMap={jobMap}
                StateBadge={StateBadge}
                Thumb={Thumb}
                busyAction={busyAction}
                onCopy={copyText}
                onNavigate={openHash}
                onDeleteJob={handleDeleteJob}
                onCancelJob={handleCancelJob}
                onOpenOwner={uid => setSelectedUserUid(uid)}
                onPublished={() => void loadOverview(true)}
              />
            </section>
          )}

          {tab === 'settings' && (
            <AdminSettingsPanel
              stats={data?.embellishment?.models || []}
              onChanged={() => void loadOverview(true)}
              notify={message => notifyToast(message)}
            />
          )}

          {data && tab === 'catalog' && (
            <AdminCatalogPanel
              songs={data.catalog?.songs || []}
              versions={catalog.versions || []}
              versionsCount={data.catalog?.versions_count}
              uploads={data.uploads || []}
              jobs={data.jobs || []}
              onOpenSong={id => openHash(`song?id=${encodeURIComponent(id)}`)}
              onCopy={copyText}
            />
          )}
        </div>
      </main>
      {batchOpen && checkedUsers.length > 0 && (
        <AdminUserBatchDialog
          users={checkedUsers}
          tags={data?.user_tags || []}
          onClose={() => setBatchOpen(false)}
          onDone={finishBatch}
        />
      )}
      {selectedUser && (
        <AdminUserDetailModal
          user={selectedUser}
          currentUid={account.user?.uid}
          userTags={data?.user_tags || []}
          onTagsChanged={refreshUserTags}
          catalogSongs={mergedCatalogSongs}
          catalogVersions={catalog.versions || []}
          allJobs={data?.jobs || []}
          roleBusyUid={roleBusyUid}
          StateBadge={StateBadge}
          onClose={() => setSelectedUserUid(null)}
          onCopy={copyText}
          onToggleRole={handleToggleRole}
          onOpenHash={openHash}
          onRefresh={(force = true) => loadOverview(force, { silent: true })}
          onNotify={(message, tone) =>
            window.dispatchEvent(new CustomEvent('classroom:toast', { detail: { message, tone: tone || 'info' } }))
          }
        />
      )}
    </>
  );
}
