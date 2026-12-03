import React, { useEffect, useEffectEvent, useMemo, useRef, useState } from 'react';
import { Pause, Play, Stop, Waveform, Guitar, SpeakerHigh, MusicNotes, CircleNotch, PencilSimple } from '@phosphor-icons/react';
import { CustomSelect } from './CustomSelect.jsx';
import { strumGroups, STRUM_LABEL } from './tab-strum.js';
import {createGuitarPlayer} from './tab-guitar.js';
import {loadGuitarBank} from './tab-guitar-bank.js';
import {useTabRangeGesture} from './useTabRangeGesture.js';
import {workbenchRequest} from './workbench-api.js';
import {TabEditor, editorKey} from './TabEditor.jsx';
import {deleteNote, editCount, normalizeNote, placeNote, slotKey} from './tab-edits.js';
import './tab-sheet.css';

// Real six-string tablature from a workbench score (format guitar-tab-v1): 16 sixteenth steps per bar,
// string 1 (high e) on top, frets counted from the capo. Playback uses recorded nylon guitar samples.
const LABELS = ['e', 'B', 'G', 'D', 'A', 'E'];
const ROLE_LABEL = {melody: '旋律', bass: '低音', fill: '内声部', ornament: '装饰音'};
const SECTION_LABEL = {intro: '前奏旋律', vocal: '演唱伴奏', interlude: '间奏旋律', outro: '尾奏旋律'};
const TEXTURE_LABEL = {picked: '分解伴奏', brush: '轻扫伴奏', lift: '副歌加强'};
const sectionLabel = section => TEXTURE_LABEL[section.texture] || SECTION_LABEL[section.kind];
const STYLES = [{value: 'auto', label: '自动分段'}, {value: 'arpeggio', label: '分解和弦'}, {value: 'strum', label: '轻扫弦'}];
export const TECH_LABEL = {hammer: '击弦', pull: '勾弦', slide: '滑弦', harmonic: '自然泛音', vibrato: '揉弦', ornament: '乐句间装饰音'};

function noteText(event, previousFret) {
  const mark = event.tech === 'slide' ? (event.fret > previousFret ? '/' : '\\') : {hammer: 'h', pull: 'p'}[event.tech] || '';
  const fret = event.tech === 'harmonic' ? `<${event.fret}>` : String(event.fret);
  return mark + fret + (event.vibrato ? '~' : '');
}

function useBarsPerRow(host) {
  const [count, setCount] = useState(4);
  useEffect(() => {
    if (!host.current) return undefined;
    const observer = new ResizeObserver(([entry]) => {
      const width = entry.contentRect.width;
      setCount(width > 1100 ? 4 : width > 760 ? 3 : width > 480 ? 2 : 1);
    });
    observer.observe(host.current);
    return () => observer.disconnect();
  }, [host]);
  return count;
}

// Seconds after the first downbeat for a (fractional) step, and back. A tab that carries the
// recording's tracked beats follows them, so it stays with the original through tempo drift and pauses.
export function tabClock(tab) {
  const beats = tab.beats;
  if (!beats || beats.length < 2) return {time: s => s * tab.step_seconds, step: t => t / tab.step_seconds};
  const last = beats.length - 1;
  const first = beats[1] - beats[0], end = beats[last] - beats[last - 1];
  const time = s => {
    const b = s / 4;
    if (b <= 0) return b * first;
    if (b >= last) return beats[last] - beats[0] + (b - last) * end;
    const i = Math.floor(b);
    return beats[i] - beats[0] + (b - i) * (beats[i + 1] - beats[i]);
  };
  const step = t => {
    const at = t + beats[0];
    if (t <= 0) return t / first * 4;
    if (at >= beats[last]) return (last + (at - beats[last]) / end) * 4;
    let lo = 0, hi = last;
    while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (beats[mid] <= at) lo = mid; else hi = mid; }
    return (lo + (at - beats[lo]) / (beats[lo + 1] - beats[lo])) * 4;
  };
  return {time, step};
}

// The score pane scrolls by whole rows. `glide` eases scrollTop with one animation frame per paint,
// so following the playhead reads as one continuous movement instead of a jump.
const glides = new WeakMap();
function glide(pane, top) {
  cancelAnimationFrame(glides.get(pane));
  const from = pane.scrollTop, to = Math.max(0, Math.min(top, pane.scrollHeight - pane.clientHeight));
  if (Math.abs(to - from) < 1) return;
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches || document.documentElement.dataset.reducedMotion === 'true') { pane.scrollTop = to; return; }
  const duration = Math.min(520, 260 + Math.abs(to - from) * 0.4), started = performance.now();
  const ease = t => t < .5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2;
  const frame = now => {
    const t = Math.min(1, (now - started) / duration);
    pane.scrollTop = from + (to - from) * ease(t);
    if (t < 1) glides.set(pane, requestAnimationFrame(frame));
  };
  glides.set(pane, requestAnimationFrame(frame));
}
const rowTops = pane => {
  const rows = [...pane.querySelectorAll(':scope > .tab-row')];
  const first = rows[0]?.offsetTop || 0;
  return rows.map(row => ({row, top: row.offsetTop - first, height: row.offsetHeight}));
};

export function TabSheet({tab: score, marks, audioUrl, title, jobId, initialListening = {}, onListeningChange, onEdition, styleMarks, editor, visibleRows, hideToolbar = false, autoScroll = true, followHighlight = true, zoom = 100, volume = 100, controlRef, onPlaybackState}) {
  const host = useRef(null);
  const perRow = useBarsPerRow(host);
  const [playing, setPlaying] = useState(false);
  const [loading, setLoading] = useState(false);
  const [playError, setPlayError] = useState('');
  const [rate, setRate] = useState(initialListening.rate ?? 1);
  const [source, setSource] = useState(initialListening.source ?? 'tab');
  const [style, setStyle] = useState(initialListening.style ?? 'auto');
  const [chordDisplay, setChordDisplay] = useState(initialListening.chordDisplay ?? 'shape');
  const [editions, setEditions] = useState({});
  const [editionError, setEditionError] = useState('');
  const [retry, setRetry] = useState(0);
  const [cursor, setCursor] = useState(null);
  // Correcting notes by hand: a selected note ({key}) or an empty string position to fill ({slot}).
  const [editing, setEditing] = useState(false);
  const [selection, setSelection] = useState(null);
  const fretKeys = useRef({text: '', time: 0});
  const singalong = source === 'accompaniment';
  const edition = singalong && editions[style];
  const pending = singalong && !edition;
  const tab = edition || score;
  // The review page publishes the score on show, so it is told when that is an accompaniment edition.
  useEffect(() => { onEdition?.(singalong ? {style, tab: edition || null} : null); }, [singalong, style, edition, onEdition]);
  const [cue, setCue] = useState(initialListening.bar || 0);
  const [range, setRange] = useState(() => initialListening.endBar == null ? null : {
    first: initialListening.rangeStart ?? initialListening.bar ?? 0, last: initialListening.endBar,
  });
  const clampBar = bar => Math.max(0, Math.min(bar, tab.bars - 1));
  const startBar = clampBar(cue);
  const rangeStart = range ? clampBar(range.first) : startBar;
  const endBar = range ? Math.max(rangeStart, clampBar(range.last)) : null;
  useEffect(() => {
    onListeningChange?.({bar: startBar, rangeStart, endBar, rate, source, style, chordDisplay});
  }, [startBar, rangeStart, endBar, rate, source, style, chordDisplay, onListeningChange]);
  useEffect(() => {
    if (!jobId) return;
    const paper = host.current?.querySelector('.tab-rows');
    const selected = paper?.querySelector(`[data-bar="${startBar}"]`);
    if (!selected || paper.scrollHeight <= paper.clientHeight) return;
    const row = selected.getBoundingClientRect(), view = paper.getBoundingClientRect();
    if (row.top < view.top || row.bottom > view.bottom) paper.scrollTop += row.top - view.top - 12;
  }, [jobId, startBar, perRow]);
  const context = useRef(null), audio = useRef(null), master = useRef(null), playback = useRef(null);
  const timing = useMemo(() => tabClock(tab), [tab]);
  const estimated = useMemo(() => new Set(tab.estimated_halves), [tab]);
  const chordsByBar = useMemo(() => {
    const passing = new Map(tab.beat_chords?.map(chord => [chord.step, chord]));
    return Array.from({length: tab.bars}, (_, bar) => {
      const markers = [];
      let previous;
      for (const offset of [0, 4, 8, 12]) {
        const step = bar * 16 + offset, half = Math.floor(step / 8), extra = passing.get(step);
        if (offset % 8 && !extra) continue;
        const concert = extra?.chord ?? tab.chords[half];
        const shape = extra?.shape ?? tab.shape_chords?.[half];
        const name = chordDisplay === 'shape' && shape ? shape : concert;
        const uncertain = !extra && estimated.has(half);
        if (name && (name !== previous?.name || uncertain !== previous?.uncertain)) {
          markers.push({offset, name, uncertain, title: shape && `实音 ${concert} · 指法 ${shape}`});
        }
        previous = {name, uncertain};
      }
      return markers;
    });
  }, [tab, estimated, chordDisplay]);
  const sources = [['tab', '谱面', Guitar]];
  if (jobId) sources.push(['accompaniment', '弹唱伴奏', MusicNotes]);
  if (audioUrl) sources.push(['original', '原曲', Waveform], ['both', '对照', SpeakerHigh]);

  useEffect(() => {
    if (!pending || !jobId) return undefined;
    const controller = new AbortController();
    setEditionError('');
    workbenchRequest(`/jobs/${encodeURIComponent(jobId)}/accompaniment?style=${style}`, {signal: controller.signal})
      .then(value => { if (!controller.signal.aborted) setEditions(previous => ({...previous, [style]: value})); })
      .catch(error => { if (!controller.signal.aborted) setEditionError(error.message); });
    return () => controller.abort();
  }, [jobId, pending, style, retry]);

  const cells = useMemo(() => {
    const previous = {};
    return [...tab.events].sort((a, b) => a.step - b.step).map(event => {
      const text = noteText(event, previous[event.string] ?? 0);
      previous[event.string] = event.fret;
      return {...event, text, key: slotKey(event),
        mark: event.source !== 'accompaniment' && !event.manual && marks?.get(`${event.step}:${event.string}`)};
    });
  }, [tab, marks]);
  const rows = useMemo(() => {
    const result = [];
    for (let bar = 0; bar < tab.bars; bar += perRow) result.push(Array.from({length: Math.min(perRow, tab.bars - bar)}, (_, i) => bar + i));
    return result;
  }, [tab.bars, perRow]);
  const byBar = useMemo(() => {
    const map = new Map();
    for (const cell of cells) {
      const end = Math.min(cell.step + Math.max(1, cell.steps || 1), tab.bars * 16);
      for (let bar = Math.floor(cell.step / 16); bar * 16 < end; bar++) {
        if (!map.has(bar)) map.set(bar, []);
        map.get(bar).push(cell);
      }
    }
    return map;
  }, [cells, tab.bars]);
  const strumsByBar = useMemo(() => {
    const map = new Map();
    for (const strum of strumGroups(tab.events)) {
      const bar = Math.floor(strum.step / 16);
      if (!map.has(bar)) map.set(bar, []);
      map.get(bar).push(strum);
    }
    return map;
  }, [tab]);
  const sectionsByBar = useMemo(() => {
    const map = new Map();
    for (const section of tab.sections || []) {
      const bar = Math.floor(section.step / 16);
      if (!map.has(bar)) map.set(bar, []);
      map.get(bar).push(section);
    }
    return map;
  }, [tab]);
  const lyricsByBar = useMemo(() => {
    const map = new Map();
    const list = tab.lyrics?.length ? tab.lyrics : score.lyrics || [];
    for (const item of list) {
      if (!item?.text || typeof item.step !== 'number') continue;
      const bar = Math.floor(item.step / 16);
      if (bar < 0 || bar >= tab.bars) continue;
      if (!map.has(bar)) map.set(bar, []);
      map.get(bar).push(item);
    }
    return map;
  }, [tab, score]);

  const stop = () => {
    const run = playback.current;
    if (run) {
      playback.current = null;
      cancelAnimationFrame(run.frame);
      clearInterval(run.scheduler);
      clearTimeout(run.audioStart);
      clearTimeout(run.endTimer);
      run.guitar?.stop();
      run.media?.pause();
    }
    setLoading(false);
    setPlaying(false);
  };
  useEffect(() => () => { stop(); context.current?.close(); }, []);
  const masterGainRef = useRef(0.8);
  masterGainRef.current = Math.max(0, Math.min(1, volume / 100)) * 0.8;
  useEffect(() => {
    if (!master.current || !context.current) return;
    master.current.gain.setValueAtTime(masterGainRef.current, context.current.currentTime);
  }, [volume]);
  useEffect(() => { stop(); setCursor(null); setPlayError(''); }, [rate, source, tab, audioUrl]);

  const ensureMaster = ctx => {
    master.current ||= (() => {
      const node = ctx.createGain(), limiter = ctx.createDynamicsCompressor();
      node.gain.value = masterGainRef.current;
      limiter.threshold.value = -10; limiter.knee.value = 12; limiter.ratio.value = 6;
      limiter.attack.value = 0.003; limiter.release.value = 0.15;
      node.connect(limiter); limiter.connect(ctx.destination);
      return node;
    })();
    return master.current;
  };
  // Plays one note on its own so a correction can be checked by ear.
  const audition = async note => {
    if (!Number.isFinite(note?.fret)) return;
    stop();
    setPlayError('');
    try {
      context.current ||= new (window.AudioContext || window.webkitAudioContext)();
      const ctx = context.current;
      const [, bank] = await Promise.all([ctx.resume(), loadGuitarBank()]);
      if (playback.current) return;
      const output = ensureMaster(ctx);
      output.gain.cancelScheduledValues(ctx.currentTime);
      output.gain.setValueAtTime(masterGainRef.current, ctx.currentTime);
      const one = {...note, step: 0, steps: Math.max(4, note.steps || 4), strum: undefined};
      const clock = {time: s => s * tab.step_seconds, step: t => t / tab.step_seconds};
      createGuitarPlayer(ctx, output, bank, {...tab, events: [one]}, clock).schedule(0, one.steps, ctx.currentTime + 0.03, 0, 1);
    } catch {
      setPlayError('吉他音色加载失败，请稍后再试听这个音。');
    }
  };

  const playFrom = async (fromStep, last) => {
    stop();
    const run = {endStep: ((last ?? tab.bars - 1) + 1) * 16};
    playback.current = run;
    setLoading(true);
    setPlayError('');
    setCursor(fromStep);
    const finish = () => {
      if (playback.current !== run) return;
      stop();
      setCursor(null);
    };
    try {
      context.current ||= new (window.AudioContext || window.webkitAudioContext)();
      const ctx = context.current;
      // Resume in the click gesture; calculate the clock only after samples are ready.
      const [, bank] = await Promise.all([ctx.resume(), source === 'original' ? null : loadGuitarBank()]);
      if (playback.current !== run) return;
      ensureMaster(ctx);
      const startAt = ctx.currentTime + 0.12;
      const fromTime = timing.time(fromStep);
      const endAt = startAt + (timing.time(run.endStep) - fromTime) / rate;
      const scoreTimeAt = time => fromTime + (time - startAt) * rate;
      if (bank) {
        run.guitar = createGuitarPlayer(ctx, master.current, bank, tab, timing);
        // A string or slide may ring beyond the last selected bar. Cut its output on the audio clock.
        const volumeNode = master.current.gain;
        volumeNode.cancelScheduledValues(ctx.currentTime);
        volumeNode.setValueAtTime(masterGainRef.current, ctx.currentTime);
        if (last !== null) {
          volumeNode.setValueAtTime(masterGainRef.current, Math.max(startAt, endAt - 0.008));
          volumeNode.linearRampToValueAtTime(0, endAt);
        }
        // Schedule in two-second windows so long songs do not create thousands of nodes at once.
        let scheduled = fromStep;
        const ahead = () => {
          const until = Math.min(run.endStep, Math.ceil(timing.step(scoreTimeAt(ctx.currentTime + 2))));
          if (until > scheduled) {
            run.guitar.schedule(scheduled, until, startAt, fromStep, rate);
            scheduled = until;
          }
        };
        ahead();
        run.scheduler = setInterval(ahead, 400);
        run.extendGuitar = () => {
          volumeNode.cancelScheduledValues(ctx.currentTime);
          volumeNode.setValueAtTime(masterGainRef.current, ctx.currentTime);
          ahead();
        };
      }
      if ((source === 'original' || source === 'both') && audio.current) {
        const media = audio.current;
        run.media = media;
        media.playbackRate = rate;
        // The first bar may begin before the recording does; then the recording waits for its own start.
        const target = tab.t0 + fromTime;
        media.currentTime = Math.max(0, target);
        media.volume = source === 'both' ? 0.55 : 1;
        const delay = (startAt - ctx.currentTime + Math.max(0, -target) / rate) * 1000;
        run.audioStart = setTimeout(() => media.play().catch(() => {
          if (playback.current !== run) return;
          stop(); setPlayError('原曲播放失败，请重试或切换到谱面试听。');
        }), delay);
      }
      setLoading(false);
      setPlaying(true);
      // Once the recording begins its media clock accounts for seeking, buffering and output latency.
      const scoreTime = () => {
        const time = scoreTimeAt(ctx.currentTime);
        return run.media && tab.t0 + time >= 0 ? run.media.currentTime - tab.t0 : time;
      };
      // The recording must also stop when animation frames are suspended in a background tab.
      const checkEnd = () => {
        if (playback.current !== run) return;
        const remaining = (timing.time(run.endStep) - scoreTime()) / rate;
        if (remaining <= 0) finish();
        else run.endTimer = setTimeout(checkEnd, Math.max(4, remaining * 1000));
      };
      run.endTimer = setTimeout(checkEnd, Math.max(0, endAt - ctx.currentTime) * 1000);
      const tick = () => {
        const position = timing.step(scoreTime());
        if (position >= run.endStep) { finish(); return; }
        setCursor(position >= fromStep ? position : fromStep);
        run.frame = requestAnimationFrame(tick);
      };
      run.frame = requestAnimationFrame(tick);
    } catch {
      if (playback.current !== run) return;
      stop();
      setPlayError(source === 'original' ? '无法开始播放，请重试。' : '吉他音色加载或播放失败，请点击试听重试。');
    }
  };

  const cueAt = (bar, last) => {
    setCue(bar);
    if (playback.current) playFrom(bar * 16, last);
    else { setCursor(bar * 16); setPlayError(''); }
  };
  const selectRange = (first, last) => {
    setRange({first, last});
    cueAt(first, last);
  };
  const moveToBar = bar => {
    const inside = range && bar >= rangeStart && bar <= endBar;
    if (!inside) setRange(null);
    cueAt(bar, inside ? endBar : null);
  };
  // A double click moves the playhead to the beat under the pointer instead of the start of the bar.
  const clickTimer = useRef(null);
  useEffect(() => () => clearTimeout(clickTimer.current), []);
  const seekWithin = (event, bar) => {
    const box = event.currentTarget.getBoundingClientRect();
    const offset = Math.max(0, Math.min(15, Math.floor((event.clientX - box.left) / box.width * 16)));
    const step = bar * 16 + offset;
    const inside = range && bar >= rangeStart && bar <= endBar;
    if (!inside) setRange(null);
    setCue(bar);
    if (playback.current) playFrom(step, inside ? endBar : null);
    else { setCursor(step); setPlayError(''); }
  };
  const togglePlayback = () => {
    if (playback.current) stop();
    else if (!pending) playFrom(cursor ?? startBar * 16, endBar);
  };
  const clearRange = () => {
    setRange(null);
    // Keep the current recording and ringing strings running past the former boundary.
    const run = playback.current;
    if (run && run.endStep < tab.bars * 16) {
      run.endStep = tab.bars * 16;
      run.extendGuitar?.();
    }
  };
  const {draft, cancelGesture, sheetProps} = useTabRangeGesture(selectRange);
  const first = draft?.first ?? rangeStart, last = draft?.last ?? endBar;
  const cueBar = draft?.first ?? startBar;
  const rangeLabel = last === null ? `从第 ${cueBar + 1} 小节播放`
    : `仅播放第 ${first + 1}${last === first ? '' : '–' + (last + 1)} 小节`
      + (cueBar === first ? '' : ` · 从第 ${cueBar + 1} 小节播放`);
  const cursorBar = cursor === null ? -1 : Math.floor(cursor / 16);
  const dragging = !!draft;
  // While playing, the current row stays within the first three visible rows: reaching the fourth glides
  // the score up one row so it becomes the third. Seeking above the view brings that row to the top.
  useEffect(() => {
    if (!autoScroll || !playing || dragging || cursorBar < 0) return;
    const pane = host.current?.querySelector('.tab-rows');
    const bar = pane?.querySelector(`[data-bar="${cursorBar}"]`);
    if (!pane || !bar) return;
    if (pane.scrollHeight <= pane.clientHeight + 1) {
      bar.scrollIntoView({block: 'nearest', behavior: 'smooth'});
      return;
    }
    const tops = rowTops(pane), current = tops.findIndex(item => item.row.contains(bar));
    if (current < 0) return;
    const shown = Math.max(0, tops.findIndex(item => item.top + item.height / 2 > pane.scrollTop));
    if (current > shown + 2) glide(pane, tops[Math.max(0, current - 2)].top);
    else if (current < shown) glide(pane, tops[current].top);
  }, [autoScroll, cursorBar, playing, dragging]);
  // A fixed number of whole rows fits the pane; it is measured, since lyrics and chords change row heights.
  useEffect(() => {
    const pane = host.current?.querySelector('.tab-rows');
    if (!visibleRows || !pane) return undefined;
    const fit = () => {
      const tops = rowTops(pane);
      if (tops.length <= visibleRows) { pane.style.maxHeight = ''; pane.style.overflowY = ''; return; }
      const style = getComputedStyle(pane);
      const last = tops[visibleRows - 1];
      const height = last.top + last.height + parseFloat(style.paddingTop) + parseFloat(style.paddingBottom) + parseFloat(style.borderTopWidth) + parseFloat(style.borderBottomWidth);
      pane.style.maxHeight = `${Math.round(Math.min(height, window.innerHeight - 96))}px`;
      pane.style.overflowY = 'auto';
    };
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(pane);
    window.addEventListener('resize', fit);
    return () => { observer.disconnect(); window.removeEventListener('resize', fit); };
  }, [visibleRows, perRow, tab]);

  const canEdit = !!editor && !singalong;
  const editable = editing && canEdit;
  const notesBySlot = useMemo(() => new Map(tab.events.map(event => [slotKey(event), event])), [tab]);
  const selectedNote = selection?.key ? notesBySlot.get(selection.key) : null;
  useEffect(() => {
    if (selection?.key && !selectedNote) setSelection(null);
  }, [selection, selectedNote]);
  const startEditing = () => {
    stop(); cancelGesture(); setRange(null); setSelection(null);
    if (singalong) setSource('tab');
    setEditing(true);
  };
  const finishEditing = () => { setEditing(false); setSelection(null); };
  // `focus` (a pointer pick) puts the caret in the fret field; keyboard moves keep typing on the sheet.
  const selectAt = (step, string, draft, focus = false) => {
    const key = `${step}:${string}`;
    setSelection(notesBySlot.has(key) ? {key} : {slot: {...draft, step, string}, focus});
    setCue(Math.floor(step / 16));
  };
  const placeSelected = values => {
    if (!editor?.ready) return;
    const original = selectedNote;
    const note = normalizeNote(values, tab, original);
    editor.change(edits => placeNote(edits, tab, original ? selection.key : null, note));
    setSelection({key: slotKey(note)});
    if (!original || original.fret !== note.fret || original.string !== note.string) audition(note);
  };
  const deleteSelected = () => {
    if (!editor?.ready || !selectedNote) return;
    const key = selection.key;
    editor.change(edits => deleteNote(edits, tab, key));
    setSelection({slot: {step: selectedNote.step, string: selectedNote.string, steps: selectedNote.steps, role: selectedNote.role}});
  };
  const moveSelection = (steps, strings = 0) => {
    const from = selectedNote || selection?.slot;
    if (!from) return;
    const step = Math.max(0, Math.min(tab.bars * 16 - 1, from.step + steps));
    const string = Math.max(1, Math.min(6, from.string + strings));
    if (selectedNote && strings === 0) {
      if (step !== from.step) placeSelected({...selectedNote, step});
      return;
    }
    selectAt(step, string, selection?.slot);
  };
  // In edit mode a click picks the nearest string at the sixteenth under the pointer.
  const pickInBar = (event, bar) => {
    const noteKey = event.target.closest?.('[data-note]')?.dataset.note;
    if (noteKey) { setSelection({key: noteKey}); setCue(bar); return; }
    const lines = [...event.currentTarget.querySelectorAll('.tab-lines i')];
    const rect = event.currentTarget.getBoundingClientRect();
    const gap = lines.length > 1 ? lines[1].getBoundingClientRect().top - lines[0].getBoundingClientRect().top : 15;
    let string = 0, distance = Infinity;
    lines.forEach((line, i) => {
      const away = Math.abs(line.getBoundingClientRect().top - event.clientY);
      if (away < distance) { distance = away; string = i + 1; }
    });
    if (!string || distance > gap * 0.75) { setSelection(null); return; }
    const offset = Math.max(0, Math.min(15, Math.floor((event.clientX - rect.left) / rect.width * 16)));
    selectAt(bar * 16 + offset, string, undefined, true);
  };
  const editShortcut = useEffectEvent(event => {
    if (!editable || event.defaultPrevented || event.isComposing || event.altKey) return;
    const target = event.target instanceof Element ? event.target : document.activeElement;
    const sheet = host.current;
    if (!sheet || !target || sheet.closest('[inert]')) return;
    const key = event.key.toLowerCase();
    const history = (event.metaKey || event.ctrlKey) && (key === 'z' || key === 'y');
    if (!(history && target.matches('.tab-editor-fret'))) {
      if (target.isContentEditable || target.closest('input, textarea, select, [role=textbox], [role=listbox], [aria-expanded=true]')) return;
      if (!sheet.contains(target) && ![document.body, document.documentElement].includes(target)) return;
    }
    const rect = sheet.getBoundingClientRect();
    if (rect.bottom <= 0 || rect.top >= window.innerHeight) return;
    let handled = true;
    if (history) {
      if (key === 'y' || event.shiftKey) editor.redo(); else editor.undo();
    } else if (event.metaKey || event.ctrlKey || event.shiftKey) {
      handled = false;
    } else if (event.key === 'Escape') {
      handled = !!selection;
      setSelection(null);
    } else if (/^[0-9]$/.test(event.key) && selection) {
      const now = performance.now(), typed = fretKeys.current;
      const joined = typed.text.length === 1 && now - typed.time < 900 && Number(typed.text + event.key) <= 24 ? typed.text + event.key : event.key;
      fretKeys.current = {text: joined.length === 1 ? joined : '', time: now};
      placeSelected({...(selectedNote || {steps: 2, role: selection.slot.string >= 5 ? 'bass' : 'melody', ...selection.slot}), fret: Number(joined)});
    } else if ((event.key === 'Delete' || event.key === 'Backspace') && selectedNote) {
      deleteSelected();
    } else if (selection && ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) {
      const steps = {ArrowLeft: -1, ArrowRight: 1}[event.key] || 0, strings = {ArrowUp: -1, ArrowDown: 1}[event.key] || 0;
      if (strings || !selectedNote) moveSelection(steps, strings);
      else selectAt(Math.max(0, Math.min(tab.bars * 16 - 1, selectedNote.step + steps)), selectedNote.string);
    } else {
      handled = false;
    }
    if (!handled) return;
    event.preventDefault();
    event.stopImmediatePropagation();
  });
  useEffect(() => {
    if (!selection) return;
    const step = selectedNote?.step ?? selection.slot?.step;
    host.current?.querySelector(`[data-bar="${Math.floor(step / 16)}"]`)?.scrollIntoView({block: 'nearest', behavior: 'smooth'});
  }, [selection, selectedNote]);

  const outsideClick = useEffectEvent(event => {
    if (editable || (!range && !draft)) return;
    const target = event.target, sheet = host.current;
    if (!sheet || !(target instanceof Element)) return;
    if (sheet.contains(target) && target.closest('button, [role=listbox]')) return;
    const comparison = target.closest('button')?.closest('.wb-model-comparison');
    if (comparison && comparison.closest('.wb-tab')?.contains(sheet)) return;
    cancelGesture();
    clearRange();
  });
  const shortcut = useEffectEvent(event => {
    if (event.defaultPrevented || event.isComposing || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const target = event.target instanceof Element ? event.target : document.activeElement;
    const sheet = host.current;
    if (!sheet || !target || sheet.closest('[inert]')) return;
    if (target.isContentEditable || target.closest('input, textarea, select, [role=textbox], [role=listbox], [aria-expanded=true]')) return;
    if (!sheet.contains(target)) {
      if (![document.body, document.documentElement, sheet.closest('.tab-practice')].includes(target)) return;
      const rect = sheet.getBoundingClientRect();
      if (rect.bottom <= 0 || rect.top >= window.innerHeight) return;
    }
    if (event.key === 'Escape') {
      const cancelled = cancelGesture();
      if (!cancelled && !range) return;
      clearRange();
    } else {
      const control = target.closest('button, a[href], [role=combobox]');
      if (control && !control.matches('.tab-bar, .tab-play, .tab-tool, [role=radio][aria-checked=true]')) return;
      if (event.key === ' ') {
        if (!event.repeat) togglePlayback();
      } else {
        const offsets = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -perRow, ArrowDown: perRow};
        if (!Object.hasOwn(offsets, event.key)) return;
        const current = cursorBar >= 0 ? cursorBar : startBar;
        const lower = range ? rangeStart : 0, upper = endBar ?? tab.bars - 1;
        const next = Math.max(lower, Math.min(upper, current + offsets[event.key]));
        const vertical = event.key === 'ArrowUp' || event.key === 'ArrowDown';
        if (next !== current && (!vertical || Math.floor(next / perRow) !== Math.floor(current / perRow))) {
          moveToBar(next);
          sheet.querySelector(`[data-bar="${next}"]`)?.focus();
        }
      }
    }
    event.preventDefault();
    event.stopPropagation();
  });
  useEffect(() => {
    document.addEventListener('click', outsideClick, true);
    document.addEventListener('keydown', editShortcut, true);
    document.addEventListener('keydown', shortcut, true);
    return () => {
      document.removeEventListener('click', outsideClick, true);
      document.removeEventListener('keydown', editShortcut, true);
      document.removeEventListener('keydown', shortcut, true);
    };
  }, []);

  const duration = useMemo(() => Math.max(0, timing.time(tab.bars * 16)), [timing, tab.bars]);
  const elapsed = cursor === null ? timing.time(startBar * 16) : timing.time(cursor);
  const stopAndReset = () => {
    stop(); setCursor(null); setRange(null); setCue(0);
    const pane = host.current?.querySelector('.tab-rows');
    if (pane) pane.scrollTop = 0;
  };
  const seekTime = value => {
    const clamped = Math.max(0, Math.min(duration, value));
    const step = Math.max(0, Math.min(tab.bars * 16 - 1, timing.step(clamped)));
    const bar = Math.floor(step / 16);
    setRange(null);
    setCue(bar);
    if (playback.current) playFrom(step, null);
    else { setCursor(step); setPlayError(''); }
  };
  useEffect(() => {
    if (!controlRef) return;
    controlRef.current = {
      togglePlayback,
      stopAndReset,
      seekTime,
      setRate,
      getScrollTop: () => host.current?.querySelector('.tab-rows')?.scrollTop || 0,
      setScrollTop: top => {
        const pane = host.current?.querySelector('.tab-rows');
        if (pane) pane.scrollTop = top || 0;
      },
    };
  });
  useEffect(() => {
    onPlaybackState?.({playing, loading, pending, elapsed, duration, rate, rangeLabel, startBar, endBar});
  }, [playing, loading, pending, elapsed, duration, rate, rangeLabel, startBar, endBar, onPlaybackState]);

  return <div className={`tab-sheet${strumsByBar.size ? ' has-strums' : ''}${sectionsByBar.size ? ' has-sections' : ''}${lyricsByBar.size ? ' has-lyrics' : ''}`} ref={host}>
    {!hideToolbar && <div className="tab-sheet-toolbar" role="group" aria-label="试听控制">
      <button type="button" className="tab-play" onClick={togglePlayback} aria-keyshortcuts="Space" title="空格播放或暂停" disabled={pending} aria-label={loading ? '取消加载吉他音色' : playing ? '暂停' : endBar === null ? '从选中的小节开始试听' : '试听选中的小节范围'} aria-busy={loading || pending}>{playing ? <Pause size={18} weight="fill"/> : <Play size={18} weight="fill"/>}{loading ? '正在准备…' : playing ? '暂停' : '试听'}</button>
      <button type="button" className="tab-tool" onClick={stopAndReset} aria-label="停止并回到开头"><Stop size={15} weight="fill"/></button>
      <CustomSelect label="试听速度" className="tab-rate" value={String(rate)} onChange={value => setRate(Number(value))}
        options={[0.5, 0.75, 1].map(value => ({value: String(value), label: `速度 ${Math.round(value * 100)}%`}))}/>
      {sources.length > 1 && <div className="tab-source" role="radiogroup" aria-label="试听内容">
        {sources.map(([value, label, Icon]) =>
          <button type="button" key={value} role="radio" aria-checked={source === value} className={source === value ? 'active' : ''} onClick={() => setSource(value)}
            disabled={editable && value === 'accompaniment'} title={editable && value === 'accompaniment' ? '弹唱伴奏由系统另行生成，编辑谱面时不可切换' : undefined}><Icon size={14}/>{label}</button>)}
      </div>}
      {editor && <button type="button" className={`tab-edit-toggle${editable ? ' active' : ''}`} aria-pressed={editable}
        onClick={editable ? finishEditing : startEditing} title="修改错音、补上漏音"><PencilSimple size={14}/>{editable ? '编辑中' : '编辑谱面'}
        {editCount(editor.edits) > 0 && <small>{editCount(editor.edits)}</small>}</button>}
      {singalong && <CustomSelect label="伴奏奏法" className="tab-style" value={style} onChange={setStyle} options={STYLES.map(option => ({...option, mark: styleMarks?.[option.value]}))}/>}
      {edition?.shape_chords && tab.capo > 0 && <CustomSelect label="和弦标记" className="tab-style"
        value={chordDisplay} onChange={setChordDisplay}
        options={[{value: 'shape', label: '指法和弦'}, {value: 'concert', label: '实音和弦'}]}/>}
      <span className="tab-sheet-facts">{source !== 'original' && '尼龙弦吉他 · '}变调夹 {tab.capo} 品 · {Math.round(tab.bpm)} BPM · {tab.bars} 小节 · {rangeLabel}</span>
    </div>}
    {audioUrl && <audio ref={audio} src={audioUrl} preload="auto" onEnded={event => {
      if (event.currentTarget.ended && playback.current?.media === event.currentTarget) { stop(); setCursor(null); }
    }}/>}
    {playError && <p className="tab-play-error" role="alert">{playError}</p>}
    {pending && (editionError
      ? <p className="tab-play-error" role="alert">{editionError} <button type="button" onClick={() => setRetry(n => n + 1)}>重试</button></p>
      : <p className="tab-edition-status" role="status">正在根据这首歌的人声和伴奏准备谱面…</p>)}
    {edition?.accompaniment_notice && <p className="tab-edition-status" role="status">{edition.accompaniment_notice}</p>}
    {editable && <TabEditor key={editorKey(selection)} editor={editor} tab={tab} selection={selection} note={selectedNote}
      onPlace={placeSelected} onDelete={deleteSelected} onMove={steps => moveSelection(steps)} onAudition={audition}
      onDraft={values => {
        const slot = {...selection.slot, ...values};
        if (values.string && notesBySlot.has(`${slot.step}:${slot.string}`)) selectAt(slot.step, slot.string);
        else setSelection({slot});
      }}
      onDone={finishEditing} onClear={() => setSelection(null)}/>}
    <div className="tab-legend" aria-label="图例">
      {Object.entries(ROLE_LABEL).map(([role, label]) => <span key={role} className={`tab-legend-item role-${role}`}><i/>{label}</span>)}
      <span className="tab-legend-item is-marked"><i/>加花</span>
      {editor && (editable || editCount(editor.edits) > 0) && <span className="tab-legend-item is-edited"><i/>人工修改</span>}
      {strumsByBar.size > 0 && <span className="tab-strum-legend"><span title={STRUM_LABEL.down}>↓ 下扫</span><span title={STRUM_LABEL.up}>↑ 上扫</span></span>}
      {tab.shape_chords && estimated.size > 0 && <span>带 ? 的和弦为估计。</span>}
      <span className="tab-legend-text">h 击弦 · p 勾弦 · / \ 滑弦 · &lt;12&gt; 泛音 · ~ 揉弦</span>
    </div>
    <div className={`tab-rows${editable ? ' is-editing' : ''}`} style={zoom !== 100 ? {zoom: zoom / 100} : undefined} {...(editable ? {ref: sheetProps.ref} : sheetProps)} role="group" aria-keyshortcuts="ArrowLeft ArrowRight ArrowUp ArrowDown Escape" aria-label={`${title || ''}六线谱`}>
      {rows.map(row => <div className="tab-row" key={row[0]} style={{'--bars': row.length}}>
        <div className="tab-strings" aria-hidden="true">
          {LABELS.map(label => <span key={label}>{label}</span>)}
          {lyricsByBar.size > 0 && <span className="tab-lyric-label">词</span>}
        </div>
        {row.map(bar => {
          const inRange = last !== null && bar >= first && bar <= last;
          const barLyrics = lyricsByBar.get(bar) || [];
          const Bar = editable ? 'div' : 'button';
          const slot = editable && selection?.slot && Math.floor(selection.slot.step / 16) === bar ? selection.slot : null;
          return <Bar key={bar} data-bar={bar}
          className={`tab-bar${followHighlight && playing && bar === cursorBar ? ' is-playing' : ''}${bar === cueBar ? ' is-start' : ''}`}
          {...(editable ? {role: 'group', onClick: event => pickInBar(event, bar)} : {
            type: 'button', 'aria-pressed': inRange, 'data-in-range': inRange || undefined,
            onClick: event => {
              if (event.shiftKey) { selectRange(Math.min(startBar, bar), Math.max(startBar, bar)); return; }
              if (event.detail > 1) return;
              clearTimeout(clickTimer.current);
              // While playing, wait briefly so a double click does not first restart the bar.
              if (playback.current && event.detail === 1) clickTimer.current = setTimeout(() => moveToBar(bar), 220);
              else moveToBar(bar);
            },
            onDoubleClick: event => { clearTimeout(clickTimer.current); seekWithin(event, bar); },
          })}
          aria-current={bar === cueBar ? 'step' : undefined}
          aria-label={`第 ${bar + 1} 小节，和弦 ${chordsByBar[bar].map(c => c.name).join(' ')} ${(sectionsByBar.get(bar) || []).map(sectionLabel).join('、')}`.trim()}>
          <span className="tab-bar-number">{bar + 1}</span>
          <span className="tab-chords">{chordsByBar[bar].map(c =>
            <span key={c.offset} style={{left: `${c.offset / 16 * 100}%`}} title={c.title}>
              {c.name}{c.uncertain && <sup>?</sup>}</span>)}</span>
          {(sectionsByBar.get(bar) || []).map(s => <span key={s.step} className="tab-section-label"
            style={{left: `min(${s.step % 16 / 16 * 100}%, 100% - 4.8em)`}}>{sectionLabel(s)}</span>)}
          <span className="tab-lines">{LABELS.map(label => <i key={label}/>)}</span>
          {(strumsByBar.get(bar) || []).map(strum => <span key={`${strum.step}-${strum.direction}`}
            className="tab-strum-arrow" role="img" aria-label={`${STRUM_LABEL[strum.direction]}，${strum.count} 根弦`}
            title={`${STRUM_LABEL[strum.direction]} · 依次扫过 ${strum.count} 根弦`}
            style={{left: `${((strum.step % 16) + 0.5) / 16 * 100}%`}}>{strum.direction === 'down' ? '↓' : '↑'}</span>)}
          {bar === cursorBar && <span className="tab-cursor" style={{left: `${((cursor % 16) + 0.5) / 16 * 100}%`}}/>}
          {slot && <span className="tab-slot-cursor" aria-hidden="true"
            style={{left: `${(slot.step % 16 + 0.5) / 16 * 100}%`, top: `calc(var(--tab-top) + ${slot.string - 1} * var(--tab-gap))`}}/>}
          {(byBar.get(bar) || []).map(cell => {
            const offset = cell.step - bar * 16;
            const start = Math.max(0, offset + 0.5);
            const end = offset + (cell.steps || 1);
            const left = `${start / 16 * 100}%`;
            const stringY = `var(--tab-top) + ${cell.string - 1} * var(--tab-gap)`;
            const fingering = `${cell.string} 弦 ${cell.fret} 品`;
            return <React.Fragment key={`${cell.step}-${cell.string}`}>
              {(offset < 0 || cell.steps >= 4 || end > 16) && <span className={`tab-tie role-${cell.role}`}
                title={`${offset < 0 ? '承接上一小节的延音' : '延音'} · ${fingering} · 共 ${cell.steps / 4} 拍`}
                style={{left, width: `${(Math.min(16, end) - start) / 16 * 100}%`, top: `calc(${stringY} + 1px)`}}/>}
              {offset >= 0 && <span data-note={editable ? cell.key : undefined}
                className={`tab-note role-${cell.role}${cell.tech ? ' tech-' + cell.tech : ''}${cell.mark ? ' is-marked' : ''}${cell.manual ? ' is-edited' : ''}${editable && selection?.key === cell.key ? ' is-selected' : ''}`}
                style={{left, top: `calc(${stringY})`}}
                title={`${cell.manual ? '人工修改 · ' : ''}${ROLE_LABEL[cell.role]} · ${fingering}${cell.tech ? ' · ' + TECH_LABEL[cell.tech] : ''}${cell.vibrato ? ' · 揉弦' : ''}${cell.mark ? ' · 加花：' + TECH_LABEL[cell.mark] : ''}${STRUM_LABEL[cell.strum] ? ' · ' + STRUM_LABEL[cell.strum] : ''}`}>{cell.text}</span>}
            </React.Fragment>;
          })}
          {barLyrics.length > 0 && <span className="tab-lyrics" aria-hidden="true">
            {barLyrics.map(item => {
              const offset = item.step - bar * 16;
              const pct = ((offset + 0.5) / 16) * 100;
              const active = playing && cursorBar === bar && Math.floor(cursor) === item.step;
              return <span key={`${item.step}-${item.text}`}
                className={`tab-lyric${active ? ' is-active' : ''}`}
                style={{left: `${Math.max(4.5, Math.min(95.5, pct))}%`}}
                title={item.text}>{item.text}</span>;
            })}
          </span>}
        </Bar>;
        })}
      </div>)}
    </div>
  </div>;
}
