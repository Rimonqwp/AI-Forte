// Bundled songs use local cover art; workbench songs use their YouTube thumbnail.
const assets = import.meta.env.BASE_URL + 'assets/';
const remote = /^https:\/\/i\.ytimg\.com\/vi\/[\w-]{11}\/(maxresdefault|hqdefault)\.jpg$/;

export const isRemoteCover = cover => remote.test(cover || '');
export const songCover = song => isRemoteCover(song.cover) ? song.cover : assets + `score-${song.id}.png`;

// maxresdefault is missing for some videos; hqdefault always exists.
export function remoteCoverFallback(event) {
  const image = event.currentTarget;
  if (image.src.endsWith('/maxresdefault.jpg')) { image.src = image.src.replace('/maxresdefault.jpg', '/hqdefault.jpg'); return true; }
  return isRemoteCover(image.src);
}
