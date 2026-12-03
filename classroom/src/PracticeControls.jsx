import { useMotionPresence, useMotionSurface } from './Motion.jsx';
import React, {useEffect, useLayoutEffect, useRef, useState} from 'react';
import {createPortal} from 'react-dom';
import {CaretDown, CaretRight, Check, GameController, Gear, Metronome, Minus, Moon, MusicNote, PianoKeys, Play, Plus, Printer, SpeakerHigh, SpeakerSlash, Stop, Sun} from '@phosphor-icons/react';

function Popover({anchor,open,onClose,onBeforeEscape,dark,side='bottom',align='start',label,children,menu=false,className=''}) {
  const presence=useMotionPresence(open);
  const parentMotion=useMotionSurface('menu');
  const closing=!open||parentMotion['data-motion-state']==='exit';
  const panel=useRef(null);
  const [placement,setPlacement]=useState(null);
  useLayoutEffect(()=>{
    if(!presence.present)return;
    const place=()=>{
      const trigger=anchor.current?.getBoundingClientRect(),popup=panel.current;
      if(!trigger||!popup)return;
      const width=Math.min(popup.offsetWidth,window.innerWidth-24),height=popup.offsetHeight;
      const above=side==='top'||trigger.bottom+height+10>window.innerHeight;
      const rawLeft=align==='center'?trigger.left+trigger.width/2-width/2:trigger.left;
      setPlacement({left:Math.max(12,Math.min(rawLeft,window.innerWidth-width-12)),top:Math.max(12,above?trigger.top-height-8:trigger.bottom+8)});
    };
    place();window.addEventListener('resize',place);window.addEventListener('scroll',place,true);
    const observer=typeof ResizeObserver!=='undefined'&&panel.current?new ResizeObserver(place):null;
    if(observer&&panel.current)observer.observe(panel.current);
    return()=>{window.removeEventListener('resize',place);window.removeEventListener('scroll',place,true);observer?.disconnect();};
  },[presence.present,side,align,anchor]);
  useEffect(()=>{
    if(!open)return;
    panel.current?.querySelector('[aria-checked="true"],input,button')?.focus({preventScroll:true});
    const outside=event=>{if(!anchor.current?.contains(event.target)&&!panel.current?.contains(event.target)&&!event.target?.closest?.('[data-practice-submenu="true"]'))onClose(false);};
    const onEscape=event=>{if(event.key==='Escape'){event.preventDefault();event.stopPropagation();if(onBeforeEscape?.())return;onClose(true);}};
    document.addEventListener('pointerdown',outside,true);
    document.addEventListener('keydown',onEscape,true);
    return()=>{document.removeEventListener('pointerdown',outside,true);document.removeEventListener('keydown',onEscape,true);};
  },[open,anchor,onClose,onBeforeEscape]);
  if(!presence.present)return null;
  return createPortal(<div data-motion={side==='top'?'menu-up':'menu'} data-motion-state={closing?'exit':presence.phase} inert={closing} aria-hidden={closing || undefined} ref={panel} className={`practice-popover ${dark?'practice-popover-dark':''} ${className}`.trim()} role={menu?'menu':'dialog'} aria-label={label} style={{...placement,visibility:placement?'visible':'hidden'}} onKeyDown={event=>{
    if(event.key==='Escape'){event.preventDefault();event.stopPropagation();onClose(true);return;}
    const controls=[...panel.current.querySelectorAll('button:not(:disabled),input')];
    if(menu&&['ArrowDown','ArrowUp','Home','End'].includes(event.key)){
      event.preventDefault();const index=controls.indexOf(document.activeElement);controls[event.key==='Home'?0:event.key==='End'?controls.length-1:(index+(event.key==='ArrowDown'?1:-1)+controls.length)%controls.length]?.focus();
    }
    if(event.key==='Tab'){
      const index=controls.indexOf(document.activeElement);
      if(menu||event.shiftKey&&index===0||!event.shiftKey&&index===controls.length-1){event.preventDefault();event.stopPropagation();onClose(true);}
    }
  }}>{children}</div>,document.body);
}
export function PracticeSelect({id,label,value,options,icon:Icon,dark,openControl,setOpenControl,side}) {
  const trigger=useRef(null),open=openControl===id;
  const close=React.useCallback((restore=false)=>{setOpenControl(null);if(restore)trigger.current?.focus();},[setOpenControl]);
  return <div className={`practice-custom-select practice-select-${id}`}><button ref={trigger} className="practice-select-trigger" aria-label={`${label}：${value}`} aria-haspopup="menu" aria-expanded={open} onClick={()=>setOpenControl(open?null:id)} onKeyDown={event=>{
    if(['ArrowDown','ArrowUp'].includes(event.key)){event.preventDefault();setOpenControl(id);}
    if(open&&event.key==='Escape'){event.preventDefault();event.stopPropagation();close(true);}
  }}>{Icon&&<Icon size={20}/>}<span>{value}</span><CaretDown size={13}/></button><Popover anchor={trigger} open={open} onClose={close} dark={dark} side={side} label={label} menu><p className="practice-popover-title">{label}</p>{options.map(option=><button type="button" key={option.value} role="menuitemradio" aria-checked={value===option.value} className="practice-menu-option" onClick={()=>{option.onSelect();close(true);}}><span><strong>{option.value}</strong>{option.description&&<small>{option.description}</small>}</span>{value===option.value&&<Check size={17}/>}</button>)}</Popover></div>;
}
export function PracticeMetronome({bpm,onChange,enabled,onToggle,dark,openControl,setOpenControl}) {
  const trigger=useRef(null),panelWheel=useRef(null),open=openControl==='metronome';
  const close=React.useCallback((restore=false)=>{setOpenControl(null);if(restore)trigger.current?.focus();},[setOpenControl]);
  const adjust=delta=>onChange(Math.max(40,Math.min(180,bpm+delta)));
  useEffect(()=>{
    const element=trigger.current;
    const wheel=event=>{if(!event.deltaY)return;event.preventDefault();adjust(event.deltaY<0?1:-1);};
    element.addEventListener('wheel',wheel,{passive:false});
    return()=>element.removeEventListener('wheel',wheel);
  },[bpm,onChange]);
  useEffect(()=>{
    if(!open)return;const element=panelWheel.current;
    const wheel=event=>{if(!event.deltaY)return;event.preventDefault();adjust(event.deltaY<0?1:-1);};
    element?.addEventListener('wheel',wheel,{passive:false});return()=>element?.removeEventListener('wheel',wheel);
  },[open,bpm,onChange]);
  return <div className="practice-metronome practice-metronome-custom"><button ref={trigger} aria-label="节拍器设置" aria-haspopup="dialog" aria-expanded={open} className={enabled?'enabled':''} onClick={()=>setOpenControl(open?null:'metronome')} onKeyDown={event=>{if(open&&event.key==='Escape'){event.preventDefault();event.stopPropagation();close(true);}}}><Metronome size={27}/><span>节拍器<small>♩ = {bpm}</small></span><CaretDown size={12}/></button><Popover anchor={trigger} open={open} onClose={close} dark={dark} side="top" label="节拍器设置"><div ref={panelWheel} className="practice-metronome-panel"><div className="practice-popover-title">节拍器 <span>40–180 BPM</span></div><div className="practice-bpm-adjust"><button aria-label="降低节拍速度" disabled={bpm<=40} onClick={()=>adjust(-1)}><Minus size={18}/></button><div><output aria-live="polite">{bpm}</output><span>BPM</span></div><button aria-label="提高节拍速度" disabled={bpm>=180} onClick={()=>adjust(1)}><Plus size={18}/></button></div><input type="range" aria-label="节拍速度" min="40" max="180" step="1" value={bpm} onChange={event=>onChange(Number(event.target.value))}/><div className="practice-bpm-limits"><span>慢 · 40</span><span>快 · 180</span></div><p className="practice-wheel-tip">悬停后滚动鼠标滚轮，逐拍微调</p><button className="practice-metronome-toggle" aria-pressed={enabled} onClick={onToggle}>{enabled?<Stop size={16} weight="fill"/>:<Play size={16} weight="fill"/>}{enabled?'停止节拍器':'开启节拍器'}</button></div></Popover></div>;
}
export function PracticeSettings({
  mode, onModeChange,
  keys, selectedKey, onKeyChange,
  piano, hands, handsOptions, onHandsChange,
  zoom, onZoomChange,
  auto, onAutoChange,
  dark, onDarkChange,
  muteAll, onMuteAllChange,
  instrumentVolume, onInstrumentVolumeChange,
  instrumentMuted, onInstrumentMuteToggle,
  metroVolume, onMetroVolumeChange,
  metroMuted, onMetroMuteToggle,
  bpm, onBpmChange,
  metroEnabled, onMetroToggle,
  onPrint,
  openControl, setOpenControl,
}) {
  const trigger=useRef(null),keyTrigger=useRef(null),keyMenuRef=useRef(null),open=openControl==='settings';
  const [keyMenuOpen,setKeyMenuOpen]=useState(false);
  const [keyPlacement,setKeyPlacement]=useState(null);
  const close=React.useCallback((restore=false)=>{setKeyMenuOpen(false);setOpenControl(null);if(restore)trigger.current?.focus();},[setOpenControl]);
  const handleBeforeEscape=React.useCallback(()=>{if(!keyMenuOpen)return false;setKeyMenuOpen(false);keyTrigger.current?.focus();return true;},[keyMenuOpen]);
  useEffect(()=>{if(!open)setKeyMenuOpen(false);},[open]);
  useLayoutEffect(()=>{
    if(!open||!keyMenuOpen)return;
    const placeSubmenu=()=>{
      const row=keyTrigger.current?.getBoundingClientRect();
      const parent=keyTrigger.current?.closest('.practice-popover')?.getBoundingClientRect();
      const menu=keyMenuRef.current;
      if(!row||!parent||!menu)return;
      const width=menu.offsetWidth||216,height=menu.offsetHeight||240;
      const fitsRight=parent.right+8+width<=window.innerWidth-12;
      const left=fitsRight?parent.right+8:Math.max(12,parent.left-width-8);
      const top=Math.max(12,Math.min(row.top-10,window.innerHeight-height-12));
      setKeyPlacement({left,top});
    };
    placeSubmenu();
    window.addEventListener('resize',placeSubmenu);
    return()=>window.removeEventListener('resize',placeSubmenu);
  },[open,keyMenuOpen]);
  const sortedKeys=React.useMemo(()=>keys?[...keys].sort((a,b)=>(a.capo??99)-(b.capo??99)):[], [keys]);
  return <div className="practice-settings-control">
    <button ref={trigger} type="button" className={`practice-settings-btn${open?' active':''}`} aria-label="练习设置" aria-haspopup="dialog" aria-expanded={open} onClick={()=>setOpenControl(open?null:'settings')} onKeyDown={event=>{if(open&&event.key==='Escape'){event.preventDefault();event.stopPropagation();close(true);}}}>
      <Gear size={20}/><span>设置</span>
    </button>
    <Popover anchor={trigger} open={open} onClose={close} onBeforeEscape={handleBeforeEscape} dark={dark} side="top" align="center" label="练习设置" className="practice-settings-popover">
      <div className="practice-settings-panel">
        <div className="practice-popover-title">练习设置</div>
        <div className="practice-settings-group">
          <span className="practice-settings-label"><GameController size={15}/>练习模式</span>
          <div className="practice-settings-pills" role="group" aria-label="练习模式">
            {['跟弹练习','自由练习'].map(value=>(
              <button key={value} type="button" aria-pressed={mode===value} className={mode===value?'is-active':''} onClick={()=>onModeChange(value)}>{value}</button>
            ))}
          </div>
        </div>
        {piano&&handsOptions&&(
          <div className="practice-settings-group">
            <span className="practice-settings-label"><PianoKeys size={15}/>试听声部</span>
            <div className="practice-settings-pills" role="group" aria-label="试听声部">
              {Object.entries(handsOptions).map(([key,label])=>(
                <button key={key} type="button" aria-pressed={(hands||'RL')===key} className={(hands||'RL')===key?'is-active':''} onClick={()=>onHandsChange(key)}>{label}</button>
              ))}
            </div>
          </div>
        )}
        {sortedKeys.length>1&&(
          <div className="practice-settings-key-wrap">
            <div className="practice-settings-row">
              <span className="practice-settings-label"><MusicNote size={15}/>转调</span>
              <button ref={keyTrigger} type="button" className={`practice-settings-key-trigger${keyMenuOpen?' is-open':''}`} aria-haspopup="menu" aria-expanded={keyMenuOpen} onClick={()=>setKeyMenuOpen(v=>!v)}>
                <strong>{selectedKey?.key} 调</strong>
                <small>{selectedKey?.capo===0?'无变调夹':`变调夹 ${selectedKey?.capo} 品`}</small>
                <CaretRight size={13}/>
              </button>
            </div>
            {open&&keyMenuOpen&&createPortal(
              <div ref={keyMenuRef} data-practice-submenu="true" className={`practice-popover practice-settings-key-submenu ${dark?'practice-popover-dark':''}`.trim()} role="menu" aria-label="选择调式" style={{...keyPlacement,visibility:keyPlacement?'visible':'hidden'}}>
                <p className="practice-popover-title">转调</p>
                <div className="practice-settings-key-list">
                  {sortedKeys.map(option=>{
                    const active=option.offset===selectedKey?.offset;
                    const desc=`${option.offset===0?'谱面原调 · ':''}${option.capo===0?'不使用变调夹':`变调夹 ${option.capo} 品`}`;
                    return <button key={option.offset} type="button" role="menuitemradio" aria-checked={active} className={`practice-menu-option practice-key-option${active?' is-active':''}`} onClick={()=>{onKeyChange(option);setKeyMenuOpen(false);keyTrigger.current?.focus();}}>
                      <span><strong>{option.key} 调</strong><small>{desc}</small></span>
                      {active&&<Check size={16}/>}
                    </button>;
                  })}
                </div>
              </div>,
              document.body
            )}
          </div>
        )}
        <div className="practice-settings-group practice-tracks-group">
          <div className="practice-tracks-head">
            <span className="practice-settings-label"><SpeakerHigh size={15}/>音轨</span>
            <button type="button" className="practice-tracks-mute-all" role="switch" aria-checked={muteAll} onClick={()=>onMuteAllChange(!muteAll)}>
              <span>全部静音</span>
              <span className={`practice-switch ${muteAll?'on':''}`}/>
            </button>
          </div>
          <div className="practice-track-row">
            <span className="practice-track-name">{piano?'钢琴':'吉他'}</span>
            <input type="range" className="practice-track-slider" aria-label={piano?'钢琴音量':'吉他音量'} min="0" max="100" step="1" value={muteAll||instrumentMuted?0:instrumentVolume} onChange={event=>onInstrumentVolumeChange(Number(event.target.value))}/>
            <button type="button" className="practice-track-mute-btn" aria-label={muteAll||instrumentMuted?`取消静音${piano?'钢琴':'吉他'}`:`静音${piano?'钢琴':'吉他'}`} aria-pressed={muteAll||instrumentMuted} onClick={onInstrumentMuteToggle}>
              {muteAll||instrumentMuted||instrumentVolume===0?<SpeakerSlash size={17}/>:<SpeakerHigh size={17}/>}
            </button>
          </div>
          <div className="practice-track-row">
            <span className="practice-track-name">节拍器</span>
            <input type="range" className="practice-track-slider" aria-label="节拍器音量" min="0" max="100" step="1" value={muteAll||metroMuted?0:metroVolume} onChange={event=>onMetroVolumeChange(Number(event.target.value))}/>
            <button type="button" className="practice-track-mute-btn" aria-label={muteAll||metroMuted?'取消静音节拍器':'静音节拍器'} aria-pressed={muteAll||metroMuted} onClick={onMetroMuteToggle}>
              {muteAll||metroMuted||metroVolume===0?<SpeakerSlash size={17}/>:<SpeakerHigh size={17}/>}
            </button>
          </div>
        </div>
        <div className="practice-settings-row practice-settings-metro-row">
          <span className="practice-settings-label"><Metronome size={15}/>节拍器</span>
          <div className="practice-settings-metro-controls">
            <div className="practice-settings-zoom practice-settings-bpm">
              <button type="button" aria-label="降低节拍速度" disabled={bpm<=40} onClick={()=>onBpmChange(Math.max(40,bpm-1))}><Minus size={13}/></button>
              <output aria-live="polite">♩ {bpm}</output>
              <button type="button" aria-label="提高节拍速度" disabled={bpm>=180} onClick={()=>onBpmChange(Math.min(180,bpm+1))}><Plus size={13}/></button>
            </div>
            <button type="button" className="practice-settings-metro-switch" role="switch" aria-label="节拍器开关" aria-checked={metroEnabled} onClick={onMetroToggle}>
              <span className={`practice-switch ${metroEnabled?'on':''}`}/>
            </button>
          </div>
        </div>
        <div className="practice-settings-row">
          <span className="practice-settings-label">谱面缩放</span>
          <div className="practice-settings-zoom">
            <button type="button" aria-label="缩小谱面" disabled={zoom<=70} onClick={()=>onZoomChange(zoom-10)}><Minus size={14}/></button>
            <output>{zoom}%</output>
            <button type="button" aria-label="放大谱面" disabled={zoom>=150} onClick={()=>onZoomChange(zoom+10)}><Plus size={14}/></button>
          </div>
        </div>
        <button type="button" className="practice-settings-switch-row" role="switch" aria-checked={auto} onClick={()=>onAutoChange(!auto)}>
          <span className="practice-settings-label"><Play size={14} weight="fill"/>自动滚谱</span>
          <span className={`practice-switch ${auto?'on':''}`}/>
        </button>
        <button type="button" className="practice-settings-switch-row" role="switch" aria-checked={dark} onClick={()=>onDarkChange(!dark)}>
          <span className="practice-settings-label">{dark?<Sun size={15}/>:<Moon size={15} weight="fill"/>}夜间模式</span>
          <span className={`practice-switch ${dark?'on':''}`}/>
        </button>
        <button type="button" className="practice-settings-print" onClick={()=>{close(false);onPrint();}}>
          <Printer size={16}/>打印乐谱
        </button>
      </div>
    </Popover>
  </div>;
}
