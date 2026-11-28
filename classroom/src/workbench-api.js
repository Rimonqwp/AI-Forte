// Local transcription workbench (workbench/main.py on 127.0.0.1:8010, proxied by Vite).
const base = import.meta.env.VITE_WORKBENCH_API_BASE || '/api/workbench';

export async function workbenchRequest(path, options = {}) {
  let response;
  try {
    response = await fetch(base + path, {...options, headers: {'Content-Type': 'application/json', ...options.headers}});
  } catch {
    throw Object.assign(new Error('连接不到本机工作台服务，请先运行 scripts/start_workbench.sh。'), {offline: true});
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = Array.isArray(data?.detail) ? data.detail.map(item => item.msg).join('；') : data?.detail;
    const offline = response.status >= 500 && !data;
    throw Object.assign(new Error(offline ? '连接不到本机工作台服务，请先运行 scripts/start_workbench.sh。' : detail || '工作台暂时不可用，请稍后重试。'), {status: response.status, offline});
  }
  return data;
}

export const workbenchFile = (jobId, name) => `${base}/jobs/${encodeURIComponent(jobId)}/files/${name}`;

// Song files downloaded from music apps. Encrypted app formats (.kgma, .ncm, .qmcflac …) are refused by the service with a hint.
export const AUDIO_ACCEPT = 'audio/*,.mp3,.flac,.m4a,.aac,.wav,.ogg,.opus,.wma,.ape,.aiff,.alac,.kgma,.kgm,.ncm';

export function uploadAudio(file, onProgress = () => {}) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open('POST', `${base}/uploads?filename=${encodeURIComponent(file.name)}`);
    request.setRequestHeader('Content-Type', 'application/octet-stream');
    request.upload.onprogress = event => { if (event.lengthComputable) onProgress(event.loaded / event.total); };
    request.onload = () => {
      let data = null;
      try { data = JSON.parse(request.responseText); } catch { /* Not JSON: the service is down behind the proxy. */ }
      if (request.status >= 200 && request.status < 300 && data) { resolve(data); return; }
      const offline = request.status >= 500 && !data;
      reject(Object.assign(new Error(offline ? '连接不到本机工作台服务，请先运行 scripts/start_workbench.sh。' : data?.detail || '上传失败，请稍后重试。'), {status: request.status, offline}));
    };
    request.onerror = () => reject(Object.assign(new Error('连接不到本机工作台服务，请先运行 scripts/start_workbench.sh。'), {offline: true}));
    request.send(file);
  });
}

export const isUpload = video => video?.source === 'upload';
// Uploaded songs keep their embedded album art on this machine; YouTube covers are hot-linked.
export const videoCover = video => isUpload(video) ? (video.has_cover ? `${base}/uploads/${encodeURIComponent(video.upload_id)}/cover` : '') : video?.thumbnail || '';

export function youtubeId(text) {
  try {
    const url = new URL(text.trim());
    const host = url.hostname.toLowerCase().replace(/^www\.|^m\.|^music\./, '');
    if (host === 'youtu.be') return url.pathname.split('/')[1]?.match(/^[\w-]{11}$/)?.[0] || null;
    if (host !== 'youtube.com') return null;
    if (url.pathname === '/watch') return url.searchParams.get('v')?.match(/^[\w-]{11}$/)?.[0] || null;
    const [kind, id] = url.pathname.split('/').filter(Boolean);
    return ['shorts', 'live', 'embed'].includes(kind) && /^[\w-]{11}$/.test(id || '') ? id : null;
  } catch {
    return null;
  }
}

export const openWorkbench = url => { window.location.hash = 'workbench?url=' + encodeURIComponent(url.trim()); };

export const DEVICE_NAMES = {mac: '本机 Mac', gpu: 'RTX 4060 Ti', cloud: '云 GPU', gcp: 'Google Cloud GPU'};

export const MODEL_NAMES = {
  'muscriptor-large': 'MuScriptor Large',
  dettato: 'Dettato',
  'claude-opus-5-5': 'Claude Opus 5.5',
  'gemini-4-argon': 'Gemini 4 Argon',
  'gemini-4-carbon': 'Gemini 4 Carbon',
  'gemini-4-hydrogen': 'Gemini 4 Hydrogen',
  rules: '规则加花',
};
