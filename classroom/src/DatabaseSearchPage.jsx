import React, { useState } from 'react';
import { ClassroomHeader } from './ClassroomHeader.jsx';
import { PageHeader } from './PageLayout.jsx';
import { ClassroomFooter } from './ClassroomFooter.jsx';
import { SearchBanner } from './SearchBanner.jsx';
import { DatabaseSearchResults } from './DatabaseSearchResults.jsx';
import { useCatalog } from './useCatalog.js';
import { useCloudState, localDay } from './useCloudState.js';
import { LinkSearchResults } from './LinkSearchResults.jsx';
import { searchLink, youtubeId } from './workbench-api.js';

export function DatabaseSearchPage({hash}) {
  const {songs} = useCatalog();
  const [saved, setSaved] = useCloudState('favorites', []);
  const [checkins, setCheckins] = useCloudState('checkins', []);
  const [resetKey, setResetKey] = useState(0);
  const term = new URLSearchParams(hash.split('?')[1]).get('q') || '';
  const home = () => {window.location.hash = '';};
  const search = (text = '') => {if (!text.trim()) setResetKey(value => value + 1); window.location.hash = 'scores?q=' + encodeURIComponent(text.trim());};
  const open = value => {
    if (value.song) {
      sessionStorage.setItem('classroom.lastScoreSearch', window.location.hash);
      if (value.type === 'version') window.location.hash = 'song?' + new URLSearchParams({id: value.song.id, version: value.versionId});
      else if (value.type === 'practice') window.dispatchEvent(new CustomEvent('classroom:open-song', {detail: {id: value.song.id}}));
      else window.location.hash = 'song?id=' + encodeURIComponent(value.song.id);
    } else {
      sessionStorage.setItem('classroom.pendingHomeAction', JSON.stringify({action:'open', value}));
      home();
    }
  };
  const community = category => {sessionStorage.setItem('classroom.pendingHomeAction', JSON.stringify({action:'community', value:category})); home();};
  return <>
    <PageHeader>
    <ClassroomHeader assets={import.meta.env.BASE_URL + 'assets/'} isSearchPage savedCount={saved.length} onHome={home} onResults={search} onCommunity={community} onOpen={open} checkedIn={checkins.includes(localDay())} onCheckIn={() => setCheckins(items => [...new Set([...items, localDay()])].slice(-1000))}/>
    </PageHeader>
    <SearchBanner term={term} locationHash={hash} songs={songs} onSearch={search} onLink={searchLink}/>
    {youtubeId(term) ? <LinkSearchResults key={youtubeId(term)} link={term} saved={saved} onSave={id => setSaved(items => items.includes(id) ? items.filter(item => item !== id) : [...items, id])} onOpen={open}/>
    : <DatabaseSearchResults term={term} resetKey={resetKey} saved={saved} onSave={id => setSaved(items => items.includes(id) ? items.filter(item => item !== id) : [...items, id])} onOpen={open}/>}
    <ClassroomFooter onOpen={open} onScores={()=>document.querySelector('.database-search')?.scrollIntoView({behavior:'smooth'})} onCommunity={community}/>
  </>;
}
