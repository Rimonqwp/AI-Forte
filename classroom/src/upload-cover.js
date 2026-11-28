// Catalogue cover for a song published from an uploaded audio file (the catalogue service stores it itself).
import { videoCover } from './workbench-api.js';

const COVER_LIMIT = 400 * 1024;
const loadImage = src => new Promise((resolve, reject) => {
  const image = new Image();
  image.onload = () => resolve(image); image.onerror = reject; image.src = src;
});

const fit = (g, text, width) => {
  if (g.measureText(text).width <= width) return text;
  let chars = [...text];
  while (chars.length > 1 && g.measureText(chars.join('') + '…').width > width) chars.pop();
  return chars.join('') + '…';
};

// The largest title size that fits on one line, else two lines at 44px, the second shortened if needed.
function titleLines(g, title, width) {
  for (let size = 64; size >= 44; size -= 4) {
    g.font = `900 ${size}px "Songti SC", "STSong", serif`;
    if (g.measureText(title).width <= width) return {lines: [title], size};
  }
  const chars = [...title];
  let split = chars.length;
  while (split > 1 && g.measureText(chars.slice(0, split).join('')).width > width) split -= 1;
  const space = chars.slice(0, split + 1).lastIndexOf(' ');
  if (space > split / 2) split = space;  // Latin titles break between words.
  if (chars[split] === ' ') chars.splice(split, 1);
  return {lines: [chars.slice(0, split).join(''), fit(g, chars.slice(split).join(''), width)].filter(Boolean), size: 44};
}

// A 16:9 catalogue cover for an uploaded song: the album art over a blurred copy of itself,
// or a drawn record sleeve with the title when the file has no art. Returned as base64 JPEG.
export async function uploadCover(video, title, artist) {
  const canvas = Object.assign(document.createElement('canvas'), {width: 960, height: 540});
  const g = canvas.getContext('2d');
  const art = videoCover(video) ? await loadImage(videoCover(video)).catch(() => null) : null;
  if (art) {
    const fill = Math.max(960 / art.width, 540 / art.height);
    g.filter = 'blur(28px) brightness(.82) saturate(1.15)';
    g.drawImage(art, (960 - art.width * fill) / 2, (540 - art.height * fill) / 2, art.width * fill, art.height * fill);
    g.filter = 'none';
    const side = 452, fit = Math.min(side / art.width, side / art.height), w = art.width * fit, h = art.height * fit;
    g.shadowColor = '#0006'; g.shadowBlur = 30; g.shadowOffsetY = 10;
    g.drawImage(art, (960 - w) / 2, (540 - h) / 2, w, h);
  } else {
    const background = g.createLinearGradient(0, 0, 960, 540);
    background.addColorStop(0, '#ffe3d2'); background.addColorStop(1, '#f4cfe0');
    g.fillStyle = background; g.fillRect(0, 0, 960, 540);
    g.fillStyle = '#3b2a2c'; g.beginPath(); g.arc(700, 270, 190, 0, Math.PI * 2); g.fill();
    g.strokeStyle = '#ffffff1f'; g.lineWidth = 2;
    for (let r = 70; r < 186; r += 14) { g.beginPath(); g.arc(700, 270, r, 0, Math.PI * 2); g.stroke(); }
    g.fillStyle = '#ef7c67'; g.beginPath(); g.arc(700, 270, 58, 0, Math.PI * 2); g.fill();
    g.fillStyle = '#fff6ee'; g.beginPath(); g.arc(700, 270, 7, 0, Math.PI * 2); g.fill();
    g.fillStyle = '#6a2f24'; g.textBaseline = 'alphabetic';
    const {lines, size} = titleLines(g, title, 420);
    const lineHeight = size * 1.2, top = 270 - (lines.length - 1) * lineHeight / 2 - 8;
    lines.forEach((line, i) => g.fillText(line, 72, top + i * lineHeight));
    g.font = '600 28px "PingFang SC", sans-serif'; g.fillStyle = '#9a5b48';
    g.fillText(fit(g, artist || '吉他指弹', 420), 74, top + (lines.length - 1) * lineHeight + 54);
  }
  for (const quality of [.86, .75, .6, .45]) {
    const data = canvas.toDataURL('image/jpeg', quality).split(',')[1];
    if (data.length * 3 / 4 <= COVER_LIMIT) return data;
  }
  throw new Error('封面图片太大，请换一张封面后再试。');
}
