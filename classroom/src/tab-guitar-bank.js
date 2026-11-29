import metadata from '../../app/static/guitar/samples.json';
import pcmUrl from '../../app/static/guitar/samples.pcm?url';
import {createGuitarBank} from './tab-guitar.js';

// Reuse the repository's CC0 Meta Nylon Guitar recordings, bundled by Vite for
// both local preview and hosted builds. See app/static/guitar/LICENSE.
let pending;
export function loadGuitarBank() {
  pending ||= fetch(pcmUrl).then(async response => {
    if (!response.ok) throw new Error('吉他采样加载失败');
    return createGuitarBank(metadata, await response.arrayBuffer());
  }).catch(error => {
    pending = null; // The next click can retry after a network failure.
    throw error;
  });
  return pending;
}
