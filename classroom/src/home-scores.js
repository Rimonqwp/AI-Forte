// Popular scores on the home page: songs people actually published, most practised first.
export function popularSongs(songs) {
  return songs.filter(song => !song.demo)
    .sort((a, b) => (b.totalPracticeCount || 0) - (a.totalPracticeCount || 0) || (b.position || 0) - (a.position || 0));
}

// A filter is either a score type (五线谱) or an instrument (吉他, listed as 吉他谱).
export function matchesScoreFilter(song, filter) {
  return filter === '全部' || song.instrument === filter
    || (song.types || []).some(type => type === filter || type === filter + '谱');
}

// Trending searches start once the catalogue holds enough published songs, and list the ones
// practised and saved most. A song nobody has practised or saved is not trending.
export const HOT_SEARCH_MIN_SONGS = 10;
export const HOT_SEARCH_LIMIT = 5;
const activity = song => (song.totalPracticeCount || 0) + (song.favoriteCount || 0);
export function hotSearches(songs) {
  const published = songs.filter(song => !song.demo);
  if (published.length < HOT_SEARCH_MIN_SONGS) return [];
  const titles = published.filter(song => activity(song) > 0)
    .sort((a, b) => activity(b) - activity(a) || (b.position || 0) - (a.position || 0)).map(song => song.title);
  return [...new Set(titles)].slice(0, HOT_SEARCH_LIMIT);
}
