import React, {useEffect, useRef, useState} from 'react';
import {ArrowArcLeft, ArrowArcRight, CaretLeft, CaretRight, CheckCircle, CircleNotch, Plus, SpeakerHigh, Trash, Warning} from '@phosphor-icons/react';
import {CustomSelect} from './CustomSelect.jsx';
import {HARMONIC_FRETS, editCount} from './tab-edits.js';
import {soundingPitch} from './tab-guitar.js';

const STRING_NAMES = ['e', 'B', 'G', 'D', 'A', 'E'];
const NAMES = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B'];
export const pitchName = pitch => `${NAMES[pitch % 12]}${Math.floor(pitch / 12) - 1}`;
const LENGTHS = [[1, '十六分'], [2, '八分'], [3, '附点八分'], [4, '四分'], [6, '附点四分'], [8, '二分'], [12, '附点二分'], [16, '全音符']];
const ROLES = [['melody', '旋律'], ['bass', '低音'], ['fill', '内声部'], ['ornament', '装饰音']];
const TECHS = [['', '无'], ['hammer', '击弦 h'], ['pull', '勾弦 p'], ['slide', '滑弦 / \\'], ['harmonic', '泛音 <>']];

export const editorKey = selection => !selection ? 'none' : selection.key || `slot:${selection.slot.step}:${selection.slot.string}`;

export const positionLabel = step => {
  const bar = Math.floor(step / 16) + 1, beat = Math.floor(step % 16 / 4) + 1, sixteenth = step % 4;
  return `第 ${bar} 小节 · 第 ${beat} 拍${sixteenth ? ` 后 ${sixteenth}/4` : ''}`;
};

function SaveState({editor}) {
  if (editor.status === 'loading') return <span className="tab-edit-save" role="status"><CircleNotch size={14} className="tab-spin"/>正在读取修改…</span>;
  if (editor.status === 'load-error') return <span className="tab-edit-save is-error" role="alert"><Warning size={14}/>{editor.error || '读取修改失败'}</span>;
  if (editor.status === 'saving') return <span className="tab-edit-save" role="status"><CircleNotch size={14} className="tab-spin"/>保存中…</span>;
  if (editor.status === 'save-error') return <span className="tab-edit-save is-error" role="alert"><Warning size={14}/>保存失败：{editor.error}
    <button type="button" onClick={editor.retry}>重试</button></span>;
  return <span className="tab-edit-save" role="status"><CheckCircle size={14} weight="fill"/>已自动保存</span>;
}

// The correction panel above the tab: the selected note's string, fret, position, length, voice and technique.
export function TabEditor({editor, tab, selection, note, onPlace, onDraft, onDelete, onMove, onAudition, onDone, onClear}) {
  const count = editCount(editor.edits);
  const fretInput = useRef(null);
  // The panel is mounted once per selection (see editorKey), so the fret field starts from the selected note.
  const [fretText, setFretText] = useState(note ? String(note.fret) : '');
  const slot = selection?.slot;
  const current = note || (slot && {steps: 2, role: slot.string >= 5 ? 'bass' : 'melody', tech: null, vibrato: false, ...slot, fret: null});
  useEffect(() => { if (note) setFretText(String(note.fret)); }, [note?.fret]);
  useEffect(() => {
    if (!selection?.focus) return undefined;
    const frame = requestAnimationFrame(() => fretInput.current?.focus({preventScroll: true}));
    return () => cancelAnimationFrame(frame);
  }, []);

  const change = values => {
    if (!current) return;
    if (!note && values.fret == null) return;
    onPlace({...current, ...values});
  };
  const typeFret = text => {
    const clean = text.replace(/\D/g, '').slice(0, 2);
    setFretText(clean);
    const fret = Number(clean);
    if (clean !== '' && fret <= 24 && note) change({fret});
  };
  const add = () => {
    const fret = Number(fretText);
    if (fretText === '' || fret > 24) { fretInput.current?.focus(); return; }
    onPlace({...current, fret});
  };
  const pitch = current && Number.isFinite(current.fret ?? Number(fretText)) && (note || fretText !== '')
    ? soundingPitch({...current, fret: note ? current.fret : Number(fretText)}, tab.capo) : null;
  const disabled = !editor.ready;

  return <div className="tab-editor" role="region" aria-label="编辑谱面">
    <div className="tab-editor-head">
      <strong>编辑谱面</strong>
      <SaveState editor={editor}/>
      <span className="tab-edit-count">{count ? `已人工修改 ${count} 处` : '还没有修改'}</span>
      <span className="tab-editor-actions">
        <button type="button" className="tab-tool" onClick={editor.undo} disabled={!editor.canUndo} aria-label="撤销" title="撤销（⌘/Ctrl + Z）"><ArrowArcLeft size={15}/></button>
        <button type="button" className="tab-tool" onClick={editor.redo} disabled={!editor.canRedo} aria-label="重做" title="重做（⌘/Ctrl + Shift + Z）"><ArrowArcRight size={15}/></button>
        <button type="button" className="outline-button tab-editor-reset" disabled={disabled || !count}
          onClick={() => { if (window.confirm(`撤回全部 ${count} 处人工修改，恢复自动生成的谱面？之后仍可用撤销找回。`)) editor.change({remove: [], add: []}); }}>全部还原</button>
        <button type="button" className="coral-button tab-editor-done" onClick={onDone}>完成编辑</button>
      </span>
    </div>
    {!current ? <p className="tab-editor-hint">点击谱上的音符修改错音，点击空着的弦位补上漏音。选中后可直接按数字键输入品位，<kbd>Delete</kbd> 删除，方向键移动，<kbd>Esc</kbd> 取消选中。修改只作用于当前加花版本，会用于试听、统计和发布；下载文件仍是自动生成的原稿。</p>
      : <div className="tab-editor-fields">
        <div className="tab-editor-field tab-editor-position">
          <span>位置</span>
          <div className="tab-editor-stepper">
            <button type="button" onClick={() => onMove(-1)} aria-label="提前一个十六分音符" disabled={disabled || current.step <= 0}><CaretLeft size={13}/></button>
            <output>{positionLabel(current.step)}</output>
            <button type="button" onClick={() => onMove(1)} aria-label="推后一个十六分音符" disabled={disabled || current.step >= tab.bars * 16 - 1}><CaretRight size={13}/></button>
          </div>
        </div>
        <div className="tab-editor-field">
          <span>弦</span>
          <CustomSelect label="弦" className="tab-editor-select" value={String(current.string)} disabled={disabled}
            onChange={value => { if (note) change({string: Number(value)}); else onDraft({string: Number(value)}); }}
            options={STRING_NAMES.map((name, i) => ({value: String(i + 1), label: `${i + 1} 弦 · ${name}`}))}/>
        </div>
        <label className="tab-editor-field">
          <span>品</span>
          <input ref={fretInput} className="tab-editor-fret" inputMode="numeric" value={fretText} disabled={disabled} placeholder="0–24"
            aria-label="品位" onChange={event => typeFret(event.target.value)}
            onKeyDown={event => {
              if (event.key === 'Enter') { event.preventDefault(); if (!note) add(); else event.currentTarget.blur(); }
              if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
                event.preventDefault();
                const fret = Math.max(0, Math.min(24, (Number(fretText) || 0) + (event.key === 'ArrowUp' ? 1 : -1)));
                setFretText(String(fret));
                if (note) change({fret});
              }
            }}
            onBlur={() => { if (note && String(note.fret) !== fretText) setFretText(String(note.fret)); }}/>
        </label>
        <div className="tab-editor-field">
          <span>时值</span>
          <CustomSelect label="时值" className="tab-editor-select" value={String(current.steps)} disabled={disabled}
            onChange={value => { if (note) change({steps: Number(value)}); else onDraft({steps: Number(value)}); }}
            options={[...LENGTHS.some(([steps]) => steps === current.steps) ? [] : [[current.steps, `${current.steps} 个十六分`]], ...LENGTHS]
              .map(([steps, label]) => ({value: String(steps), label}))}/>
        </div>
        <div className="tab-editor-field">
          <span>声部</span>
          <CustomSelect label="声部" className="tab-editor-select" value={current.role} disabled={disabled}
            onChange={value => { if (note) change({role: value}); else onDraft({role: value}); }}
            options={ROLES.map(([value, label]) => ({value, label}))}/>
        </div>
        <div className="tab-editor-field">
          <span>技巧</span>
          <CustomSelect label="技巧" className="tab-editor-select" value={current.tech || ''} disabled={disabled}
            onChange={value => { if (note) change({tech: value || null}); else onDraft({tech: value || null}); }}
            options={TECHS.map(([value, label]) => ({value, label,
              disabled: value === 'harmonic' && !HARMONIC_FRETS.includes(note ? current.fret : Number(fretText))}))}/>
        </div>
        <label className="tab-editor-check">
          <input type="checkbox" checked={!!current.vibrato} disabled={disabled}
            onChange={event => { if (note) change({vibrato: event.target.checked}); else onDraft({vibrato: event.target.checked}); }}/>揉弦 ~
        </label>
        <span className="tab-editor-pitch" title="变调夹后的实际音高">{pitch === null ? '输入品位后显示实音' : `实音 ${pitchName(pitch)}`}</span>
        <span className="tab-editor-buttons">
          <button type="button" className="outline-button" onClick={() => onAudition({...current, fret: note ? current.fret : Number(fretText)})}
            disabled={pitch === null}><SpeakerHigh size={15}/>试听此音</button>
          {note ? <button type="button" className="outline-button tab-editor-delete" onClick={onDelete} disabled={disabled}><Trash size={15}/>删除</button>
            : <button type="button" className="coral-button" onClick={add} disabled={disabled || fretText === ''}><Plus size={15}/>添加音符</button>}
          <button type="button" className="tab-editor-close" onClick={onClear}>取消选中</button>
        </span>
      </div>}
  </div>;
}
