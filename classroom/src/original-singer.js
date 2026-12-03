const same = value => String(value || '').normalize('NFKC').toLocaleLowerCase().replace(/\s+/g, '');

// Who sang the song first, when the recording is somebody else's cover of it; empty for an original recording.
export function originalSinger(artist, original) {
  const name = String(original || '').trim();
  return same(name) === same(artist) ? '' : name;
}

// The credit lines of a published song: one singer, or the cover's singer and the original one.
export function singerCredits(song) {
  const original = originalSinger(song.artist, song.source?.original_artist);
  return original ? [['演唱', song.artist], ['原唱', original]] : [['原唱', song.artist]];
}
