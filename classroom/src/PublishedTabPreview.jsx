import React from 'react';
import { CaretDown } from '@phosphor-icons/react';
import { tabKeys, usePublishedTab } from './published-tab.js';

const strings = ['e', 'B', 'G', 'D', 'A', 'E'];
const stepsPerBar = 16;
const previewBarLimit = 2;

export function VersionKeys({songId, version}) {
  const {score} = usePublishedTab(songId, version.id);
  const keys = tabKeys(version.key, score?.body);
  if (keys.length < 2) return <span className="detail-key-original">{version.key} 调</span>;
  const previewKeys = keys.slice(0, 3).map(option => option.key);
  if (keys.length > previewKeys.length) previewKeys.push('…');
  return <details className="detail-key-options">
    <summary>
      <span>可转 {keys.length} 调</span>
      <span className="detail-key-examples">{previewKeys.join(' / ')}</span>
      <CaretDown size={12} aria-hidden="true"/>
    </summary>
    <div className="detail-key-popover">
      {keys.map(option => <span key={option.offset} title={`变调夹 ${option.capo} 品`}>{option.key}{option.offset === 0 && '（谱面调）'}</span>)}
    </div>
  </details>;
}

export function PublishedTabPreview({songId, versionId, onOpen}) {
  const {score, error} = usePublishedTab(songId, versionId);
  const tab = score?.body;
  const bars = Array.from({length: Math.min(tab?.bars || 0, previewBarLimit)}, () => []);
  for (const event of tab?.events || []) {
    bars[Math.floor(event.step / stepsPerBar)]?.push(event);
  }
  const label = tab ? `前 ${bars.length} 小节` : error ? '打开六线谱' : '正在加载六线谱';
  return <button type="button" className="detail-tab-preview" onClick={onOpen} aria-label={`${label}，打开完整六线谱`}>
    <span className="detail-tab-caption"><span>{label}</span>{tab && <span>查看完整六线谱</span>}</span>
    {!!bars.length && <span className="detail-tab-preview-body" aria-hidden="true">
      <span className="detail-tab-strings">{strings.map((name, index) => <span key={index}>{name}</span>)}</span>
      <span className="detail-tab-bars">
        {bars.map((events, bar) => <span className="detail-tab-bar" key={bar}>
          <span className="detail-tab-bar-number">{bar + 1}</span>
          {strings.map((_, index) => <span className="detail-tab-line" key={index} style={{'--string': index}}/>)}
          {events.map((event, index) => <span className="detail-tab-fret" key={index}
            style={{'--string': event.string - 1, '--step': event.step % stepsPerBar}}>
            {event.tech === 'harmonic' ? `‹${event.fret}›` : event.fret}
          </span>)}
        </span>)}
      </span>
    </span>}
  </button>;
}
