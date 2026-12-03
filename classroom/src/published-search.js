const PAGE = 100;

// One page of the published songs that match a search. `request` reads one page from the catalogue service.
// A service that says it filtered is trusted; an older one lists every song, so its pages are read and filtered here.
export async function searchPublished(request, {limit, offset}) {
  const first = await request({limit, offset});
  if (first.published) return {items: first.items, total: first.total};
  const all = [];
  for (;;) {
    const page = await request({limit: PAGE, offset: all.length});
    all.push(...page.items);
    if (!page.items.length || all.length >= page.total) break;
  }
  const songs = all.filter(song => !song.demo);
  return {items: songs.slice(offset, offset + limit), total: songs.length};
}
