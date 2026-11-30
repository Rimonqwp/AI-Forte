import React, { useMemo, useState } from 'react';
import {
  ArrowSquareOut,
  BookOpen,
  CaretDown,
  Copy,
  FileAudio,
  Guitar,
  House,
  MagnifyingGlass,
  MusicNotes,
  PianoKeys,
  SealCheck,
  Stack,
  UserCircle,
} from '@phosphor-icons/react';
import { songCover, remoteCoverFallback } from './song-cover.js';
import { videoCover } from './workbench-api.js';
import './admin-catalog.css';

const SORTS = [
  { id: 'position', label: '曲库顺序' },
  { id: 'versions', label: '编配版本最多' },
  { id: 'level', label: '难度从低到高' },
  { id: 'date', label: '发行时间最新' },
];

const number = n => (n === null || n === undefined ? '—' : Number(n).toLocaleString('zh-CN'));

function bytes(n) {
  if (!n) return '0 B';
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(2)} MB`;
}

function duration(seconds) {
  if (seconds === null || seconds === undefined || Number.isNaN(Number(seconds))) return '—';
  const total = Math.round(Number(seconds));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`;
}

function day(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleDateString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit' });
}

function UkuleleIcon({ size = 14 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M16.2 7.8 19.6 4.4" />
      <path d="M18.6 3.4 20.6 5.4" />
      <circle cx="9.6" cy="14.4" r="4.3" />
      <circle cx="13.2" cy="10.8" r="2.8" />
      <circle cx="10.2" cy="13.8" r="1.2" />
      <path d="m7.7 16.3 1.4 1.4" />
    </svg>
  );
}

function InstrumentIcon({ name, size = 14 }) {
  if (name === '钢琴') return <PianoKeys size={size} weight="duotone" aria-hidden />;
  if (name === '吉他') return <Guitar size={size} weight="duotone" aria-hidden />;
  if (name === '尤克里里') return <UkuleleIcon size={size} />;
  return <MusicNotes size={size} weight="duotone" aria-hidden />;
}

function instrumentTone(name) {
  if (name === '吉他') return 'is-guitar';
  if (name === '钢琴') return 'is-piano';
  if (name === '尤克里里') return 'is-ukulele';
  return '';
}

function Level({ value }) {
  const level = Math.max(0, Math.min(5, Number(value) || 0));
  return (
    <span className="acp-level" title={`难度 ${level} 星`} aria-label={`难度 ${level} 星`}>
      {[1, 2, 3, 4, 5].map(i => <i key={i} className={i <= level ? 'is-on' : ''} />)}
    </span>
  );
}

function Cover({ src, Icon = MusicNotes }) {
  const [broken, setBroken] = useState(false);
  return (
    <span className="acp-cover">
      {src && !broken ? (
        <img src={src} alt="" loading="lazy" onError={event => { if (!remoteCoverFallback(event)) setBroken(true); }} />
      ) : (
        <Icon size={20} weight="duotone" />
      )}
    </span>
  );
}

function VersionList({ versions }) {
  if (!versions.length) return <p className="acp-versions-empty">这首歌还没有编配版本。</p>;
  return (
    <ul className="acp-versions">
      {versions.map(v => (
        <li key={`${v.song_id}:${v.id}`}>
          <div className="acp-version-main">
            <strong>{v.subtitle || v.id}</strong>
            <span className="acp-mono">{v.id}</span>
          </div>
          <div className="acp-version-tags">
            <span className="admin-badge orange">
              <InstrumentIcon name={v.instrument} size={13} />
              {v.instrument}
            </span>
            {v.type && <span className="admin-badge sand">{v.type}</span>}
            {v.key && <span className="admin-badge teal">{v.key} 调</span>}
            {v.badge && <span className="admin-badge coral">{v.badge}</span>}
          </div>
          <Level value={v.level} />
          <span className="acp-version-author">
            <UserCircle size={14} />
            {v.author || '—'}
            {v.certified && <SealCheck size={14} weight="fill" className="acp-certified" aria-label="认证编配者" />}
          </span>
          <span className="acp-version-date">{day(v.created_at)}</span>
        </li>
      ))}
    </ul>
  );
}

function SongRow({ song, versions, open, onToggle, onOpenSong }) {
  const instruments = useMemo(() => {
    const counts = new Map();
    for (const v of versions) counts.set(v.instrument, (counts.get(v.instrument) || 0) + 1);
    return [...counts.entries()].sort((a, b) => b[1] - a[1]);
  }, [versions]);
  const displayInstruments = instruments.length ? instruments : (song.instrument ? [[song.instrument, 0]] : []);
  const source = song.source;
  return (
    <li className={`acp-song${open ? ' is-open' : ''}`}>
      <div className="acp-song-row">
        <button type="button" className="acp-song-toggle" aria-expanded={open} onClick={onToggle}>
          <Cover src={songCover(song)} />
          <span className="acp-song-title">
            <strong>
              {song.title}
              {song.home && (
                <span className="acp-home" title="首页推荐">
                  <House size={11} weight="fill" />
                  首页
                </span>
              )}
            </strong>
            <small>{song.artist}</small>
          </span>
          <span className="acp-cell acp-cell-instrument">
            <span className="acp-instrument-icons" aria-label={`乐器：${displayInstruments.map(([name]) => name).join('、') || '未分类'}`}>
              {displayInstruments.map(([name, count]) => (
                <span
                  key={name}
                  className={`acp-instrument-icon ${instrumentTone(name)}`.trim()}
                  title={count ? `${name}（${count} 个版本）` : name}
                  aria-label={name}
                >
                  <InstrumentIcon name={name} size={14} />
                </span>
              ))}
            </span>
            <Level value={song.level} />
          </span>
          <span className="acp-cell acp-cell-key">
            <b>{song.key || '—'}</b>
            <small>{song.bpm ? `${song.bpm} BPM` : '—'}</small>
          </span>
          <span className="acp-cell acp-cell-style">
            <b>{song.style || '—'}</b>
            <small>{song.language || '—'}</small>
          </span>
          <span className="acp-cell acp-cell-versions">
            <b>{number(song.version_count ?? versions.length)} 个版本</b>
            <small>{instruments.map(([name, n]) => `${name} ${n}`).join(' · ') || '—'}</small>
          </span>
          <span className="acp-cell acp-cell-source">
            {source ? (
              <>
                <b>{source.published_by_name || '用户发布'}</b>
                <small>{source.platform || '制作任务'}</small>
              </>
            ) : (
              <>
                <b>官方曲库</b>
                <small>{song.date ? `发行 ${song.date.slice(0, 4)}` : '—'}</small>
              </>
            )}
          </span>
          <CaretDown size={14} className="acp-caret" aria-hidden />
        </button>
        <button type="button" className="admin-btn compact acp-open" onClick={() => onOpenSong(song.id)}>
          <ArrowSquareOut size={13} />
          查看曲谱
        </button>
      </div>
      {open && (
        <div className="acp-song-detail">
          <div className="acp-song-meta">
            <span>歌曲 ID <code className="acp-mono">{song.id}</code></span>
            {(song.tags || []).length > 0 && (
              <span className="acp-tags">{song.tags.map(tag => <em key={tag}>#{tag}</em>)}</span>
            )}
          </div>
          <VersionList versions={versions} />
        </div>
      )}
    </li>
  );
}

function UploadList({ uploads, jobs, onCopy }) {
  const usage = useMemo(() => {
    const map = new Map();
    for (const job of jobs) {
      const id = job.video?.upload_id;
      if (!id) continue;
      const entry = map.get(id) || { count: 0, owners: new Set() };
      entry.count += 1;
      if (job.owner_name) entry.owners.add(job.owner_name);
      map.set(id, entry);
    }
    return map;
  }, [jobs]);

  if (!uploads.length) {
    return (
      <div className="acp-empty">
        <FileAudio size={30} weight="duotone" />
        <strong>还没有上传的音频</strong>
        <p>用户在 AI 识谱工作台上传的歌曲文件会保存在本机，并显示在这里。</p>
      </div>
    );
  }
  return (
    <ul className="acp-uploads">
      {uploads.map(up => {
        const used = usage.get(up.upload_id);
        return (
          <li key={up.upload_id}>
            <Cover src={videoCover({ source: 'upload', upload_id: up.upload_id, has_cover: up.has_cover })} Icon={FileAudio} />
            <div className="acp-upload-main">
              <strong>{up.title}</strong>
              <small>{[up.artist, up.filename].filter(Boolean).join(' · ')}</small>
            </div>
            <span className="acp-cell">
              <b>{duration(up.duration)}</b>
              <small>{bytes(up.size_bytes)}</small>
            </span>
            <span className="acp-cell">
              <b>{used ? `${used.count} 项制作任务` : '未用于制作'}</b>
              <small>{used?.owners.size ? [...used.owners].join('、') : '—'}</small>
            </span>
            <span className="acp-cell">
              <b>{day(up.created_at)}</b>
              <small>上传时间</small>
            </span>
            <button type="button" className="acp-copy" title="复制上传 ID" onClick={() => onCopy(up.upload_id)}>
              <span className="acp-mono">{up.upload_id}</span>
              <Copy size={13} />
            </button>
          </li>
        );
      })}
    </ul>
  );
}

export function AdminCatalogPanel({ songs = [], versions = [], versionsCount, uploads = [], jobs = [], onOpenSong, onCopy }) {
  const [view, setView] = useState('songs');
  const [search, setSearch] = useState('');
  const [instrument, setInstrument] = useState('all');
  const [source, setSource] = useState('all');
  const [homeOnly, setHomeOnly] = useState(false);
  const [sort, setSort] = useState('position');
  const [openId, setOpenId] = useState(null);

  const versionsBySong = useMemo(() => {
    const map = new Map();
    for (const v of versions) {
      if (!map.has(v.song_id)) map.set(v.song_id, []);
      map.get(v.song_id).push(v);
    }
    for (const list of map.values()) list.sort((a, b) => (a.level || 0) - (b.level || 0));
    return map;
  }, [versions]);

  const instrumentCounts = useMemo(() => {
    const counts = new Map();
    for (const song of songs) {
      const songInstruments = new Set();
      for (const v of versionsBySong.get(song.id) || []) {
        if (v.instrument) songInstruments.add(v.instrument);
      }
      if (song.instrument) songInstruments.add(song.instrument);
      for (const name of songInstruments) {
        counts.set(name, (counts.get(name) || 0) + 1);
      }
    }
    return [...counts.entries()].sort((a, b) => b[1] - a[1]);
  }, [songs, versionsBySong]);

  const stats = useMemo(() => ({
    home: songs.filter(s => s.home).length,
    published: songs.filter(s => s.source).length,
    uploadBytes: uploads.reduce((sum, up) => sum + (up.size_bytes || 0), 0),
  }), [songs, uploads]);

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = songs.filter(song => {
      if (homeOnly && !song.home) return false;
      if (source === 'official' && song.source) return false;
      if (source === 'user' && !song.source) return false;
      if (instrument !== 'all' && song.instrument !== instrument && !(versionsBySong.get(song.id) || []).some(v => v.instrument === instrument)) return false;
      if (!q) return true;
      const extra = (versionsBySong.get(song.id) || []).map(v => `${v.subtitle} ${v.author}`).join(' ');
      return `${song.id} ${song.title} ${song.artist} ${song.instrument} ${song.key} ${song.style} ${(song.tags || []).join(' ')} ${song.source?.published_by_name || ''} ${extra}`
        .toLowerCase()
        .includes(q);
    });
    const versionTotal = s => s.version_count ?? (versionsBySong.get(s.id) || []).length;
    if (sort === 'versions') list.sort((a, b) => versionTotal(b) - versionTotal(a));
    else if (sort === 'level') list.sort((a, b) => (a.level || 0) - (b.level || 0));
    else if (sort === 'date') list.sort((a, b) => String(b.date || '').localeCompare(String(a.date || '')));
    return list;
  }, [songs, versionsBySong, search, instrument, source, homeOnly, sort]);

  const filtered = search.trim() || instrument !== 'all' || source !== 'all' || homeOnly;
  const reset = () => { setSearch(''); setInstrument('all'); setSource('all'); setHomeOnly(false); };

  return (
    <section className="admin-panel acp">
      <div className="acp-stats">
        <div><span>曲库歌曲</span><strong>{number(songs.length)}</strong></div>
        <div><span>编配版本</span><strong>{number(versionsCount ?? versions.length)}</strong></div>
        <div><span>首页推荐</span><strong>{number(stats.home)}</strong></div>
        <div><span>用户发布</span><strong>{number(stats.published)}</strong></div>
        <div><span>上传音频</span><strong>{number(uploads.length)}</strong><small>{bytes(stats.uploadBytes)}</small></div>
      </div>

      <div className="acp-head">
        <div className="acp-tabs" role="tablist" aria-label="曲库视图">
          <button type="button" role="tab" aria-selected={view === 'songs'} className={view === 'songs' ? 'is-active' : ''} onClick={() => setView('songs')}>
            <BookOpen size={15} weight="duotone" />
            曲库歌曲
            <em>{number(songs.length)}</em>
          </button>
          <button type="button" role="tab" aria-selected={view === 'uploads'} className={view === 'uploads' ? 'is-active' : ''} onClick={() => setView('uploads')}>
            <FileAudio size={15} weight="duotone" />
            上传音频
            <em>{number(uploads.length)}</em>
          </button>
        </div>
        {view === 'songs' && (
          <label className="admin-search acp-search">
            <MagnifyingGlass size={16} />
            <input type="search" placeholder="歌名、歌手、标签、编配者或歌曲 ID" value={search} onChange={e => setSearch(e.target.value)} />
          </label>
        )}
      </div>

      {view === 'songs' ? (
        <>
          <div className="acp-filters">
            <div className="admin-filter-group" role="group" aria-label="按乐器筛选">
              <button type="button" className={`admin-pill${instrument === 'all' ? ' is-active' : ''}`} onClick={() => setInstrument('all')}>
                全部乐器
              </button>
              {instrumentCounts.map(([name, count]) => (
                <button key={name} type="button" className={`admin-pill${instrument === name ? ' is-active' : ''}`} onClick={() => setInstrument(name)}>
                  <InstrumentIcon name={name} size={13} />
                  {name}
                  <span className="acp-pill-count">{count}</span>
                </button>
              ))}
            </div>
            <span className="acp-divider" />
            <div className="admin-filter-group" role="group" aria-label="按来源筛选">
              {[['all', '全部来源'], ['official', '官方曲库'], ['user', '用户发布']].map(([id, label]) => (
                <button key={id} type="button" className={`admin-pill${source === id ? ' is-active' : ''}`} onClick={() => setSource(id)}>
                  {label}
                </button>
              ))}
              <button type="button" className={`admin-pill${homeOnly ? ' is-active' : ''}`} aria-pressed={homeOnly} onClick={() => setHomeOnly(v => !v)}>
                <House size={13} weight={homeOnly ? 'fill' : 'regular'} />
                首页推荐
              </button>
            </div>
            <label className="acp-sort">
              <Stack size={14} />
              <select value={sort} onChange={e => setSort(e.target.value)} aria-label="排序方式">
                {SORTS.map(s => <option key={s.id} value={s.id}>{s.label}</option>)}
              </select>
            </label>
          </div>

          <div className="acp-list-head" aria-hidden>
            <span>歌曲</span>
            <span>乐器 / 难度</span>
            <span>调性 / 速度</span>
            <span>风格 / 语言</span>
            <span>编配版本</span>
            <span>来源</span>
          </div>

          {visible.length ? (
            <ul className="acp-songs">
              {visible.map(song => (
                <SongRow
                  key={song.id}
                  song={song}
                  versions={versionsBySong.get(song.id) || []}
                  open={openId === song.id}
                  onToggle={() => setOpenId(id => (id === song.id ? null : song.id))}
                  onOpenSong={onOpenSong}
                />
              ))}
            </ul>
          ) : (
            <div className="acp-empty">
              <MagnifyingGlass size={28} weight="duotone" />
              <strong>没有符合条件的歌曲</strong>
              {filtered && <button type="button" className="admin-btn compact" onClick={reset}>清除筛选</button>}
            </div>
          )}
          {filtered && visible.length > 0 && (
            <p className="acp-foot">
              显示 {number(visible.length)} / {number(songs.length)} 首
              <button type="button" onClick={reset}>清除筛选</button>
            </p>
          )}
        </>
      ) : (
        <UploadList uploads={uploads} jobs={jobs} onCopy={onCopy} />
      )}
    </section>
  );
}
