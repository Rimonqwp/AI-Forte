import React, { useEffect, useRef } from 'react';
import { measures, rowAbc } from './piano-abc.js';
import './piano-score.css';

// The first bars of a piano score, drawn small for the song page.
export function PianoPreview({score, bars}) {
  const host = useRef(null);
  useEffect(() => {
    let active = true;
    import('abcjs').then(({default: ABCJS}) => {
      if (!active || !host.current) return;
      const hands = {R: measures(score, 'R'), L: measures(score, 'L')};
      ABCJS.renderAbc(host.current, rowAbc(score, hands, 0, Math.min(bars, score.bars)), {
        responsive: 'resize', staffwidth: 620, paddingtop: 0, paddingbottom: 0, paddingleft: 0, paddingright: 0, format: {stretchlast: 1, staffsep: 20},
      });
    }).catch(() => {});
    return () => { active = false; };
  }, [score, bars]);
  return <span className="detail-piano-preview" ref={host} aria-hidden="true"/>;
}
