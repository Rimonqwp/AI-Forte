import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check, CheckCircle, Circle, CircleDashed, CircleNotch, Warning, X } from '@phosphor-icons/react';
import { useMotionPresence } from './Motion.jsx';
import { lockPageScroll, restoreOverlayFocus } from './overlay-lifecycle.js';
import { STATUS } from './score-versions.js';
import './score-versions.css';

const ICONS = {published: Check, unpublished: Circle, missing: CircleDashed, active: CircleNotch, failed: Warning};

// Icon and words, so the mark never rests on colour; the selected version is shown by its button, not by this.
export function VersionStatus({status}) {
  if (!status) return null;
  const Icon = ICONS[status];
  return <span className={`score-status is-${status}`}><Icon size={12} weight={status === 'published' ? 'bold' : 'regular'}
    className={status === 'active' ? 'wb-spin' : undefined} aria-hidden="true"/>{STATUS[status]}</span>;
}

// Beside the buttons and menus that pick a score: only what still has to be made.
export function MakingStatus({status}) {
  return ['missing', 'active', 'failed'].includes(status) ? <VersionStatus status={status}/> : null;
}

// After a publish: an invitation to review the others. Closing it changes nothing.
export function PublishedDialog({invite, onOpen, onClose, fallback}) {
  const open = !!invite;
  const presence = useMotionPresence(open);
  const last = useRef(invite);
  if (invite) last.current = invite;
  const shown = last.current;
  const [choosing, setChoosing] = useState(false);
  const dialog = useRef(null), opener = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    setChoosing(false);
    opener.current = document.activeElement;
    return lockPageScroll();
  }, [open]);
  useEffect(() => {
    const node = dialog.current;
    if (open && node && !node.open) node.showModal();
    if (open && node) requestAnimationFrame(() => node.querySelector('[data-autofocus]')?.focus());
  }, [open, presence.present, choosing]);
  // The publish button is gone once its version is out; the score takes the focus then.
  useEffect(() => {
    if (!presence.present && last.current) restoreOverlayFocus(opener.current?.isConnected && opener.current !== document.body ? opener.current : fallback?.current, null);
  }, [presence.present]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!presence.present || !shown) return null;
  return createPortal(<dialog ref={dialog} className="wb-edit-dialog score-invite" data-motion="dialog" data-motion-state={presence.phase} inert={!open || undefined}
    aria-labelledby="score-invite-title" onCancel={event => { event.preventDefault(); onClose(); }}
    onPointerDown={event => { if (event.target === event.currentTarget) onClose(); }}>
    <div className="wb-edit-frame">
      <header className="wb-edit-head">
        <span className="wb-edit-badge" aria-hidden="true"><CheckCircle size={22} weight="fill"/></span>
        <div><h2 id="score-invite-title">{shown.title}</h2>
          <p>{choosing ? '选一个版本试听，检查后再单独发布。' : `这首歌还有 ${shown.items.length} 个版本可以试听。愿意帮忙检查一下其他版本的谱面吗？`}</p></div>
        <button type="button" className="wb-edit-close" aria-label="关闭" onClick={onClose}><X size={18}/></button>
      </header>
      {choosing && <ul className="score-invite-list">{shown.items.map((item, index) =>
        <li key={item.version_id}><button type="button" {...(index === 0 && {'data-autofocus': ''})} onClick={() => { onClose(); onOpen(item.places[0]); }}>
          <span>{item.label}</span><VersionStatus status="unpublished"/></button></li>)}</ul>}
      <footer className="wb-edit-foot score-invite-foot">
        {!choosing && <button type="button" className="coral-button" data-autofocus="" onClick={() => setChoosing(true)}>选择版本继续审核</button>}
        <button type="button" className="outline-button" onClick={onClose}>稍后再说</button>
      </footer>
    </div>
  </dialog>, document.body);
}
