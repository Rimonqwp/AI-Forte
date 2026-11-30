import React, { useEffect, useRef, useState } from 'react';
import { PencilSimple, Tag, Trash, X } from '@phosphor-icons/react';
import { assignAdminUserTags, createAdminTag, deleteAdminTag, updateAdminTag } from './admin-api.js';
import './admin-user-tags.css';

export const COLORS = [
  ['purple', '紫色'], ['coral', '珊瑚色'], ['sage', '绿色'],
  ['teal', '青色'], ['sand', '米色'], ['orange', '橙色'],
];

export function UserTagBadges({ tags = [] }) {
  return tags.map(tag => <span key={tag.id} className={`admin-badge admin-custom-tag ${tag.color}`} title={tag.name}>{tag.name}</span>);
}

export function AdminUserTags({ user, tags = [], onChanged }) {
  const [catalog, setCatalog] = useState(tags);
  const [selected, setSelected] = useState(() => (user.custom_tags || []).map(tag => tag.id));
  const [name, setName] = useState('');
  const [color, setColor] = useState('purple');
  const [editing, setEditing] = useState(null);
  const [deleting, setDeleting] = useState(null);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const inFlight = useRef(false);
  const nameInput = useRef(null);
  const selectionKey = JSON.stringify((user.custom_tags || []).map(tag => tag.id));

  useEffect(() => { if (!inFlight.current) setCatalog(tags); }, [tags]);
  useEffect(() => { if (!inFlight.current) setSelected(JSON.parse(selectionKey)); }, [selectionKey]);

  const perform = async (action, message) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setFeedback(null);
    try {
      await action();
      setFeedback({ text: message });
      await onChanged?.();
    } catch (error) {
      setFeedback({ error: true, text: error.message || '标签操作失败，请重试。' });
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };

  const resetEditor = () => { setEditing(null); setName(''); setColor('purple'); };
  const save = event => {
    event.preventDefault();
    if (!name.trim()) return;
    void perform(async () => {
      const body = { name: name.trim(), color };
      const result = editing ? await updateAdminTag(editing, body) : await createAdminTag(body);
      setCatalog(items => editing ? items.map(tag => tag.id === editing ? result : tag) : [...items, result]);
      resetEditor();
    }, editing ? '标签已更新，所有已分配用户同步生效。' : '标签已创建，可勾选分配给用户。');
  };

  const toggle = id => {
    const next = selected.includes(id) ? selected.filter(item => item !== id) : [...selected, id];
    void perform(async () => {
      setSelected(next);
      try {
        const result = await assignAdminUserTags(user.uid, next);
        setSelected(result.custom_tags.map(tag => tag.id));
      } catch (error) {
        setSelected(selected);
        throw error;
      }
    }, '用户标签已保存。');
  };

  const remove = tag => void perform(async () => {
    await deleteAdminTag(tag.id);
    setCatalog(items => items.filter(item => item.id !== tag.id));
    setSelected(items => items.filter(id => id !== tag.id));
    setDeleting(null);
    if (editing === tag.id) resetEditor();
  }, '标签已删除，并从所有用户移除。');

  return <section className="aum-card aum-tags" aria-labelledby="admin-user-tags-title" aria-busy={busy}>
    <div className="aum-card-head">
      <h4 id="admin-user-tags-title"><Tag size={16} weight="duotone" />自定义标签</h4>
      <span className="admin-badge sand">已分配 {selected.length} / 20</span>
    </div>
    <p className="aum-tags-help">勾选标签分配给当前用户，取消勾选即可移除。</p>
    {catalog.length ? <div className="aum-tag-list">
      {catalog.map(tag => <div className="aum-tag-row" key={tag.id}>
        <label className="aum-tag-choice">
          <input type="checkbox" checked={selected.includes(tag.id)} disabled={busy || (!selected.includes(tag.id) && selected.length >= 20)}
            onChange={() => toggle(tag.id)} aria-label={`分配标签 ${tag.name}`} />
          <UserTagBadges tags={[tag]} />
        </label>
        <div className="aum-tag-actions">
          <button type="button" className="aum-icon-btn" disabled={busy} aria-label={`编辑标签 ${tag.name}`} title="编辑标签"
            onClick={() => { setEditing(tag.id); setName(tag.name); setColor(tag.color); setFeedback(null); nameInput.current?.focus(); }}><PencilSimple size={14} /></button>
          <button type="button" className="aum-icon-btn" disabled={busy} aria-label={`删除标签 ${tag.name}`} title="删除标签" onClick={() => setDeleting(tag)}><Trash size={14} /></button>
        </div>
        {deleting?.id === tag.id && <div className="aum-tag-delete" role="group" aria-label="确认删除标签">
          <p>删除“{tag.name}”后，将从所有用户移除。</p>
          <button type="button" className="admin-btn compact" disabled={busy} onClick={() => setDeleting(null)}>取消删除</button>
          <button type="button" className="admin-btn compact danger" disabled={busy} onClick={() => remove(tag)}>确认删除标签</button>
        </div>}
      </div>)}
    </div> : <p className="aum-tags-help">还没有自定义标签，创建后即可分配给用户。</p>}

    <form className="aum-tag-editor" onSubmit={save}>
      <label className="aum-field"><span>{editing ? '编辑标签名称' : '新标签名称'}</span>
        <input ref={nameInput} type="text" required maxLength={24} value={name} disabled={busy} onChange={event => setName(event.target.value)} placeholder="输入标签名称" />
      </label>
      <fieldset className="aum-tag-colors" disabled={busy}>
        <legend>标签颜色</legend>
        {COLORS.map(([value, label]) => <label key={value} title={label}>
          <input type="radio" name={`admin-tag-color-${user.uid}`} value={value} checked={color === value} onChange={() => setColor(value)} aria-label={label} />
          <span className={`admin-badge ${value}`} aria-hidden="true">{color === value ? '✓' : ''}</span>
        </label>)}
      </fieldset>
      <div className="aum-tag-editor-actions">
        <button className="admin-btn primary compact" type="submit" disabled={busy || !name.trim()}>{busy ? '保存中…' : editing ? '保存标签' : '创建标签'}</button>
        {editing && <button className="admin-btn compact" type="button" disabled={busy} onClick={resetEditor}><X size={13} />取消编辑</button>}
      </div>
    </form>
    {feedback && <p className={`aum-tag-feedback ${feedback.error ? 'is-error' : ''}`} role={feedback.error ? 'alert' : 'status'}>{feedback.text}</p>}
  </section>;
}
