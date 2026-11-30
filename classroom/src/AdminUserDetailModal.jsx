import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  ArrowSquareOut,
  BookOpen,
  CheckCircle,
  Clock,
  ClockCounterClockwise,
  Copy,
  Envelope,
  Eye,
  Fire,
  FolderSimple,
  Headphones,
  Heart,
  Key,
  LinkSimple,
  MusicNotes,
  Phone,
  Prohibit,
  ShieldCheck,
  Sparkle,
  Trash,
  UserCircle,
  Warning,
  X,
} from '@phosphor-icons/react';
import { lockPageScroll } from './overlay-lifecycle.js';
import { deleteAdminJob, deleteAdminUser, deleteAdminUserLogins, updateAdminUser } from './admin-api.js';
import { AdminJobRuns } from './AdminJobRuns.jsx';
import { cloudStoreFor } from './cloud-stores.js';
import { cacheKey } from './account-data.js';
import { loginHistory } from './login-history-store.js';
import { clearPreviewTime, summarizePreviewTime } from './recent-preview-stats.js';
import { remoteCoverFallback, songCover } from './song-cover.js';
import { videoCover, workbenchFile } from './workbench-api.js';

const PROVIDER_NAMES = {
  'google.com': 'Google 账号',
  password: '邮箱密码',
  phone: '手机号短信',
  'github.com': 'GitHub',
  'apple.com': 'Apple',
  custom: '自定义登录',
};

const WEEK_LABELS = ['日', '一', '二', '三', '四', '五', '六'];

function readJson(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    if (raw === null) return fallback;
    const parsed = JSON.parse(raw);
    return parsed ?? fallback;
  } catch {
    return fallback;
  }
}

function writeJson(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* Ignore storage quota errors in admin preview. */
  }
}

function readCloudCacheList(uid, key) {
  const entry = readJson(cacheKey(uid, key), null);
  if (entry && Array.isArray(entry.value)) return entry.value;
  return [];
}

function writeCloudCacheList(uid, key, nextList, isCurrentUser) {
  if (isCurrentUser) {
    cloudStoreFor(uid, key, []).update(() => nextList);
    return;
  }
  const existing = readJson(cacheKey(uid, key), null);
  writeJson(cacheKey(uid, key), { ...(existing && typeof existing === 'object' ? existing : {}), value: nextList, dirty: true });
}

function formatDurationZh(seconds) {
  const total = Math.max(0, Math.floor(seconds || 0));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return `${h} 小时 ${m} 分`;
  if (m > 0) return `${m} 分 ${s} 秒`;
  return `${s} 秒`;
}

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

function formatShortDate(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
}

function jobThumbnail(job, fullJob, pubSong) {
  const video = fullJob?.video || job;
  const cover = videoCover(video);
  if (cover) return cover;
  if ((video?.source || job.source) === 'upload') return workbenchFile(job.id, 'thumbnail');
  const videoId = video?.video_id || job.video_id;
  if (videoId) return `https://i.ytimg.com/vi/${videoId}/hqdefault.jpg`;
  if (pubSong) return songCover(pubSong);
  return '';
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
      onError={event => {
        if (!remoteCoverFallback(event)) setBroken(true);
      }}
    />
  );
}

export function AdminUserDetailModal({
  user,
  currentUid,
  catalogSongs = [],
  catalogVersions = [],
  allJobs = [],
  roleBusyUid,
  StateBadge,
  onClose,
  onCopy,
  onToggleRole,
  onOpenHash,
  onRefresh,
  onNotify,
}) {
  const [section, setSection] = useState('profile');
  const [scoreFilter, setScoreFilter] = useState('all');
  const [localRev, setLocalRev] = useState(0);
  const [busyAction, setBusyAction] = useState('');
  const [feedback, setFeedback] = useState(null);

  // Editable account fields
  const [displayName, setDisplayName] = useState(user.display_name || '');
  const [email, setEmail] = useState(user.email || '');
  const [emailVerified, setEmailVerified] = useState(Boolean(user.email_verified));
  const [phoneNumber, setPhoneNumber] = useState(user.phone_number || '');
  const [photoUrl, setPhotoUrl] = useState(user.photo_url || '');
  const [level, setLevel] = useState(String(user.level ?? 6));
  const [newPassword, setNewPassword] = useState('');
  const passwordInputRef = useRef(null);

  // Inline confirmation states
  const [confirmDeletePassword, setConfirmDeletePassword] = useState(false);
  const [confirmDeleteAccount, setConfirmDeleteAccount] = useState(false);
  const [deleteConfirmText, setDeleteConfirmText] = useState('');

  const isCurrentUser = Boolean(currentUid && user.uid === currentUid);
  const isProtected = Boolean(user.built_in_admin || isCurrentUser);
  const emailLoginEnabled = Boolean(user.email_login_enabled ?? user.password?.has_password);
  const hasOtherProvider = (user.providers || []).some(p => p.provider_id && p.provider_id !== 'password');

  // Sync draft inputs whenever user updates
  useEffect(() => {
    setDisplayName(user.display_name || '');
    setEmail(user.email || '');
    setEmailVerified(Boolean(user.email_verified));
    setPhoneNumber(user.phone_number || '');
    setPhotoUrl(user.photo_url || '');
    setLevel(String(user.level ?? 6));
  }, [user.uid, user.display_name, user.email, user.email_verified, user.phone_number, user.photo_url, user.level]);

  // Reset confirmations when switching target user
  useEffect(() => {
    setSection('profile');
    setScoreFilter('all');
    setFeedback(null);
    setNewPassword('');
    setConfirmDeletePassword(false);
    setConfirmDeleteAccount(false);
    setDeleteConfirmText('');
  }, [user.uid]);

  useEffect(() => {
    const unlock = lockPageScroll();
    const onKeyDown = event => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      unlock();
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [onClose]);

  // Build song & version lookup maps
  const songMap = useMemo(() => {
    const map = new Map();
    for (const s of catalogSongs) {
      if (s?.id) map.set(s.id, s);
    }
    return map;
  }, [catalogSongs]);

  const versionMap = useMemo(() => {
    const map = new Map();
    for (const v of catalogVersions) {
      if (v?.id && v?.song_id) map.set(`${v.song_id}:${v.id}`, v);
    }
    return map;
  }, [catalogVersions]);

  const fullJobMap = useMemo(() => {
    const map = new Map();
    for (const j of allJobs) {
      if (j?.id) map.set(j.id, j);
    }
    return map;
  }, [allJobs]);

  // Read UID-isolated local / cloud-cached activity data
  const userActivity = useMemo(() => {
    void localRev;
    const uid = user.uid;
    const scoreFavorites = isCurrentUser
      ? cloudStoreFor(uid, 'favorites', []).getSnapshot().value || []
      : readCloudCacheList(uid, 'favorites');
    const savedArrangements = isCurrentUser
      ? cloudStoreFor(uid, 'practice-favorites', []).getSnapshot().value || []
      : readCloudCacheList(uid, 'practice-favorites');
    const checkins = isCurrentUser
      ? cloudStoreFor(uid, 'checkins', []).getSnapshot().value || []
      : readCloudCacheList(uid, 'checkins');

    const localLogins = readJson(`puyadao.login-history.${uid}`, []);
    const serverLogins = Array.isArray(user.login_events) ? user.login_events : [];
    const mergedLoginsMap = new Map();
    for (const item of [...serverLogins, ...(Array.isArray(localLogins) ? localLogins : [])]) {
      if (!item || !item.at || !item.provider) continue;
      const key = `${item.at}:${item.provider}`;
      const prev = mergedLoginsMap.get(key);
      if (!prev || (!prev.ip && item.ip)) {
        mergedLoginsMap.set(key, {
          at: item.at,
          provider: item.provider,
          device: item.device || prev?.device || '',
          ip: item.ip || prev?.ip || '',
        });
      }
    }
    const logins = [...mergedLoginsMap.values()].sort((a, b) => Number(b.at) - Number(a.at));
    const latestLoginIp = user.last_login_ip || logins.find(item => item.ip)?.ip || '';
    const recent = readJson(`puyadao.score-history.${uid}.recent`, []);
    const practiced = readJson(`puyadao.score-history.${uid}.practiced`, []);
    const previewRaw = readJson(`puyadao.preview-time.${uid}`, []);
    const previewStats = summarizePreviewTime(Array.isArray(previewRaw) ? previewRaw : []);

    const videoFavs = readJson(`puyadao.music-library.${uid}.video-favorites`, []);
    const courseFavs = readJson(`puyadao.music-library.${uid}.course-favorites`, []);
    const workFavs = readJson(`puyadao.music-library.${uid}.work-favorites`, []);
    const playlists = readJson(`puyadao.music-library.${uid}.playlists`, []);

    return {
      scoreFavorites: Array.isArray(scoreFavorites) ? scoreFavorites : [],
      savedArrangements: Array.isArray(savedArrangements) ? savedArrangements : [],
      checkins: Array.isArray(checkins) ? checkins : [],
      logins,
      latestLoginIp,
      recent: Array.isArray(recent) ? recent : [],
      practiced: Array.isArray(practiced) ? practiced : [],
      previewStats,
      videoFavs: Array.isArray(videoFavs) ? videoFavs : [],
      courseFavs: Array.isArray(courseFavs) ? courseFavs : [],
      workFavs: Array.isArray(workFavs) ? workFavs : [],
      playlists: Array.isArray(playlists) ? playlists : [],
    };
  }, [user.uid, user.last_login_ip, user.login_events, isCurrentUser, localRev]);

  // Unified scores list: published catalog songs + workbench creations (published & unpublished) + saved arrangements + practiced
  const unifiedScores = useMemo(() => {
    const publishedIds = new Set();
    const publishedList = (user.songs || []).map(song => {
      publishedIds.add(song.id);
      const cat = songMap.get(song.id);
      return {
        key: `pub:${song.id}`,
        kind: 'published',
        published: true,
        songId: song.id,
        title: song.title || cat?.title || song.id,
        artist: song.artist || cat?.artist || '',
        instrument: song.instrument || cat?.instrument || '吉他',
        keyName: song.key || cat?.key || '',
        bpm: song.bpm || cat?.bpm || null,
        cover: cat ? songCover(cat) : '',
        platform: song.platform || 'catalog',
        time: song.created_at || '',
        navHash: `song?id=${encodeURIComponent(song.id)}`,
        navLabel: '打开歌曲页',
      };
    });

    const jobList = (user.jobs || []).map(job => {
      const pubSongId = job.published?.song_id || '';
      const isPub = Boolean(pubSongId);
      const fullJob = fullJobMap.get(job.id);
      const pubSong = pubSongId ? songMap.get(pubSongId) : null;
      return {
        key: `job:${job.id}`,
        kind: isPub ? 'published-job' : 'draft',
        published: isPub,
        jobId: job.id,
        songId: pubSongId || '',
        title: job.title || job.id,
        artist: job.artist || '',
        instrument: job.instrument || '吉他',
        keyName: job.key || '',
        bpm: job.bpm || null,
        cover: jobThumbnail(job, fullJob, pubSong),
        state: job.state,
        meta: [job.transcriber, job.dettato_input, String(job.arranger || '').replace(/[（(][^）)]*中转站[^）)]*[）)]/g, '').trim()].filter(Boolean).join(' · '),
        time: job.created_at || '',
        navHash: `workbench?job=${encodeURIComponent(job.id)}`,
        navLabel: '打开工作台',
        songHash: isPub ? `song?id=${encodeURIComponent(pubSongId)}` : '',
      };
    });

    const savedList = userActivity.savedArrangements.map(raw => {
      const [songId, versionId] = String(raw).split(':');
      const song = songMap.get(songId);
      const version = versionMap.get(raw);
      return {
        key: `saved:${raw}`,
        rawId: raw,
        kind: 'saved',
        published: true,
        songId,
        versionId,
        title: song?.title || songId,
        artist: song?.artist || '',
        instrument: version?.instrument || song?.instrument || '吉他',
        meta: version ? [version.subtitle || version.author].filter(Boolean).join(' · ') : '收藏的编配版本',
        cover: song ? songCover(song) : '',
        navHash: `song?id=${encodeURIComponent(songId)}`,
        navLabel: '查看曲谱',
      };
    });

    const practicedList = userActivity.practiced.map(item => {
      const song = songMap.get(item.songId);
      return {
        key: `prac:${item.songId}:${item.versionId || ''}`,
        songId: item.songId,
        versionId: item.versionId,
        kind: 'practiced',
        published: true,
        title: song?.title || item.songId,
        artist: song?.artist || '',
        instrument: song?.instrument || '吉他',
        cover: song ? songCover(song) : '',
        time: item.viewedAt,
        navHash: `song?id=${encodeURIComponent(item.songId)}`,
        navLabel: '继续练习',
      };
    });

    return {
      published: publishedList,
      jobs: jobList,
      drafts: jobList.filter(item => !item.published),
      saved: savedList,
      practiced: practicedList,
      allCount: publishedList.length + jobList.length + savedList.length + practicedList.length,
    };
  }, [user.songs, user.jobs, userActivity.savedArrangements, userActivity.practiced, songMap, versionMap, fullJobMap]);

  const groupedJobCards = useMemo(() => {
    const groups = new Map();
    for (const item of unifiedScores.jobs) {
      const fullJob = fullJobMap.get(item.jobId);
      const videoId = fullJob?.video?.video_id || fullJob?.comparison_parent || item.jobId;
      const groupKey = videoId || item.jobId;
      const existing = groups.get(groupKey);
      if (existing) {
        existing.runs.push(item);
      } else {
        groups.set(groupKey, { groupKey, runs: [item] });
      }
    }
    const rank = item => (item.published ? 4 : item.state === 'done' ? 3 : item.state === 'running' ? 2 : item.state === 'queued' ? 1 : 0);
    return [...groups.values()].map(({ groupKey, runs }) => {
      const sorted = [...runs].sort((a, b) => rank(b) - rank(a) || String(b.time).localeCompare(String(a.time)));
      const primary = sorted[0];
      const latestTime = sorted.reduce((acc, r) => (String(r.time) > String(acc) ? r.time : acc), primary.time);
      return {
        groupKey,
        primary,
        runs: sorted,
        published: sorted.some(r => r.published),
        latestTime,
      };
    });
  }, [unifiedScores.jobs, fullJobMap]);

  const totalFavoritesCount =
    userActivity.scoreFavorites.length +
    userActivity.videoFavs.length +
    userActivity.courseFavs.length +
    userActivity.workFavs.length;

  const showMessage = (tone, text) => {
    setFeedback({ tone, text });
    onNotify?.(text, tone === 'error' ? 'error' : 'info');
  };

  const runUpdate = async (actionKey, patch, successText) => {
    setBusyAction(actionKey);
    setFeedback(null);
    try {
      await updateAdminUser(user.uid, patch);
      await onRefresh(true);
      showMessage('ok', successText);
      return true;
    } catch (err) {
      showMessage('error', err.message || '操作失败，请重试。');
      return false;
    } finally {
      setBusyAction('');
    }
  };

  const handleSaveProfile = async event => {
    event.preventDefault();
    const parsedLevel = Number.parseInt(level, 10);
    if (!Number.isInteger(parsedLevel) || parsedLevel < 1 || parsedLevel > 99) {
      showMessage('error', '等级必须是 1 到 99 之间的整数。');
      return;
    }
    const patch = {
      display_name: displayName.trim(),
      photo_url: photoUrl.trim(),
      level: parsedLevel,
    };
    if (!user.built_in_admin && email.trim() && email.trim() !== (user.email || '')) {
      patch.email = email.trim();
    }
    if (Boolean(emailVerified) !== Boolean(user.email_verified)) {
      patch.email_verified = Boolean(emailVerified);
    }
    if (phoneNumber.trim() !== (user.phone_number || '')) {
      patch.phone_number = phoneNumber.trim();
    }
    await runUpdate('profile', patch, '用户账号资料已保存。');
  };

  const handleSetPassword = async event => {
    event.preventDefault();
    if (newPassword.length < 6) {
      showMessage('error', '新密码至少需要 6 位字符。');
      return;
    }
    const ok = await runUpdate(
      'password-set',
      { password: newPassword },
      emailLoginEnabled ? '已更新该用户的登录密码。' : '已为该用户开启普通邮箱登录并设置密码。',
    );
    if (ok) setNewPassword('');
  };

  const handleDeletePassword = async () => {
    const ok = await runUpdate('password-del', { delete_password: true }, '已关闭该用户的普通邮箱登录。');
    if (ok) setConfirmDeletePassword(false);
  };

  const handleToggleEmailLogin = () => {
    if (emailLoginEnabled) {
      if (!hasOtherProvider) return;
      void handleDeletePassword();
      return;
    }
    if (!user.email) {
      showMessage('error', '该用户尚未绑定邮箱，请先在上方填写并保存邮箱后再开启普通邮箱登录。');
      return;
    }
    setFeedback({ tone: 'ok', text: '请在下方输入 6 位以上登录密码并点击“开启并设置密码”，即可为该用户开启普通邮箱登录。' });
    passwordInputRef.current?.focus();
  };

  const handleUnlinkProvider = async providerId => {
    await runUpdate(`unlink:${providerId}`, { delete_provider: providerId }, `已解绑 ${PROVIDER_NAMES[providerId] || providerId}。`);
  };

  const handleToggleDisabled = async () => {
    const nextDisabled = !user.disabled;
    await runUpdate('disable', { disabled: nextDisabled }, nextDisabled ? '已禁用该账号。' : '已恢复启用该账号。');
  };

  const handleDeleteAccount = async () => {
    setBusyAction('delete-account');
    setFeedback(null);
    try {
      await deleteAdminUser(user.uid);
      onNotify?.(`已删除账号 ${user.display_name || user.email || user.uid}`, 'info');
      onClose();
      await onRefresh(true);
    } catch (err) {
      showMessage('error', err.message || '删除账号失败。');
    } finally {
      setBusyAction('');
    }
  };

  const handleDeleteJob = async jobId => {
    setBusyAction(`del-job:${jobId}`);
    setFeedback(null);
    try {
      await deleteAdminJob(jobId);
      await onRefresh(true);
      showMessage('ok', `已删除转换任务 ${jobId}。`);
      return true;
    } catch (err) {
      showMessage('error', err.message || '删除任务失败。');
      return false;
    } finally {
      setBusyAction('');
    }
  };

  // Local / cloud-cache deletion handlers
  const handleDeleteLoginEntry = async target => {
    const localList = readJson(`puyadao.login-history.${user.uid}`, []);
    const next = (Array.isArray(localList) ? localList : []).filter(item => !(item.at === target.at && item.provider === target.provider));
    writeJson(`puyadao.login-history.${user.uid}`, next);
    loginHistory.refresh(`puyadao.login-history.${user.uid}`);
    setLocalRev(v => v + 1);
    try {
      await deleteAdminUserLogins(user.uid, { at: target.at, provider: target.provider });
      await onRefresh(true);
    } catch {
      /* Local deletion succeeded even if backend is older. */
    }
    showMessage('ok', '已移除该条登录记录。');
  };

  const handleClearLogins = async () => {
    writeJson(`puyadao.login-history.${user.uid}`, []);
    loginHistory.refresh(`puyadao.login-history.${user.uid}`);
    setLocalRev(v => v + 1);
    try {
      await deleteAdminUserLogins(user.uid);
      await onRefresh(true);
    } catch {
      /* Local deletion succeeded even if backend is older. */
    }
    showMessage('ok', '已清空登录记录。');
  };

  const handleRemoveFavoriteScore = songId => {
    const next = userActivity.scoreFavorites.filter(id => id !== songId);
    writeCloudCacheList(user.uid, 'favorites', next, isCurrentUser);
    setLocalRev(v => v + 1);
    showMessage('ok', '已移除该乐谱收藏。');
  };

  const handleRemoveMediaFavorite = (kind, id) => {
    const key = `puyadao.music-library.${user.uid}.${kind}-favorites`;
    const list = readJson(key, []);
    writeJson(key, Array.isArray(list) ? list.filter(item => item.id !== id) : []);
    setLocalRev(v => v + 1);
    showMessage('ok', '已移除该收藏项。');
  };

  const handleDeletePlaylist = playlistId => {
    const key = `puyadao.music-library.${user.uid}.playlists`;
    const list = readJson(key, []);
    writeJson(key, Array.isArray(list) ? list.filter(item => item.id !== playlistId) : []);
    setLocalRev(v => v + 1);
    showMessage('ok', '已删除该收藏夹。');
  };

  const handleRemoveSavedArrangement = rawId => {
    const next = userActivity.savedArrangements.filter(id => id !== rawId);
    writeCloudCacheList(user.uid, 'practice-favorites', next, isCurrentUser);
    setLocalRev(v => v + 1);
    showMessage('ok', '已移除收藏编配。');
  };

  const handleRemovePracticed = (songId, versionId) => {
    const key = `puyadao.score-history.${user.uid}.practiced`;
    const next = userActivity.practiced.filter(item => !(item.songId === songId && item.versionId === versionId));
    writeJson(key, next);
    setLocalRev(v => v + 1);
    showMessage('ok', '已移除该练习记录。');
  };

  const handleRemoveRecent = songId => {
    const key = `puyadao.score-history.${user.uid}.recent`;
    const next = userActivity.recent.filter(item => item.songId !== songId);
    writeJson(key, next);
    setLocalRev(v => v + 1);
    showMessage('ok', '已移除该浏览记录。');
  };

  const handleClearRecentAndPreview = () => {
    writeJson(`puyadao.score-history.${user.uid}.recent`, []);
    clearPreviewTime(user.uid);
    setLocalRev(v => v + 1);
    showMessage('ok', '已清空最近浏览记录与预览时长统计。');
  };

  const navigateAndClose = hash => {
    onClose();
    onOpenHash(hash);
  };

  const tabs = [
    { id: 'profile', label: '账号资料', Icon: UserCircle, desc: '修改资料、等级、邮箱、密码、绑定与危险操作' },
    { id: 'logins', label: '登录记录', Icon: ClockCounterClockwise, count: userActivity.logins.length, desc: '账号会话时间与本浏览器成功登录记录' },
    { id: 'favorites', label: '收藏', Icon: Heart, count: totalFavoritesCount, desc: '收藏的乐谱、媒体与自定义收藏夹' },
    { id: 'scores', label: '乐谱与制作', Icon: BookOpen, count: unifiedScores.allCount, desc: '已发布曲库作品、工作台未发布制作、编配与练习' },
    { id: 'recent', label: '最近浏览', Icon: Eye, count: userActivity.recent.length, desc: '总预览时长、近 7 天趋势与最近浏览记录' },
  ];

  const activeTab = tabs.find(t => t.id === section) || tabs[0];
  const stats = userActivity.previewStats;
  const maxDaySeconds = Math.max(60, ...stats.week.map(d => d.seconds));
  const expectedConfirm = user.email || user.uid;

  return createPortal(
    <div
      className="admin-modal-backdrop"
      role="presentation"
      onPointerDown={event => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="admin-user-modal is-inspector" role="dialog" aria-modal="true" aria-labelledby="admin-user-modal-title">
        <aside className="aum-rail" aria-label="用户详情导航">
          <div className="aum-identity">
            <div className="aum-identity-top">
              {user.photo_url ? (
                <img className="admin-avatar is-lg" src={user.photo_url} alt={`${user.display_name || user.email || user.uid} 头像`} />
              ) : (
                <div className="admin-avatar-fallback is-lg" aria-hidden="true">
                  {(user.display_name || user.email || '访').slice(0, 1).toUpperCase()}
                </div>
              )}
              <div className="aum-identity-copy">
                <h2 id="admin-user-modal-title">{user.display_name || (user.is_anonymous ? '匿名访客' : '未设置昵称')}</h2>
                <div className="aum-identity-badges">
                  <span className="aum-level-pill" title="用户等级">
                    Lv.{user.level ?? 6}
                  </span>
                  {user.is_admin && <span className="admin-badge coral">管理员</span>}
                  {user.built_in_admin && <span className="admin-badge purple">主管理员</span>}
                  {user.is_anonymous && <span className="admin-badge sand">匿名</span>}
                  {user.disabled && <span className="admin-badge danger">已禁用</span>}
                </div>
              </div>
            </div>
            <div className="aum-uid-bar">
              <span className="admin-mono" title={user.uid}>
                UID: {user.uid}
              </span>
              <button type="button" className="aum-icon-btn" onClick={() => onCopy(user.uid)} title="复制 UID" aria-label="复制 UID">
                <Copy size={13} />
              </button>
            </div>
          </div>

          <nav className="aum-nav">
            {tabs.map(({ id, label, Icon, count }) => (
              <button
                key={id}
                type="button"
                className={`aum-nav-item ${section === id ? 'is-active' : ''}`}
                aria-current={section === id ? 'page' : undefined}
                onClick={() => {
                  setSection(id);
                  setFeedback(null);
                }}
              >
                <Icon size={17} weight={section === id ? 'fill' : 'regular'} />
                <span>{label}</span>
                {count !== undefined && <span className="aum-nav-count">{count}</span>}
              </button>
            ))}
          </nav>

          <div className="aum-rail-meta">
            <div>
              <span>注册时间</span>
              <strong>{formatShortDate(user.created_at)}</strong>
            </div>
            <div>
              <span>最近登录</span>
              <strong>{formatShortDate(user.last_login_at)}</strong>
            </div>
            <div>
              <span>登录 IP</span>
              <strong className="admin-mono" title={userActivity.latestLoginIp || undefined}>{userActivity.latestLoginIp || '—'}</strong>
            </div>
            <div>
              <span>总预览时长</span>
              <strong>{formatDurationZh(stats.total)}</strong>
            </div>
          </div>
        </aside>

        <div className="aum-content">
          <header className="aum-header">
            <div>
              <h3>{activeTab.label}</h3>
              <p>{activeTab.desc}</p>
            </div>
            <button type="button" className="admin-modal-close" aria-label="关闭用户详情" onClick={onClose}>
              <X size={18} />
            </button>
          </header>

          {feedback && (
            <div className={`aum-feedback ${feedback.tone === 'error' ? 'is-error' : 'is-ok'}`} role="status">
              {feedback.tone === 'error' ? <Warning size={15} weight="fill" /> : <CheckCircle size={15} weight="fill" />}
              <span>{feedback.text}</span>
            </div>
          )}

          <div className="aum-scroll">
            {section === 'profile' && (
              <div className="aum-stack">
                <form className="aum-card" onSubmit={handleSaveProfile}>
                  <div className="aum-card-head">
                    <h4>
                      <UserCircle size={16} weight="duotone" />
                      基础资料与等级
                    </h4>
                    <button type="submit" className="admin-btn primary compact" disabled={busyAction === 'profile'}>
                      {busyAction === 'profile' ? '保存中…' : '保存更改'}
                    </button>
                  </div>

                  <div className="aum-form-grid">
                    <label className="aum-field">
                      <span>显示名称</span>
                      <input
                        type="text"
                        value={displayName}
                        maxLength={100}
                        placeholder="未设置昵称"
                        onChange={e => setDisplayName(e.target.value)}
                      />
                    </label>

                    <label className="aum-field">
                      <span>用户等级（Lv.1–99）</span>
                      <div className="aum-level-input">
                        <span>Lv.</span>
                        <input
                          type="number"
                          min={1}
                          max={99}
                          value={level}
                          onChange={e => setLevel(e.target.value)}
                        />
                      </div>
                    </label>

                    <label className="aum-field">
                      <span>邮箱地址</span>
                      <input
                        type="email"
                        value={email}
                        disabled={user.built_in_admin}
                        placeholder="未绑定邮箱"
                        title={user.built_in_admin ? '内置主管理员邮箱不可直接修改' : undefined}
                        onChange={e => setEmail(e.target.value)}
                      />
                      <label className="aum-checkbox">
                        <input
                          type="checkbox"
                          checked={emailVerified}
                          onChange={e => setEmailVerified(e.target.checked)}
                        />
                        <span>标记邮箱为已验证</span>
                      </label>
                    </label>

                    <label className="aum-field">
                      <span>手机号码（E.164 格式）</span>
                      <input
                        type="tel"
                        value={phoneNumber}
                        placeholder="留空可清除，例如 +85212345678"
                        onChange={e => setPhoneNumber(e.target.value)}
                      />
                    </label>

                    <label className="aum-field is-wide">
                      <span>头像链接</span>
                      <div className="aum-input-action">
                        <input
                          type="url"
                          value={photoUrl}
                          placeholder="https://... 或留空清除头像"
                          onChange={e => setPhotoUrl(e.target.value)}
                        />
                        {photoUrl && (
                          <button type="button" className="admin-btn compact" onClick={() => setPhotoUrl('')}>
                            清除
                          </button>
                        )}
                      </div>
                    </label>
                  </div>
                </form>

                <div className="aum-card">
                  <div className="aum-card-head">
                    <h4>
                      <Key size={16} weight="duotone" />
                      密码与登录方式
                    </h4>
                    <span className={`admin-badge ${emailLoginEnabled ? 'sage' : 'sand'}`}>
                      {emailLoginEnabled ? '邮箱登录已开启' : '未开启邮箱登录'}
                    </span>
                  </div>

                  <div className="aum-email-login-row">
                    <div>
                      <div className="aum-email-login-title">
                        <strong>普通邮箱登录</strong>
                        <span className={`admin-badge ${emailLoginEnabled ? 'sage' : 'sand'}`}>
                          {emailLoginEnabled ? '已开启' : '未开启'}
                        </span>
                      </div>
                      <p>
                        {user.is_anonymous
                          ? '匿名访客无邮箱，无法开启普通邮箱登录。'
                          : emailLoginEnabled
                            ? hasOtherProvider
                              ? '已开启，该用户可使用绑定邮箱和密码登录；关闭后将仅保留其他已绑定方式。'
                              : '当前账号仅绑定了邮箱密码登录，无法关闭。'
                            : user.email
                              ? '未开启；开启并设置 6 位以上密码后，该用户可直接使用邮箱和密码登录。'
                              : '该用户尚未绑定邮箱，请先在上方保存邮箱后再开启。'}
                      </p>
                    </div>
                    <input
                      type="checkbox"
                      role="switch"
                      className="aum-switch"
                      aria-label="普通邮箱登录"
                      checked={emailLoginEnabled}
                      disabled={
                        busyAction === 'password-del' ||
                        busyAction === 'password-set' ||
                        user.is_anonymous ||
                        (!emailLoginEnabled && !user.email) ||
                        (emailLoginEnabled && !hasOtherProvider)
                      }
                      title={
                        emailLoginEnabled && !hasOtherProvider
                          ? '该账号仅绑定了邮箱密码登录，无法关闭'
                          : !emailLoginEnabled && !user.email
                            ? '请先绑定邮箱'
                            : undefined
                      }
                      onChange={handleToggleEmailLogin}
                    />
                  </div>

                  <p className="aum-muted-note">
                    {user.password?.label}
                    {user.password?.updated_at ? ` · 上次修改 ${formatDateTime(user.password.updated_at)}` : ''}
                    {user.password?.hash_preview ? ` · 摘要 ${user.password.hash_preview}` : ''}
                  </p>

                  <form className="aum-password-row" onSubmit={handleSetPassword}>
                    <input
                      ref={passwordInputRef}
                      type="password"
                      value={newPassword}
                      minLength={6}
                      maxLength={128}
                      autoComplete="new-password"
                      placeholder={emailLoginEnabled ? '输入 6 位以上新密码，直接为用户重置密码' : '输入 6 位以上新密码，开启普通邮箱登录'}
                      onChange={e => setNewPassword(e.target.value)}
                    />
                    <button
                      type="submit"
                      className="admin-btn compact"
                      disabled={!newPassword || newPassword.length < 6 || busyAction === 'password-set' || (!emailLoginEnabled && !user.email)}
                    >
                      {busyAction === 'password-set' ? '更新中…' : emailLoginEnabled ? '重置密码' : '开启并设置密码'}
                    </button>
                    {emailLoginEnabled && hasOtherProvider && (
                      <button
                        type="button"
                        className="admin-btn compact danger"
                        title="关闭普通邮箱登录并删除密码（按住 Shift 点击可直接关闭）"
                        disabled={busyAction === 'password-del'}
                        onClick={event => {
                          if (event.shiftKey) {
                            void handleDeletePassword();
                            return;
                          }
                          setConfirmDeletePassword(v => !v);
                        }}
                      >
                        <Trash size={13} />
                        关闭邮箱登录
                      </button>
                    )}
                  </form>

                  {confirmDeletePassword && (
                    <div className="aum-inline-confirm">
                      <span>确认关闭该用户的普通邮箱登录？关闭后将移除密码，仅保留其他已绑定方式登录。</span>
                      <div className="admin-chip-row">
                        <button type="button" className="admin-btn compact" onClick={() => setConfirmDeletePassword(false)}>
                          取消
                        </button>
                        <button
                          type="button"
                          className="admin-btn compact danger"
                          disabled={busyAction === 'password-del'}
                          onClick={handleDeletePassword}
                        >
                          {busyAction === 'password-del' ? '关闭中…' : '确认关闭'}
                        </button>
                      </div>
                    </div>
                  )}

                  <div className="aum-provider-list">
                    <span className="aum-sub-label">
                      <LinkSimple size={13} />
                      已绑定的登录方式
                    </span>
                    {user.providers?.length ? (
                      <div className="aum-provider-rows">
                        {user.providers.map((p, idx) => (
                          <div key={`${p.provider_id}-${idx}`} className="aum-provider-row">
                            <div className="admin-chip-row">
                              <span className="admin-badge teal">{p.label}</span>
                              <span className="admin-mono">{p.email || p.raw_id || p.provider_id}</span>
                            </div>
                            <button
                              type="button"
                              className="admin-btn compact"
                              disabled={user.providers.length <= 1 || busyAction === `unlink:${p.provider_id}`}
                              title={user.providers.length <= 1 ? '至少需保留一种登录方式' : `解绑 ${p.label}`}
                              onClick={() => handleUnlinkProvider(p.provider_id)}
                            >
                              解绑
                            </button>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="aum-muted-note">{user.is_anonymous ? '当前为匿名访客会话，无绑定登录方式。' : '暂无已绑定的第三方方式。'}</p>
                    )}
                  </div>
                </div>

                <div className="aum-card is-danger">
                  <div className="aum-card-head">
                    <h4>
                      <ShieldCheck size={16} weight="duotone" />
                      权限与危险操作
                    </h4>
                  </div>

                  <div className="aum-danger-rows">
                    <div className="aum-danger-row">
                      <div>
                        <strong>管理员权限</strong>
                        <p>{user.is_admin ? '当前拥有管理员控制台访问与操作权限。' : '普通学习者账号，无管理员权限。'}</p>
                      </div>
                      {!user.is_anonymous && (
                        <button
                          type="button"
                          className={`admin-btn compact ${user.is_admin ? 'danger' : 'primary'}`}
                          disabled={roleBusyUid === user.uid || (user.is_admin && isProtected)}
                          title={user.is_admin && isProtected ? '内置主管理员或当前登录管理员不可取消权限' : undefined}
                          onClick={() => void onToggleRole(user)}
                        >
                          <ShieldCheck size={14} />
                          {roleBusyUid === user.uid ? '处理中…' : user.is_admin ? '取消管理员' : '设为管理员'}
                        </button>
                      )}
                    </div>

                    <div className="aum-danger-row">
                      <div>
                        <strong>账号启用状态</strong>
                        <p>{user.disabled ? '该账号已被禁用，用户无法登录。' : '账号正常启用中。'}</p>
                      </div>
                      <button
                        type="button"
                        className={`admin-btn compact ${user.disabled ? 'primary' : 'danger'}`}
                        disabled={busyAction === 'disable' || (!user.disabled && isProtected)}
                        title={!user.disabled && isProtected ? '内置主管理员或当前登录管理员不可禁用' : undefined}
                        onClick={handleToggleDisabled}
                      >
                        <Prohibit size={14} />
                        {busyAction === 'disable' ? '处理中…' : user.disabled ? '恢复启用' : '禁用账号'}
                      </button>
                    </div>

                    <div className="aum-danger-row">
                      <div>
                        <strong>永久删除账号</strong>
                        <p>从 Firebase 身份服务中彻底移除该用户账号，操作不可撤销。</p>
                      </div>
                      <button
                        type="button"
                        className="admin-btn compact danger"
                        disabled={isProtected || busyAction === 'delete-account'}
                        title={isProtected ? '内置主管理员或当前登录管理员不可删除' : undefined}
                        onClick={() => {
                          setConfirmDeleteAccount(v => !v);
                          setDeleteConfirmText('');
                        }}
                      >
                        <Trash size={14} />
                        删除账号
                      </button>
                    </div>

                    {confirmDeleteAccount && !isProtected && (
                      <div className="aum-inline-confirm is-strong">
                        <p>
                          请输入 <code>{expectedConfirm}</code> 以确认永久删除此用户账号：
                        </p>
                        <div className="aum-password-row">
                          <input
                            type="text"
                            value={deleteConfirmText}
                            placeholder={expectedConfirm}
                            onChange={e => setDeleteConfirmText(e.target.value)}
                          />
                          <button type="button" className="admin-btn compact" onClick={() => setConfirmDeleteAccount(false)}>
                            取消
                          </button>
                          <button
                            type="button"
                            className="admin-btn compact danger"
                            disabled={deleteConfirmText.trim() !== expectedConfirm || busyAction === 'delete-account'}
                            onClick={handleDeleteAccount}
                          >
                            {busyAction === 'delete-account' ? '删除中…' : '确认永久删除'}
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            )}

            {section === 'logins' && (
              <div className="aum-stack">
                <div className="aum-card">
                  <div className="aum-card-head">
                    <h4>
                      <Clock size={16} weight="duotone" />
                      Firebase 认证会话概况
                    </h4>
                  </div>
                  <div className="aum-kpi-strip">
                    <div>
                      <span>注册时间</span>
                      <strong>{formatDateTime(user.created_at)}</strong>
                    </div>
                    <div>
                      <span>最近登录</span>
                      <strong>{formatDateTime(user.last_login_at)}</strong>
                    </div>
                    <div>
                      <span>最近登录 IP</span>
                      <strong className="admin-mono">{userActivity.latestLoginIp || '—'}</strong>
                    </div>
                    <div>
                      <span>最近令牌刷新</span>
                      <strong>{formatDateTime(user.last_refresh_at)}</strong>
                    </div>
                  </div>
                </div>

                <div className="aum-card">
                  <div className="aum-card-head">
                    <h4>
                      <ClockCounterClockwise size={16} weight="duotone" />
                      登录历史记录（{userActivity.logins.length}）
                    </h4>
                    {userActivity.logins.length > 0 && (
                      <button type="button" className="admin-btn compact danger" onClick={handleClearLogins}>
                        <Trash size={13} />
                        清空记录
                      </button>
                    )}
                  </div>

                  {userActivity.logins.length ? (
                    <div className="aum-list">
                      {userActivity.logins.map((item, idx) => (
                        <div key={`${item.at}-${item.provider}-${idx}`} className="aum-row">
                          <div className="aum-row-main">
                            <div className="admin-chip-row">
                              <span className="admin-badge teal">{PROVIDER_NAMES[item.provider] || item.provider}</span>
                              {idx === 0 && <span className="admin-badge sage">最近一次</span>}
                              <strong>{formatDateTime(item.at)}</strong>
                            </div>
                            <small>
                              {item.device || '未知设备 / 浏览器'}
                              {' · '}
                              <span className="admin-mono">IP {item.ip || '未记录'}</span>
                            </small>
                          </div>
                          <button
                            type="button"
                            className="aum-icon-btn is-danger"
                            title="删除这条登录记录"
                            aria-label="删除这条登录记录"
                            onClick={() => handleDeleteLoginEntry(item)}
                          >
                            <Trash size={14} />
                          </button>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="aum-empty">
                      <ClockCounterClockwise size={26} />
                      <p>当前浏览器暂无该用户的详细登录历史记录。</p>
                    </div>
                  )}
                </div>
              </div>
            )}

            {section === 'favorites' && (
              <div className="aum-stack">
                <div className="aum-card">
                  <div className="aum-card-head">
                    <h4>
                      <Heart size={16} weight="duotone" />
                      收藏的乐谱（{userActivity.scoreFavorites.length}）
                    </h4>
                  </div>

                  {userActivity.scoreFavorites.length ? (
                    <div className="aum-list">
                      {[...userActivity.scoreFavorites].reverse().map(songId => {
                        const song = songMap.get(songId);
                        return (
                          <div key={songId} className="aum-row">
                            <div className="aum-media-row">
                              <Thumb src={song ? songCover(song) : ''} FallbackIcon={MusicNotes} />
                              <div className="aum-row-main">
                                <strong>{song?.title || songId}</strong>
                                <small>
                                  {song
                                    ? [song.artist, song.instrument, song.key, song.bpm ? `${song.bpm} BPM` : ''].filter(Boolean).join(' · ')
                                    : `曲谱编号 ${songId}`}
                                </small>
                              </div>
                            </div>
                            <div className="admin-chip-row">
                              <button
                                type="button"
                                className="admin-btn compact"
                                onClick={() => navigateAndClose(`song?id=${encodeURIComponent(songId)}`)}
                              >
                                <ArrowSquareOut size={13} />
                                查看曲谱
                              </button>
                              <button
                                type="button"
                                className="aum-icon-btn is-danger"
                                title="移除收藏"
                                aria-label={`移除收藏 ${song?.title || songId}`}
                                onClick={() => handleRemoveFavoriteScore(songId)}
                              >
                                <Trash size={14} />
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  ) : (
                    <div className="aum-empty">
                      <Heart size={26} />
                      <p>暂无已收藏的乐谱。</p>
                    </div>
                  )}
                </div>

                {(userActivity.videoFavs.length > 0 || userActivity.courseFavs.length > 0 || userActivity.workFavs.length > 0) && (
                  <div className="aum-card">
                    <div className="aum-card-head">
                      <h4>
                        <Sparkle size={16} weight="duotone" />
                        视频 / 课程 / 作品收藏（
                        {userActivity.videoFavs.length + userActivity.courseFavs.length + userActivity.workFavs.length}）
                      </h4>
                    </div>
                    <div className="aum-list">
                      {[
                        ...userActivity.videoFavs.map(item => ({ ...item, kind: 'video', kindLabel: '视频' })),
                        ...userActivity.courseFavs.map(item => ({ ...item, kind: 'course', kindLabel: '课程' })),
                        ...userActivity.workFavs.map(item => ({ ...item, kind: 'work', kindLabel: '作品' })),
                      ].map(item => (
                        <div key={`${item.kind}:${item.id}`} className="aum-row">
                          <div className="aum-row-main">
                            <div className="admin-chip-row">
                              <span className="admin-badge purple">{item.kindLabel}</span>
                              <strong>{item.title}</strong>
                            </div>
                            {item.author && <small>{item.author}</small>}
                          </div>
                          <button
                            type="button"
                            className="aum-icon-btn is-danger"
                            title="移除收藏"
                            onClick={() => handleRemoveMediaFavorite(item.kind, item.id)}
                          >
                            <Trash size={14} />
                          </button>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {userActivity.playlists.length > 0 && (
                  <div className="aum-card">
                    <div className="aum-card-head">
                      <h4>
                        <FolderSimple size={16} weight="duotone" />
                        自定义收藏夹（{userActivity.playlists.length}）
                      </h4>
                    </div>
                    <div className="aum-list">
                      {userActivity.playlists.map(pl => (
                        <div key={pl.id} className="aum-row">
                          <div className="aum-row-main">
                            <strong>{pl.name}</strong>
                            <small>包含 {pl.items?.length || 0} 项收藏</small>
                          </div>
                          <button
                            type="button"
                            className="aum-icon-btn is-danger"
                            title="删除收藏夹"
                            onClick={() => handleDeletePlaylist(pl.id)}
                          >
                            <Trash size={14} />
                          </button>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            {section === 'scores' && (
              <div className="aum-stack">
                <div className="aum-subtabs" role="tablist" aria-label="乐谱分类筛选">
                  {[
                    { id: 'all', label: `全部（${unifiedScores.allCount}）` },
                    { id: 'published', label: `已发布曲库（${unifiedScores.published.length}）` },
                    { id: 'jobs', label: `工作台制作（${unifiedScores.jobs.length}）` },
                    { id: 'drafts', label: `未发布（${unifiedScores.drafts.length}）` },
                    { id: 'saved', label: `收藏编配（${unifiedScores.saved.length}）` },
                    { id: 'practiced', label: `练习记录（${unifiedScores.practiced.length}）` },
                  ].map(item => (
                    <button
                      key={item.id}
                      type="button"
                      role="tab"
                      aria-selected={scoreFilter === item.id}
                      className={`admin-pill ${scoreFilter === item.id ? 'is-active' : ''}`}
                      onClick={() => setScoreFilter(item.id)}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>

                {(scoreFilter === 'all' || scoreFilter === 'published') && (
                  <div className="aum-card">
                    <div className="aum-card-head">
                      <h4>
                        <MusicNotes size={16} weight="duotone" />
                        已发布到曲库的乐谱（{unifiedScores.published.length}）
                      </h4>
                    </div>
                    {unifiedScores.published.length ? (
                      <div className="aum-list">
                        {unifiedScores.published.map(item => (
                          <div key={item.key} className="aum-row">
                            <div className="aum-media-row">
                              <Thumb src={item.cover} FallbackIcon={MusicNotes} />
                              <div className="aum-row-main">
                                <div className="admin-chip-row">
                                  <strong>{item.title}</strong>
                                  <span className="admin-badge sage">已发布</span>
                                </div>
                                <small>
                                  {[item.artist, item.instrument, item.keyName, item.bpm ? `${Math.round(item.bpm)} BPM` : '']
                                    .filter(Boolean)
                                    .join(' · ')}
                                </small>
                              </div>
                            </div>
                            <button type="button" className="admin-btn compact" onClick={() => navigateAndClose(item.navHash)}>
                              <ArrowSquareOut size={13} />
                              {item.navLabel}
                            </button>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="aum-muted-note">该用户尚未发布曲库乐谱。</p>
                    )}
                  </div>
                )}

                {(scoreFilter === 'all' || scoreFilter === 'jobs' || scoreFilter === 'drafts') && (
                  <div className="aum-card">
                    <AdminJobRuns
                      groups={scoreFilter === 'drafts' ? groupedJobCards.filter(g => !g.published) : groupedJobCards}
                      title={
                        scoreFilter === 'drafts'
                          ? `未发布的工作台制作（${groupedJobCards.filter(g => !g.published).length} 首 · ${unifiedScores.drafts.length} 项任务）`
                          : `工作台制作任务（${groupedJobCards.length} 首 · ${unifiedScores.jobs.length} 项任务）`
                      }
                      fullJobMap={fullJobMap}
                      StateBadge={StateBadge}
                      Thumb={Thumb}
                      busyAction={busyAction}
                      onCopy={onCopy}
                      onNavigate={navigateAndClose}
                      onDeleteJob={handleDeleteJob}
                    />
                  </div>
                )}

                {(scoreFilter === 'all' || scoreFilter === 'saved') && (
                  <div className="aum-card">
                    <div className="aum-card-head">
                      <h4>
                        <BookOpen size={16} weight="duotone" />
                        收藏的编配版本（{unifiedScores.saved.length}）
                      </h4>
                    </div>
                    {unifiedScores.saved.length ? (
                      <div className="aum-list">
                        {unifiedScores.saved.map(item => (
                          <div key={item.key} className="aum-row">
                            <div className="aum-media-row">
                              <Thumb src={item.cover} FallbackIcon={BookOpen} />
                              <div className="aum-row-main">
                                <strong>{item.title}</strong>
                                <small>{[item.artist, item.instrument, item.meta].filter(Boolean).join(' · ')}</small>
                              </div>
                            </div>
                            <div className="admin-chip-row">
                              <button type="button" className="admin-btn compact" onClick={() => navigateAndClose(item.navHash)}>
                                <ArrowSquareOut size={13} />
                                查看曲谱
                              </button>
                              <button
                                type="button"
                                className="aum-icon-btn is-danger"
                                title="移除收藏编配"
                                onClick={() => handleRemoveSavedArrangement(item.rawId)}
                              >
                                <Trash size={14} />
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="aum-muted-note">暂无收藏的编配版本。</p>
                    )}
                  </div>
                )}

                {(scoreFilter === 'all' || scoreFilter === 'practiced') && (
                  <div className="aum-card">
                    <div className="aum-card-head">
                      <h4>
                        <Clock size={16} weight="duotone" />
                        最近练习乐谱（{unifiedScores.practiced.length}）
                      </h4>
                    </div>
                    {unifiedScores.practiced.length ? (
                      <div className="aum-list">
                        {unifiedScores.practiced.map(item => (
                          <div key={item.key} className="aum-row">
                            <div className="aum-media-row">
                              <Thumb src={item.cover} FallbackIcon={Clock} />
                              <div className="aum-row-main">
                                <strong>{item.title}</strong>
                                <small>{[item.artist, item.instrument, formatDateTime(item.time)].filter(Boolean).join(' · ')}</small>
                              </div>
                            </div>
                            <div className="admin-chip-row">
                              <button type="button" className="admin-btn compact" onClick={() => navigateAndClose(item.navHash)}>
                                <ArrowSquareOut size={13} />
                                打开乐谱
                              </button>
                              <button
                                type="button"
                                className="aum-icon-btn is-danger"
                                title="移除练习记录"
                                onClick={() => handleRemovePracticed(item.songId, item.versionId)}
                              >
                                <Trash size={14} />
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="aum-muted-note">暂无最近练习记录。</p>
                    )}
                  </div>
                )}
              </div>
            )}

            {section === 'recent' && (
              <div className="aum-stack">
                <div className="aum-card aum-preview-card">
                  <div className="aum-card-head">
                    <h4>
                      <Headphones size={16} weight="duotone" />
                      乐谱预览时长统计
                    </h4>
                    {(userActivity.recent.length > 0 || stats.total > 0) && (
                      <button type="button" className="admin-btn compact danger" onClick={handleClearRecentAndPreview}>
                        <Trash size={13} />
                        清空浏览与时长
                      </button>
                    )}
                  </div>

                  <div className="aum-preview-grid">
                    <div className="aum-preview-hero">
                      <span>总预览时长</span>
                      <strong>{formatDurationZh(stats.total)}</strong>
                      <div className="aum-preview-substats">
                        <span>
                          <Fire size={14} weight="duotone" />
                          连续 {stats.streak} 天
                        </span>
                        <span>
                          <MusicNotes size={14} />
                          已浏览 {userActivity.recent.length} 首
                        </span>
                        <span>
                          <Clock size={14} />
                          平均 {formatDurationZh(stats.count ? stats.average : 0)}
                        </span>
                      </div>
                    </div>

                    <div className="aum-preview-chart">
                      <div className="aum-preview-chart-head">
                        <span>近 7 天预览趋势</span>
                        <small>今日 {formatDurationZh(stats.week.at(-1)?.seconds || 0)}</small>
                      </div>
                      <div className="aum-week-bars" role="img" aria-label="近 7 天预览时长分布">
                        {stats.week.map((day, idx) => (
                          <div key={day.day} className={`aum-week-bar ${idx === 6 ? 'is-today' : ''}`} title={`${day.day}：${formatDurationZh(day.seconds)}`}>
                            <div className="aum-week-track">
                              <span style={{ height: `${day.seconds ? Math.max(10, (day.seconds / maxDaySeconds) * 100) : 0}%` }} />
                            </div>
                            <small>{WEEK_LABELS[day.weekday]}</small>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                </div>

                <div className="aum-card">
                  <div className="aum-card-head">
                    <h4>
                      <Eye size={16} weight="duotone" />
                      最近浏览的乐谱（{userActivity.recent.length}）
                    </h4>
                  </div>

                  {userActivity.recent.length ? (
                    <div className="aum-list">
                      {userActivity.recent.map(entry => {
                        const song = songMap.get(entry.songId);
                        const previewSec = stats.bySong[entry.songId] || 0;
                        return (
                          <div key={entry.songId} className="aum-row">
                            <div className="aum-media-row">
                              <Thumb src={song ? songCover(song) : ''} FallbackIcon={MusicNotes} />
                              <div className="aum-row-main">
                                <strong>{song?.title || entry.songId}</strong>
                                <small>
                                  {[song?.artist, `浏览于 ${formatDateTime(entry.viewedAt)}`].filter(Boolean).join(' · ')}
                                </small>
                              </div>
                            </div>
                            <div className="admin-chip-row">
                              <span className="admin-badge orange">
                                <Headphones size={12} />
                                预览 {formatDurationZh(previewSec)}
                              </span>
                              <button
                                type="button"
                                className="admin-btn compact"
                                onClick={() => navigateAndClose(`song?id=${encodeURIComponent(entry.songId)}`)}
                              >
                                <ArrowSquareOut size={13} />
                                查看乐谱
                              </button>
                              <button
                                type="button"
                                className="aum-icon-btn is-danger"
                                title="移除这条浏览记录"
                                onClick={() => handleRemoveRecent(entry.songId)}
                              >
                                <Trash size={14} />
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  ) : (
                    <div className="aum-empty">
                      <Eye size={26} />
                      <p>当前浏览器暂无该用户的最近浏览记录。</p>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}
