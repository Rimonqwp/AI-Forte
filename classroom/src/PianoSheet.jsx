import React, { memo, useEffect, useEffectEvent, useLayoutEffect, useMemo, useRef, useState } from 'react';
import ABCJS from 'abcjs';
import { Pause, Play, Stop, Waveform, PianoKeys, SpeakerHigh, Printer } from '@phosphor-icons/react';
import { CustomSelect } from './CustomSelect.jsx';
import { tabClock } from './TabSheet.jsx';
import { useTabRangeGesture } from './useTabRangeGesture.js';
import { HAND_LABEL, MODE_LABEL, chordMarks, measures, rowAbc } from './piano-abc.js';
import { LEVEL_LABEL, performanceClock, soundingPitches } from './piano-expression.js';
import { createPianoPlayer, loadPianoBank } from './piano-player.js';
import './tab-sheet.css';
import './piano-score.css';

const HANDS = [{value: 'RL', label: '双手'}, {value: 'R', label: '只听右手'}, {value: 'L', label: '只听左手'}];
const BAR_WIDTH = 300;

function useBarsPerRow(host) {
  const [count, setCount] = useState(3);
  useEffect(() => {
    if (!host.current) return undefined;
    const observer = new ResizeObserver(([entry]) => {
      const width = entry.contentRect.width;
      setCount(width > 1240 ? 4 : width > 840 ? 3 : width > 520 ? 2 : 1);
    });
    observer.observe(host.current);
    return () => observer.disconnect();
  }, [host]);
  return count;
}

// Where each bar and each written beat sits in a drawn row, in percent of its width.
function layoutOf(svg, hands, first, count) {
  const box = svg.viewBox.baseVal;
  const width = box.width, at = element => { const b = element.getBBox(); return {left: b.x - box.x, right: b.x - box.x + b.width}; };
  const lines = [...svg.querySelectorAll('.abcjs-bar.abcjs-v0')].map(at).map(b => (b.left + b.right) / 2).slice(0, count);
  const points = Array.from({length: count}, () => []);
  'RL'.split('').forEach((hand, voice) => {
    const items = hands[hand].slice(first, first + count).flatMap((bar, i) => bar.map(item => ({bar: i, step: item.start})));
    const drawn = [...svg.querySelectorAll(`.abcjs-note.abcjs-v${voice}, .abcjs-rest.abcjs-v${voice}`)];
    if (drawn.length !== items.length) return;
    // A whole-bar rest is centred in its bar, so it says nothing about where the bar begins.
    items.forEach((item, i) => {
      if (drawn[i].classList.contains('abcjs-rest') && hands[hand][first + item.bar].length === 1) return;
      const heads = drawn[i].querySelectorAll('.abcjs-notehead');
      points[item.bar].push([item.step, at(heads[0] || drawn[i]).left]);
    });
  });
  const starts = points.map((list, i) => {
    const line = i ? lines[i - 1] : 0;
    const notes = list.filter(([step]) => step === 0).map(([, x]) => x);
    return i ? line : Math.max(0, (notes.length ? Math.min(...notes) : 70) - 14);
  });
  return points.map((list, i) => {
    const left = starts[i], right = lines[i] ?? width;
    const byStep = new Map([[0, left + 14], [16, right]]);
    for (const [step, x] of list) byStep.set(step, Math.max(byStep.get(step) ?? 0, x));
    const marks = [...byStep].sort((a, b) => a[0] - b[0]).map(([step, x]) => [step, x / width * 100]);
    return {left: left / width * 100, width: (right - left) / width * 100, marks};
  });
}

const positionIn = (layout, offset) => {
  const marks = layout.marks;
  for (let i = 1; i < marks.length; i++) {
    if (offset > marks[i][0]) continue;
    const [a, x] = marks[i - 1], [b, y] = marks[i];
    return x + (y - x) * (offset - a) / Math.max(1, b - a);
  }
  return marks[marks.length - 1][1];
};

const PianoRow = memo(function PianoRow({score, hands, chords, first, count, active, startBar, range, playing, cursor, handlers}) {
  const host = useRef(null);
  const [layout, setLayout] = useState(null);
  useLayoutEffect(() => {
    ABCJS.renderAbc(host.current, rowAbc(score, hands, first, count), {
      responsive: 'resize', add_classes: true, staffwidth: BAR_WIDTH * count + 60, paddingtop: 16, paddingbottom: 0, paddingleft: 0, paddingright: 0,
      format: {stretchlast: 1, staffsep: 30, sysstaffsep: 26, stafftopmargin: 0, topspace: 0, musicspace: 0},
      ariaLabel: `第 ${first + 1} 至 ${first + count} 小节双手五线谱`,
    });
    const svg = host.current.querySelector('svg');
    try { setLayout(svg ? layoutOf(svg, hands, first, count) : null); } catch { setLayout(null); }
  }, [score, hands, first, count]);
  return <div className="piano-row tab-row">
    <div className="piano-notation" ref={host} aria-hidden="true"/>
    {layout && layout.map((box, i) => {
      const bar = first + i;
      const inRange = range && bar >= range[0] && bar <= range[1];
      return <button type="button" key={bar} data-bar={bar} className={`tab-bar piano-bar${playing && bar === active ? ' is-playing' : ''}${bar === startBar ? ' is-start' : ''}`}
        style={{left: `${box.left}%`, width: `${box.width}%`}} aria-pressed={!!inRange} data-in-range={inRange || undefined}
        aria-current={bar === startBar ? 'step' : undefined} aria-label={`第 ${bar + 1} 小节，和弦 ${chords[bar].map(c => c.name).join(' ')}`.trim()}
        onClick={event => handlers.current.click(event, bar)}
        onDoubleClick={event => handlers.current.seek(event, bar, (event.clientX - event.currentTarget.getBoundingClientRect().left) / event.currentTarget.offsetWidth * box.width + box.left, box)}>
        <span className="tab-bar-number">{bar + 1}</span>
      </button>;
    })}
    {layout && layout.map((box, i) => {
      const bar = first + i;
      const numClear = bar >= 99 ? 34 : bar >= 9 ? 28 : 24;
      return chords[bar].map(chord =>
        <span key={`${i}-${chord.offset}`} className="piano-chord" style={{left: `max(${positionIn(box, chord.offset)}%, calc(${box.left}% + ${numClear}px))`}}>{chord.name}</span>);
    })}
    {layout && cursor !== null && active >= first && active < first + count &&
      <span className="tab-cursor piano-cursor" style={{left: `${positionIn(layout[active - first], cursor - active * 16)}%`}}/>}
  </div>;
});

const glides = new WeakMap();
function glide(pane, top) {
  cancelAnimationFrame(glides.get(pane));
  const from = pane.scrollTop, to = Math.max(0, Math.min(top, pane.scrollHeight - pane.clientHeight));
  if (Math.abs(to - from) < 1) return;
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches || document.documentElement.dataset.reducedMotion === 'true') { pane.scrollTop = to; return; }
  const duration = Math.min(520, 260 + Math.abs(to - from) * .4), started = performance.now();
  const frame = now => {
    const t = Math.min(1, (now - started) / duration);
    pane.scrollTop = from + (to - from) * (t < .5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);
    if (t < 1) glides.set(pane, requestAnimationFrame(frame));
  };
  glides.set(pane, requestAnimationFrame(frame));
}

// The notation alone in its own window, for paper or "save as PDF".
export function printPiano(score, title, artist) {
  const page = window.open('', '_blank', 'width=900,height=1000');
  if (!page) return false;
  const hands = {R: measures(score, 'R'), L: measures(score, 'L')};
  const doc = page.document;
  doc.title = title || '钢琴谱';
  const style = doc.createElement('style');
  style.textContent = '@page{margin:14mm}body{margin:0;color:#000;font-family:"Songti SC","Noto Serif SC",serif}h1{margin:0;text-align:center;font-size:24px}p{margin:4px 0 14px;text-align:center;font-size:13px}div{break-inside:avoid;margin-bottom:6px}svg{display:block;width:100%;height:auto}';
  const heading = doc.createElement('h1'), facts = doc.createElement('p');
  heading.textContent = title || '';
  facts.textContent = [artist, MODE_LABEL[score.mode], score.level_id && LEVEL_LABEL[score.level_id], `♩ = ${Math.round(score.bpm)}`].filter(Boolean).join(' · ');
  doc.head.append(style);
  doc.body.append(heading, facts);
  for (let first = 0; first < score.bars; first += 3) {
    const row = document.createElement('div');
    ABCJS.renderAbc(row, rowAbc(score, hands, first, Math.min(3, score.bars - first)),
      {responsive: 'resize', staffwidth: 900, paddingleft: 0, paddingright: 0, paddingtop: 4, paddingbottom: 0, format: {stretchlast: 1, staffsep: 24}});
    row.removeAttribute('style');
    doc.body.append(doc.importNode(row, true));
  }
  // Responsive drawings are positioned for the screen; on paper they follow the text.
  doc.querySelectorAll('div, svg').forEach(node => node.removeAttribute('style'));
  page.focus();
  page.print();
  return true;
}

export function PianoSheet({score, audioUrl, title, artist, initialListening = {}, onListeningChange, visibleRows, levels, onLevelChange, hideToolbar = false, autoScroll = true, followHighlight = true, zoom = 100, volume = 100, controlRef, onPlaybackState}) {
  const host = useRef(null);
  const perRow = useBarsPerRow(host);
  const [playing, setPlaying] = useState(false);
  const [loading, setLoading] = useState(false);
  const [playError, setPlayError] = useState('');
  const [rate, setRate] = useState(initialListening.rate ?? 1);
  const [source, setSource] = useState(audioUrl && ['original', 'both'].includes(initialListening.source) ? initialListening.source : 'tab');
  const [hands, setHands] = useState(initialListening.hands ?? 'RL');
  const [cursor, setCursor] = useState(null);
  const [cue, setCue] = useState(initialListening.bar || 0);
  const [range, setRange] = useState(() => initialListening.endBar == null ? null
    : {first: initialListening.rangeStart ?? initialListening.bar ?? 0, last: initialListening.endBar});
  const clampBar = bar => Math.max(0, Math.min(bar, score.bars - 1));
  const startBar = clampBar(cue);
  const rangeStart = range ? clampBar(range.first) : startBar;
  const endBar = range ? Math.max(rangeStart, clampBar(range.last)) : null;
  useEffect(() => {
    onListeningChange?.({bar: startBar, rangeStart, endBar, rate, source, hands});
  }, [startBar, rangeStart, endBar, rate, source, hands, onListeningChange]);
  const context = useRef(null), audio = useRef(null), master = useRef(null), playback = useRef(null);
  // Beside the recording the score keeps the recording's time; alone it takes its own pauses.
  const timing = useMemo(() => source === 'tab' ? performanceClock(score, tabClock(score)) : tabClock(score), [score, source]);
  const written = useMemo(() => ({R: measures(score, 'R'), L: measures(score, 'L')}), [score]);
  const chords = useMemo(() => chordMarks(score), [score]);
  const rows = useMemo(() => Array.from({length: Math.ceil(score.bars / perRow)}, (_, i) =>
    [i * perRow, Math.min(perRow, score.bars - i * perRow)]), [score.bars, perRow]);

  const stop = () => {
    const run = playback.current;
    if (run) {
      playback.current = null;
      cancelAnimationFrame(run.frame);
      clearInterval(run.scheduler);
      clearTimeout(run.audioStart);
      clearTimeout(run.endTimer);
      run.piano?.stop();
      run.media?.pause();
    }
    setLoading(false);
    setPlaying(false);
  };
  useEffect(() => () => { stop(); context.current?.close(); }, []);
  useEffect(() => { stop(); setCursor(null); setPlayError(''); }, [rate, source, hands, score, audioUrl]);
  const masterGainRef = useRef(0.8);
  masterGainRef.current = Math.max(0, Math.min(1, volume / 100)) * 0.8;
  useEffect(() => {
    if (!master.current || !context.current) return;
    master.current.gain.setValueAtTime(masterGainRef.current, context.current.currentTime);
  }, [volume]);

  const playFrom = async (fromStep, last) => {
    stop();
    const run = {endStep: ((last ?? score.bars - 1) + 1) * 16};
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
      // Resume in the click gesture; the clock starts only after the samples are ready.
      const [, bank] = await Promise.all([ctx.resume(), source === 'original' ? null : loadPianoBank(ctx, soundingPitches(score))]);
      if (playback.current !== run) return;
      master.current ||= (() => {
        const node = ctx.createGain(), limiter = ctx.createDynamicsCompressor();
        limiter.threshold.value = -10; limiter.knee.value = 12; limiter.ratio.value = 6;
        limiter.attack.value = .003; limiter.release.value = .15;
        node.connect(limiter); limiter.connect(ctx.destination);
        return node;
      })();
      const startAt = ctx.currentTime + .12;
      const fromTime = timing.time(fromStep);
      const endAt = startAt + (timing.time(run.endStep) - fromTime) / rate;
      const scoreTimeAt = time => fromTime + (time - startAt) * rate;
      if (bank) {
        run.piano = createPianoPlayer(ctx, master.current, bank, score, timing, hands);
        const volumeNode = master.current.gain;
        volumeNode.cancelScheduledValues(ctx.currentTime);
        volumeNode.setValueAtTime(masterGainRef.current, ctx.currentTime);
        if (last != null) { // A ringing note must not run past the last selected bar.
          volumeNode.setValueAtTime(masterGainRef.current, Math.max(startAt, endAt - .008));
          volumeNode.linearRampToValueAtTime(0, endAt);
        }
        let scheduled = fromStep;
        const ahead = () => {
          const until = Math.min(run.endStep, Math.ceil(timing.step(scoreTimeAt(ctx.currentTime + 2))));
          if (until > scheduled) {
            run.piano.schedule(scheduled, until, startAt, fromStep, rate);
            scheduled = until;
          }
        };
        ahead();
        run.scheduler = setInterval(ahead, 400);
        run.extend = () => {
          volumeNode.cancelScheduledValues(ctx.currentTime);
          volumeNode.setValueAtTime(masterGainRef.current, ctx.currentTime);
          ahead();
        };
      }
      if (source !== 'tab' && audio.current) {
        const media = audio.current;
        run.media = media;
        media.playbackRate = rate;
        // The first bar may begin before the recording does; then the recording waits for its own start.
        const target = score.t0 + fromTime;
        media.currentTime = Math.max(0, target);
        media.volume = source === 'both' ? .5 : 1;
        run.audioStart = setTimeout(() => media.play().catch(() => {
          if (playback.current !== run) return;
          stop(); setPlayError('原曲播放失败，请重试或切换到谱面试听。');
        }), (startAt - ctx.currentTime + Math.max(0, -target) / rate) * 1000);
      }
      setLoading(false);
      setPlaying(true);
      const scoreTime = () => {
        const time = scoreTimeAt(ctx.currentTime);
        return run.media && score.t0 + time >= 0 ? run.media.currentTime - score.t0 : time;
      };
      // Also stops when animation frames are suspended in a background tab.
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
      setPlayError(source === 'original' ? '无法开始播放，请重试。' : '钢琴音色加载或播放失败，请点击试听重试。');
    }
  };

  const cueAt = (bar, last) => {
    setCue(bar);
    if (playback.current) playFrom(bar * 16, last);
    else { setCursor(bar * 16); setPlayError(''); }
  };
  const selectRange = (first, last) => { setRange({first, last}); cueAt(first, last); };
  const moveToBar = bar => {
    const inside = range && bar >= rangeStart && bar <= endBar;
    if (!inside) setRange(null);
    cueAt(bar, inside ? endBar : null);
  };
  const clickTimer = useRef(null);
  useEffect(() => () => clearTimeout(clickTimer.current), []);
  const handlers = useRef(null);
  handlers.current = {
    click: (event, bar) => {
      if (event.shiftKey) { selectRange(Math.min(startBar, bar), Math.max(startBar, bar)); return; }
      if (event.detail > 1) return;
      clearTimeout(clickTimer.current);
      if (playback.current && event.detail === 1) clickTimer.current = setTimeout(() => moveToBar(bar), 220);
      else moveToBar(bar);
    },
    // A double click moves the playhead to the beat under the pointer.
    seek: (event, bar, x, box) => {
      clearTimeout(clickTimer.current);
      let offset = 0;
      for (let step = 0; step < 16; step++) if (positionIn(box, step) <= x) offset = step;
      const inside = range && bar >= rangeStart && bar <= endBar;
      if (!inside) setRange(null);
      setCue(bar);
      if (playback.current) playFrom(bar * 16 + offset, inside ? endBar : null);
      else { setCursor(bar * 16 + offset); setPlayError(''); }
    },
  };
  const togglePlayback = () => {
    if (playback.current) stop();
    else playFrom(cursor ?? startBar * 16, endBar);
  };
  const clearRange = () => {
    setRange(null);
    const run = playback.current;
    if (run && run.endStep < score.bars * 16) {
      run.endStep = score.bars * 16;
      run.extend?.();
    }
  };
  const {draft, cancelGesture, sheetProps} = useTabRangeGesture(selectRange);
  const first = draft?.first ?? rangeStart, last = draft?.last ?? endBar;
  const cueBar = draft?.first ?? startBar;
  const rangeLabel = last === null ? `从第 ${cueBar + 1} 小节播放`
    : `仅播放第 ${first + 1}${last === first ? '' : '–' + (last + 1)} 小节`
      + (cueBar === first ? '' : ` · 从第 ${cueBar + 1} 小节播放`);
  const cursorBar = cursor === null ? -1 : Math.min(score.bars - 1, Math.floor(cursor / 16));
  const dragging = !!draft;
  const shownRange = useMemo(() => last === null ? null : [first, last], [first, last]);
  // The row being played stays within view: when it passes the second visible row the score glides up.
  useEffect(() => {
    if (!autoScroll || !playing || dragging || cursorBar < 0) return;
    const pane = host.current?.querySelector('.tab-rows');
    const bar = pane?.querySelector(`[data-bar="${cursorBar}"]`);
    if (!pane || !bar) return;
    if (pane.scrollHeight <= pane.clientHeight + 1) { bar.scrollIntoView({block: 'nearest', behavior: 'smooth'}); return; }
    const list = [...pane.querySelectorAll(':scope > .tab-row')];
    const row = bar.closest('.tab-row'), index = list.indexOf(row);
    const top = index <= 0 ? 0 : list[index - 1].offsetTop - list[0].offsetTop;
    const here = row.offsetTop - list[0].offsetTop;
    if (here < pane.scrollTop || here + row.offsetHeight > pane.scrollTop + pane.clientHeight) glide(pane, row.offsetHeight * 2 > pane.clientHeight ? here : top);
  }, [autoScroll, cursorBar, playing, dragging]);
  useEffect(() => {
    const pane = host.current?.querySelector('.tab-rows');
    if (!visibleRows || !pane) return undefined;
    const fit = () => {
      const list = [...pane.querySelectorAll(':scope > .tab-row')];
      if (list.length <= visibleRows) { pane.style.maxHeight = ''; pane.style.overflowY = ''; return; }
      const end = list[visibleRows - 1];
      pane.style.maxHeight = `${Math.round(Math.max(260, Math.min(end.offsetTop + end.offsetHeight - list[0].offsetTop + 26, window.innerHeight - 96)))}px`;
      pane.style.overflowY = 'auto';
    };
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(pane);
    pane.querySelectorAll(':scope > .tab-row').forEach(row => observer.observe(row));
    window.addEventListener('resize', fit);
    return () => { observer.disconnect(); window.removeEventListener('resize', fit); };
  }, [visibleRows, perRow, score]);

  const outsideClick = useEffectEvent(event => {
    if (!range && !draft) return;
    const target = event.target, sheet = host.current;
    if (!sheet || !(target instanceof Element)) return;
    if (sheet.contains(target) && target.closest('button, [role=listbox]')) return;
    if (target.closest('.piano-modes')) return;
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
        const next = Math.max(range ? rangeStart : 0, Math.min(endBar ?? score.bars - 1, current + offsets[event.key]));
        if (next !== current) {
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
    document.addEventListener('keydown', shortcut, true);
    return () => {
      document.removeEventListener('click', outsideClick, true);
      document.removeEventListener('keydown', shortcut, true);
    };
  }, []);

  const duration = useMemo(() => Math.max(0, timing.time(score.bars * 16)), [timing, score.bars]);
  const elapsed = cursor === null ? timing.time(startBar * 16) : timing.time(cursor);
  const stopAndReset = () => {
    stop(); setCursor(null); setRange(null); setCue(0);
    const pane = host.current?.querySelector('.tab-rows');
    if (pane) pane.scrollTop = 0;
  };
  const seekTime = value => {
    const step = Math.max(0, Math.min(score.bars * 16 - 1, timing.step(Math.max(0, Math.min(duration, value)))));
    setRange(null);
    setCue(Math.floor(step / 16));
    if (playback.current) playFrom(step, null);
    else { setCursor(step); setPlayError(''); }
  };
  useEffect(() => {
    if (!controlRef) return;
    controlRef.current = {
      togglePlayback, stopAndReset, seekTime, setRate, setHands,
      getScrollTop: () => host.current?.querySelector('.tab-rows')?.scrollTop || 0,
      setScrollTop: top => {
        const pane = host.current?.querySelector('.tab-rows');
        if (pane) pane.scrollTop = top || 0;
      },
    };
  });
  useEffect(() => {
    onPlaybackState?.({playing, loading, pending: false, elapsed, duration, rate, hands, rangeLabel, startBar, endBar});
  }, [playing, loading, elapsed, duration, rate, hands, rangeLabel, startBar, endBar, onPlaybackState]);

  return <div className="tab-sheet piano-sheet" ref={host}>
    {!hideToolbar && <div className="tab-sheet-toolbar" role="group" aria-label="试听控制">
      <button type="button" className="tab-play" onClick={togglePlayback} aria-keyshortcuts="Space" title="空格播放或暂停" aria-label={loading ? '取消加载钢琴音色' : playing ? '暂停' : endBar === null ? '从选中的小节开始试听' : '试听选中的小节范围'} aria-busy={loading}>{playing ? <Pause size={18} weight="fill"/> : <Play size={18} weight="fill"/>}{loading ? '正在准备…' : playing ? '暂停' : '试听'}</button>
      <button type="button" className="tab-tool" onClick={stopAndReset} aria-label="停止并回到开头"><Stop size={15} weight="fill"/></button>
      <CustomSelect label="试听速度" className="tab-rate" value={String(rate)} onChange={value => setRate(Number(value))}
        options={[.5, .75, 1].map(value => ({value: String(value), label: `速度 ${Math.round(value * 100)}%`}))}/>
      {levels && <CustomSelect label="难易度" className="piano-level" value={levels.value} onChange={onLevelChange} disabled={!!levels.busy}
        options={levels.items.map(({id, label, ready, mark}) => ({value: id, mark, label: levels.busy === id ? (ready ? '正在打开…' : '正在生成…') : `难易度 ${label}`}))}/>}
      {audioUrl && <div className="tab-source" role="radiogroup" aria-label="试听内容">
        {[['tab', '谱面', PianoKeys], ['original', '原曲', Waveform], ['both', '对照', SpeakerHigh]].map(([value, label, Icon]) =>
          <button type="button" key={value} role="radio" aria-checked={source === value} className={source === value ? 'active' : ''} onClick={() => setSource(value)}><Icon size={14}/>{label}</button>)}
      </div>}
      {source !== 'original' && <CustomSelect label="试听哪只手" className="tab-style" value={hands} onChange={setHands} options={HANDS}/>}
      <button type="button" className="tab-tool" onClick={() => { if (!printPiano(score, title, artist)) setPlayError('浏览器拦截了打印窗口，请允许弹出窗口后重试。'); }} aria-label="打印或存为 PDF" title="打印或存为 PDF"><Printer size={15}/></button>
      <span className="tab-sheet-facts">{source !== 'original' && '三角钢琴 · '}{Math.round(score.bpm)} BPM · {score.bars} 小节 · {rangeLabel}</span>
    </div>}
    {audioUrl && <audio ref={audio} src={audioUrl} preload="auto" onEnded={event => {
      if (event.currentTarget.ended && playback.current?.media === event.currentTarget) { stop(); setCursor(null); }
    }}/>}
    {playError && <p className="tab-play-error" role="alert">{playError}</p>}
    <div className="tab-rows piano-rows" style={zoom !== 100 ? {zoom: zoom / 100} : undefined} {...sheetProps} role="group" aria-keyshortcuts="ArrowLeft ArrowRight ArrowUp ArrowDown Escape" aria-label={`${title || ''}双手五线谱，上行${HAND_LABEL.R}，下行${HAND_LABEL.L}`}>
      {rows.map(([from, count]) => {
        const here = cursorBar >= from && cursorBar < from + count;
        return <PianoRow key={`${from}-${perRow}`} score={score} hands={written} chords={chords} first={from} count={count} handlers={handlers}
          playing={playing && followHighlight} active={here ? cursorBar : -1} cursor={here ? cursor : null}
          startBar={cueBar >= from && cueBar < from + count ? cueBar : -1}
          range={shownRange && shownRange[0] < from + count && shownRange[1] >= from ? shownRange : null}/>;
      })}
    </div>
    <p className="piano-credit">音色：<a href="https://github.com/Tonejs/audio/tree/master/salamander" target="_blank" rel="noreferrer">Salamander Grand Piano</a>，Alexander Holm，<a href="https://creativecommons.org/licenses/by/3.0/" target="_blank" rel="noreferrer">CC BY 3.0</a></p>
  </div>;
}
