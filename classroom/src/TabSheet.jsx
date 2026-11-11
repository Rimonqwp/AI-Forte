import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Pause, Play, Stop, Waveform, Guitar, SpeakerHigh } from '@phosphor-icons/react';
import { CustomSelect } from './CustomSelect.jsx';
import { notePlaybackWindow, strumGroups, STRUM_LABEL } from './tab-strum.js';
import './tab-sheet.css';

// Real six-string tablature from a workbench score (format guitar-tab-v1): 16 sixteenth steps per bar,
// string 1 (high e) on top, frets counted from the capo. Playback is a light plucked synth.
const OPEN = {1: 64, 2: 59, 3: 55, 4: 50, 5: 45, 6: 40};
const HARMONIC = {12: 12, 7: 19, 5: 24};
const LABELS = ['e', 'B', 'G', 'D', 'A', 'E'];
const ROLE_LABEL = {melody: '旋律', bass: '低音', fill: '内声部', ornament: '装饰音'};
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

function soundingPitch(event, capo) {
  return OPEN[event.string] + capo + (event.tech === 'harmonic' ? HARMONIC[event.fret] || 0 : event.fret);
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

// Schedules every attack in a step window; `startAt` is when `originStep` sounds. Legato targets are not re-plucked, slides glide.
function scheduleNotes(ctx, output, tab, events, fromStep, toStep, startAt, originStep, rate, timing) {
  const seconds = (a, b) => (timing.time(b) - timing.time(a)) / rate;
  const nodes = [];
  const byString = {};
  for (const event of tab.events) (byString[event.string] ||= []).push(event);
  Object.values(byString).forEach(list => list.sort((a, b) => a.step - b.step));
  for (const event of events) {
    if (event.step < fromStep || event.step >= toStep || event.tech === 'slide') continue;
    const list = byString[event.string];
    const next = list[list.indexOf(event) + 1];
    const window = notePlaybackWindow(event, timing, rate);
    const time = startAt + window.start - timing.time(originStep) / rate;
    const step = seconds(event.step, event.step + 1);
    let length = window.duration;
    const pitch = soundingPitch(event, tab.capo);
    const osc = ctx.createOscillator(), body = ctx.createOscillator(), gain = ctx.createGain(), filter = ctx.createBiquadFilter();
    const frequency = 440 * 2 ** ((pitch - 69) / 12);
    osc.type = event.tech === 'harmonic' ? 'sine' : 'triangle';
    body.type = 'sine';
    osc.frequency.setValueAtTime(frequency, time);
    body.frequency.setValueAtTime(frequency, time);
    if (next?.tech === 'slide' && next.step === event.step + event.steps) {
      const target = 440 * 2 ** ((soundingPitch(next, tab.capo) - 69) / 12);
      const glideAt = time + length - Math.min(step, length / 2);
      for (const node of [osc, body]) { node.frequency.setValueAtTime(frequency, glideAt); node.frequency.linearRampToValueAtTime(target, time + length); }
      length += seconds(next.step, next.step + Math.max(next.steps, 1));
    }
    if (event.vibrato) {
      const lfo = ctx.createOscillator(), depth = ctx.createGain();
      lfo.frequency.value = 5.5; depth.gain.value = frequency * 0.006;
      lfo.connect(depth); depth.connect(osc.frequency); depth.connect(body.frequency);
      lfo.start(time + length * 0.25); lfo.stop(time + length + 0.05); nodes.push(lfo);
    }
    filter.type = 'lowpass'; filter.frequency.setValueAtTime(event.tech === 'harmonic' ? 6000 : 3200, time);
    filter.frequency.exponentialRampToValueAtTime(900, time + Math.min(length, 1.2) + 0.01);
    const level = (event.role === 'melody' ? 0.16 : 0.09) * (['hammer', 'pull'].includes(event.tech) ? 0.75 : 1);
    gain.gain.setValueAtTime(0.0001, time);
    gain.gain.linearRampToValueAtTime(level, time + 0.006);
    gain.gain.exponentialRampToValueAtTime(level * 0.35, time + Math.min(0.25, length));
    gain.gain.exponentialRampToValueAtTime(0.0001, time + length + 0.08);
    osc.connect(filter); body.connect(filter); filter.connect(gain); gain.connect(output);
    osc.start(time); body.start(time); osc.stop(time + length + 0.1); body.stop(time + length + 0.1);
    nodes.push(osc, body);
  }
  return nodes;
}

export function TabSheet({tab, marks, audioUrl, title}) {
  const host = useRef(null);
  const perRow = useBarsPerRow(host);
  const [playing, setPlaying] = useState(false);
  const [rate, setRate] = useState(1);
  const [source, setSource] = useState('tab');
  const [cursor, setCursor] = useState(null);
  const [startBar, setStartBar] = useState(0);
  const context = useRef(null), nodes = useRef([]), frame = useRef(0), audio = useRef(null), clock = useRef(null), master = useRef(null);
  const totalSteps = tab.bars * 16;
  const timing = useMemo(() => tabClock(tab), [tab]);

  const cells = useMemo(() => {
    const previous = {};
    return [...tab.events].sort((a, b) => a.step - b.step).map(event => {
      const text = noteText(event, previous[event.string] ?? 0);
      previous[event.string] = event.fret;
      return {...event, text, mark: marks?.get(`${event.step}:${event.string}`)};
    });
  }, [tab, marks]);
  const rows = useMemo(() => {
    const result = [];
    for (let bar = 0; bar < tab.bars; bar += perRow) result.push(Array.from({length: Math.min(perRow, tab.bars - bar)}, (_, i) => bar + i));
    return result;
  }, [tab.bars, perRow]);
  const byBar = useMemo(() => {
    const map = new Map();
    for (const cell of cells) { const bar = Math.floor(cell.step / 16); if (!map.has(bar)) map.set(bar, []); map.get(bar).push(cell); }
    return map;
  }, [cells]);
  const strumsByBar = useMemo(() => {
    const map = new Map();
    for (const strum of strumGroups(tab.events)) {
      const bar = Math.floor(strum.step / 16);
      if (!map.has(bar)) map.set(bar, []);
      map.get(bar).push(strum);
    }
    return map;
  }, [tab]);

  const stop = () => {
    cancelAnimationFrame(frame.current);
    nodes.current.forEach(node => { try { node.stop(); } catch { /* already stopped */ } });
    nodes.current = [];
    clearInterval(clock.current);
    clearTimeout(clock.audio);
    audio.current?.pause();
    setPlaying(false);
  };
  useEffect(() => () => { stop(); context.current?.close(); }, []);
  useEffect(() => { if (playing) stop(); }, [rate, source]);

  const play = async () => {
    if (playing) { stop(); return; }
    context.current ||= new (window.AudioContext || window.webkitAudioContext)();
    const ctx = context.current;
    await ctx.resume();
    master.current ||= (() => { const node = ctx.createGain(); node.gain.value = 0.9; node.connect(ctx.destination); return node; })();
    const fromStep = startBar * 16;
    const startAt = ctx.currentTime + 0.12;
    // Position in steps at a context time: the elapsed (rate-scaled) seconds mapped back through the beats.
    const stepAt = time => timing.step(timing.time(fromStep) + (time - startAt) * rate);
    if (source !== 'original') {
      // Schedule in two-second windows so long songs do not create thousands of nodes at once.
      let scheduled = fromStep;
      const ahead = () => {
        const until = Math.min(totalSteps, Math.ceil(stepAt(ctx.currentTime + 2)));
        if (until > scheduled) {
          nodes.current.push(...scheduleNotes(ctx, master.current, tab, tab.events, scheduled, until, startAt, fromStep, rate, timing));
          scheduled = until;
        }
      };
      ahead();
      clock.current = setInterval(ahead, 400);
    }
    if (source !== 'tab' && audio.current) {
      audio.current.playbackRate = rate;
      // The first bar may begin before the recording does; then the recording waits for its own start.
      const target = tab.t0 + timing.time(fromStep);
      audio.current.currentTime = Math.max(0, target);
      audio.current.volume = source === 'both' ? 0.55 : 1;
      const delay = (startAt - ctx.currentTime + Math.max(0, -target) / rate) * 1000;
      clock.audio = setTimeout(() => audio.current?.play().catch(() => {}), delay);
    }
    setPlaying(true);
    const tick = () => {
      const position = stepAt(ctx.currentTime);
      if (position >= totalSteps) { stop(); setCursor(null); return; }
      setCursor(position >= fromStep ? position : fromStep);
      frame.current = requestAnimationFrame(tick);
    };
    frame.current = requestAnimationFrame(tick);
  };

  const cursorBar = cursor === null ? -1 : Math.floor(cursor / 16);
  useEffect(() => {
    if (!playing || cursorBar < 0) return;
    host.current?.querySelector(`[data-bar="${cursorBar}"]`)?.scrollIntoView({block: 'nearest', behavior: 'smooth'});
  }, [cursorBar, playing]);

  return <div className={`tab-sheet${strumsByBar.size ? ' has-strums' : ''}`} ref={host}>
    <div className="tab-sheet-toolbar" role="group" aria-label="试听控制">
      <button type="button" className="tab-play" onClick={play} aria-label={playing ? '暂停' : '从选中的小节开始试听'}>{playing ? <Pause size={18} weight="fill"/> : <Play size={18} weight="fill"/>}{playing ? '暂停' : '试听'}</button>
      <button type="button" className="tab-tool" onClick={() => { stop(); setCursor(null); setStartBar(0); }} aria-label="停止并回到开头"><Stop size={15} weight="fill"/></button>
      <CustomSelect label="试听速度" className="tab-rate" value={String(rate)} onChange={value => setRate(Number(value))}
        options={[0.5, 0.75, 1].map(value => ({value: String(value), label: `速度 ${Math.round(value * 100)}%`}))}/>
      {audioUrl && <div className="tab-source" role="radiogroup" aria-label="试听内容">
        {[['tab', '谱面', Guitar], ['original', '原曲', Waveform], ['both', '对照', SpeakerHigh]].map(([value, label, Icon]) =>
          <button type="button" key={value} role="radio" aria-checked={source === value} className={source === value ? 'active' : ''} onClick={() => setSource(value)}><Icon size={14}/>{label}</button>)}
      </div>}
      <span className="tab-sheet-facts">变调夹 {tab.capo} 品 · {Math.round(tab.bpm)} BPM · {tab.bars} 小节 · 从第 {startBar + 1} 小节播放</span>
      {audioUrl && <audio ref={audio} src={audioUrl} preload="auto" onEnded={stop}/>}
    </div>
    <div className="tab-legend" aria-label="图例">
      {Object.entries(ROLE_LABEL).map(([role, label]) => <span key={role} className={`tab-legend-item role-${role}`}><i/>{label}</span>)}
      <span className="tab-legend-item is-marked"><i/>加花</span>
      {strumsByBar.size > 0 && <span className="tab-strum-legend"><span title={STRUM_LABEL.down}>↓ 下扫</span><span title={STRUM_LABEL.up}>↑ 上扫</span></span>}
      <span className="tab-legend-text">h 击弦 · p 勾弦 · / \ 滑弦 · &lt;12&gt; 泛音 · ~ 揉弦</span>
    </div>
    <div className="tab-rows" aria-label={`${title || ''}六线谱`}>
      {rows.map(row => <div className="tab-row" key={row[0]} style={{'--bars': row.length}}>
        <div className="tab-strings" aria-hidden="true">{LABELS.map(label => <span key={label}>{label}</span>)}</div>
        {row.map(bar => <button type="button" key={bar} data-bar={bar} className={`tab-bar${bar === cursorBar ? ' is-playing' : ''}${bar === startBar ? ' is-start' : ''}`}
          onClick={() => { if (!playing) setStartBar(bar); }} aria-label={`第 ${bar + 1} 小节，和弦 ${tab.chords[bar * 2] || ''} ${tab.chords[bar * 2 + 1] || ''}`}>
          <span className="tab-bar-number">{bar + 1}</span>
          <span className="tab-chords"><span>{tab.chords[bar * 2]}</span>{tab.chords[bar * 2 + 1] !== tab.chords[bar * 2] && <span style={{left: '50%'}}>{tab.chords[bar * 2 + 1]}</span>}</span>
          <span className="tab-lines">{LABELS.map(label => <i key={label}/>)}</span>
          {(strumsByBar.get(bar) || []).map(strum => <span key={`${strum.step}-${strum.direction}`}
            className="tab-strum-arrow" role="img" aria-label={`${STRUM_LABEL[strum.direction]}，${strum.count} 根弦`}
            title={`${STRUM_LABEL[strum.direction]} · 依次扫过 ${strum.count} 根弦`}
            style={{left: `${((strum.step % 16) + 0.5) / 16 * 100}%`}}>{strum.direction === 'down' ? '↓' : '↑'}</span>)}
          {bar === cursorBar && <span className="tab-cursor" style={{left: `${((cursor % 16) + 0.5) / 16 * 100}%`}}/>}
          {(byBar.get(bar) || []).map(cell => <span key={`${cell.step}-${cell.string}`}
            className={`tab-note role-${cell.role}${cell.tech ? ' tech-' + cell.tech : ''}${cell.mark ? ' is-marked' : ''}`}
            style={{left: `${((cell.step % 16) + 0.5) / 16 * 100}%`, top: `calc(var(--tab-top) + ${(cell.string - 1)} * var(--tab-gap))`}}
            title={`${ROLE_LABEL[cell.role]} · ${cell.string} 弦 ${cell.fret} 品${cell.tech ? ' · ' + TECH_LABEL[cell.tech] : ''}${cell.vibrato ? ' · 揉弦' : ''}${cell.mark ? ' · 加花：' + TECH_LABEL[cell.mark] : ''}${STRUM_LABEL[cell.strum] ? ' · ' + STRUM_LABEL[cell.strum] : ''}`}>{cell.text}</span>)}
        </button>)}
      </div>)}
    </div>
  </div>;
}
