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
