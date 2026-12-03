// How much a song is used: practice openings plus the accounts that saved it.
const activity = song => (song.totalPracticeCount || 0) + (song.favoriteCount || 0);
const byActivity = (a, b) => activity(b) - activity(a) || (b.position || 0) - (a.position || 0);

// Popular scores on the home page: songs people actually published, most used first.
export function popularSongs(songs) {
  return songs.filter(song => !song.demo).sort(byActivity);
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
export function hotSongs(songs) {
  const published = popularSongs(songs);
  if (published.length < HOT_SEARCH_MIN_SONGS) return [];
  const ranked = published.filter(song => activity(song) > 0);
  return ranked.filter((song, index) => ranked.findIndex(item => item.title === song.title) === index).slice(0, HOT_SEARCH_LIMIT);
}

export const hotSearches = songs => hotSongs(songs).map(song => song.title);

// The tag on a score card: the songs listed as trending are 热门; nothing else is, whatever the record says.
export function songBadge(song, hot) {
  if (hot.some(item => item.id === song.id)) return {label: '热门', color: 'coral'};
  return song.badge && song.badge !== '热门' ? {label: song.badge, color: song.color || 'purple'} : null;
}
