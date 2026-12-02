import React, { useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { Plus, ShieldCheck, Tag, UserCircle, Warning, X } from '@phosphor-icons/react';
import { batchUpdateAdminUsers, createAdminTag } from './admin-api.js';
import { COLORS, UserTagBadges } from './AdminUserTags.jsx';
import './admin-user-batch.css';

const userName = user => user.display_name || user.email || (user.is_anonymous ? '匿名访客' : user.uid);

function Segmented({ value, options, onChange, label, disabled }) {
  return (
    <div className="aub-seg" role="radiogroup" aria-label={label}>
      {options.map(([id, text, tone]) => (
        <button
          key={id}
          type="button"
          role="radio"
          aria-checked={value === id}
          disabled={disabled}
          className={`${value === id ? 'is-active' : ''} ${tone ? `is-${tone}` : ''}`}
          onClick={() => onChange(id)}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

export function AdminUserBatchDialog({ users, tags = [], onClose, onDone }) {
  const [catalog, setCatalog] = useState(tags);
  const [tagActions, setTagActions] = useState({});
  const [newName, setNewName] = useState('');
  const [newColor, setNewColor] = useState('purple');
  const [levelOn, setLevelOn] = useState(false);
  const [level, setLevel] = useState(() => {
    const counts = new Map();
    for (const u of users) counts.set(u.level ?? 6, (counts.get(u.level ?? 6) || 0) + 1);
    return [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? 6;
  });
  const [status, setStatus] = useState('keep');
  const [role, setRole] = useState('keep');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [failures, setFailures] = useState(null);

  useEffect(() => {
    const onKey = event => { if (event.key === 'Escape' && !busy) onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [busy, onClose]);

  const owned = useMemo(() => {
    const counts = new Map();
    for (const u of users) for (const t of u.custom_tags || []) counts.set(t.id, (counts.get(t.id) || 0) + 1);
    return counts;
  }, [users]);

  const add = Object.keys(tagActions).filter(id => tagActions[id] === 'add');
  const remove = Object.keys(tagActions).filter(id => tagActions[id] === 'remove');
  const levelValue = Math.round(Number(level));
  const levelValid = Number.isFinite(levelValue) && levelValue >= 1 && levelValue <= 99;
  const changes = [
    add.length && `添加 ${add.length} 个标签`,
    remove.length && `移除 ${remove.length} 个标签`,
    levelOn && levelValid && `等级设为 Lv.${levelValue}`,
    status === 'enable' && '启用账号',
    status === 'disable' && '禁用账号',
    role === 'grant' && '设为管理员',
    role === 'revoke' && '取消管理员',
  ].filter(Boolean);
  const anonymous = users.filter(u => u.is_anonymous).length;

  const setTag = (id, action) => setTagActions(current => {
    const next = { ...current };
    if (action === 'keep') delete next[id];
    else next[id] = action;
    return next;
  });

  const createTag = async event => {
    event.preventDefault();
    if (!newName.trim() || busy) return;
    setBusy(true);
    setError('');
    try {
      const tag = await createAdminTag({ name: newName.trim(), color: newColor });
      setCatalog(items => [...items, tag]);
      setTag(tag.id, 'add');
      setNewName('');
    } catch (err) {
      setError(err.message || '创建标签失败，请重试。');
    } finally {
      setBusy(false);
    }
  };

  const apply = async () => {
    if (!changes.length || busy || (levelOn && !levelValid)) return;
    setBusy(true);
    setError('');
    try {
      const body = { uids: users.map(u => u.uid), add_tag_ids: add, remove_tag_ids: remove };
      if (levelOn) body.level = levelValue;
      if (status !== 'keep') body.disabled = status === 'disable';
      if (role !== 'keep') body.admin = role === 'grant';
      const result = await batchUpdateAdminUsers(body);
      onDone?.(result);
      if (result.failed?.length) setFailures({ ...result, tagsChanged: add.length + remove.length > 0 });
      else onClose();
    } catch (err) {
      setError(err.message || '批量修改失败，请重试。');
    } finally {
      setBusy(false);
    }
  };

  const byUid = new Map(users.map(u => [u.uid, u]));

  return createPortal(
    <div className="admin-modal-backdrop" role="presentation" onPointerDown={event => { if (event.target === event.currentTarget && !busy) onClose(); }}>
      <div className="admin-user-modal aub" role="dialog" aria-modal="true" aria-labelledby="aub-title" aria-busy={busy}>
        <header className="admin-user-modal-head">
          <div>
            <h2 id="aub-title">批量编辑 {users.length} 位用户</h2>
            <div className="aub-people">
              {users.slice(0, 6).map(u => (
                <span key={u.uid} className="aub-person" title={u.email || u.uid}>
                  {u.photo_url ? <img src={u.photo_url} alt="" /> : <UserCircle size={16} weight="duotone" />}
                  {userName(u)}
                </span>
              ))}
              {users.length > 6 && <span className="aub-person is-more">另 {users.length - 6} 位</span>}
            </div>
          </div>
          <button type="button" className="admin-modal-close" aria-label="关闭批量编辑" disabled={busy} onClick={onClose}>
            <X size={16} />
          </button>
        </header>

        {failures ? (
          <div className="admin-user-modal-body">
            <div className="aub-result">
              <strong>已更新 {failures.updated} 位用户，{failures.failed.length} 位未能修改账号设置</strong>
              <p>{failures.tagsChanged ? '标签修改已全部生效；' : ''}下列用户的等级、账号状态或管理员权限保持原样：</p>
              <ul>
                {failures.failed.map(item => (
                  <li key={item.uid}>
                    <b>{byUid.get(item.uid) ? userName(byUid.get(item.uid)) : item.uid}</b>
                    <span>{item.error}</span>
                  </li>
                ))}
              </ul>
            </div>
            <div className="aub-foot">
              <span className="aub-summary" />
              <button type="button" className="admin-btn primary" onClick={onClose}>完成</button>
            </div>
          </div>
        ) : (
          <div className="admin-user-modal-body">
            <section className="aub-section">
              <h3><Tag size={16} weight="duotone" />自定义标签</h3>
              <p className="aub-help">为每个标签选择“添加”或“移除”，其余保持各自原样。右侧数字表示已选用户中已有该标签的人数。</p>
              {catalog.length ? (
                <ul className="aub-tags">
                  {catalog.map(t => (
                    <li key={t.id} className={tagActions[t.id] ? `is-${tagActions[t.id]}` : ''}>
                      <UserTagBadges tags={[t]} />
                      <span className="aub-owned">{owned.get(t.id) || 0} / {users.length} 已有</span>
                      <Segmented
                        label={`标签 ${t.name}`}
                        value={tagActions[t.id] || 'keep'}
                        disabled={busy}
                        onChange={action => setTag(t.id, action)}
                        options={[['keep', '不变'], ['add', '添加', 'add'], ['remove', '移除', 'remove']]}
                      />
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="aub-help">还没有自定义标签，可在下方新建。</p>
              )}
              <form className="aub-new-tag" onSubmit={createTag}>
                <input type="text" maxLength={24} value={newName} disabled={busy} placeholder="新建标签名称" aria-label="新建标签名称" onChange={e => setNewName(e.target.value)} />
                <fieldset className="aub-colors" disabled={busy} aria-label="标签颜色">
                  {COLORS.map(([value, label]) => (
                    <label key={value} title={label}>
                      <input type="radio" name="aub-tag-color" value={value} checked={newColor === value} onChange={() => setNewColor(value)} aria-label={label} />
                      <span className={`admin-badge ${value}`} aria-hidden="true">{newColor === value ? '✓' : ''}</span>
                    </label>
                  ))}
                </fieldset>
                <button type="submit" className="admin-btn compact" disabled={busy || !newName.trim()}>
                  <Plus size={13} />
                  新建并添加
                </button>
              </form>
            </section>

            <section className="aub-section aub-grid">
              <div>
                <h3>用户等级</h3>
                <div className="aub-level">
                  <label className="aub-check">
                    <input type="checkbox" checked={levelOn} disabled={busy} onChange={e => setLevelOn(e.target.checked)} />
                    统一设为
                  </label>
                  <input type="number" min={1} max={99} value={level} disabled={busy || !levelOn} aria-label="等级" onChange={e => setLevel(e.target.value)} />
                </div>
                {levelOn && !levelValid && <p className="aub-error">等级必须是 1 到 99 之间的整数。</p>}
              </div>
              <div>
                <h3>账号状态</h3>
                <Segmented label="账号状态" value={status} disabled={busy} onChange={setStatus}
                  options={[['keep', '不变'], ['enable', '启用', 'add'], ['disable', '禁用', 'remove']]} />
              </div>
              <div>
                <h3><ShieldCheck size={15} weight="duotone" />管理员权限</h3>
                <Segmented label="管理员权限" value={role} disabled={busy} onChange={setRole}
                  options={[['keep', '不变'], ['grant', '设为管理员', 'add'], ['revoke', '取消', 'remove']]} />
              </div>
            </section>

            {(status === 'disable' || role !== 'keep') && (
              <p className="aub-warn">
                <Warning size={15} weight="fill" />
                {[
                  status === 'disable' && '被禁用的用户将无法登录。',
                  role === 'grant' && '管理员可以进入本控制台并修改所有用户。',
                  role === 'grant' && anonymous > 0 && '匿名访客不能设为管理员，会被跳过。',
                  role === 'revoke' && '取消后对方将无法再进入本控制台。',
                  (status === 'disable' || role === 'revoke') && '主管理员和你自己的账号会被跳过。',
                ].filter(Boolean).join('')}
              </p>
            )}

            {error && <p className="aub-error" role="alert">{error}</p>}

            <div className="aub-foot">
              <span className="aub-summary">{changes.length ? changes.join(' · ') : '尚未选择要修改的内容'}</span>
              <button type="button" className="admin-btn" disabled={busy} onClick={onClose}>取消</button>
              <button type="button" className="admin-btn primary" disabled={busy || !changes.length || (levelOn && !levelValid)} onClick={apply}>
                {busy ? '正在应用…' : `应用到 ${users.length} 位用户`}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>,
    document.body,
  );
}
