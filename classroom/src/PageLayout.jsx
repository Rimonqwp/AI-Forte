import React, { createContext, useContext, useLayoutEffect, useState } from 'react';
import { ClassroomHeader } from './ClassroomHeader.jsx';
import { useCloudState, localDay } from './useCloudState.js';

const HeaderContext = createContext(null);

// Keep one header outside the changing page. Each route supplies its existing
// callbacks, so menus and focus survive while only the content fades.
export function PageLayout({ children, headerInert = false }) {
  const [header, setHeader] = useState(null);
  return <HeaderContext.Provider value={setHeader}>
    <div className="classroom-navigation" inert={headerInert ? true : undefined}>{header}</div>
    {children}
  </HeaderContext.Provider>;
}

export function PageHeader({ children }) {
  const setHeader = useContext(HeaderContext);
  useLayoutEffect(() => { setHeader?.(children); }, [setHeader, children]);
  // Keep the outgoing header until the next route supplies its callbacks.
  return setHeader ? null : children;
}

// Loading and unavailable routes must not retain handlers from an unmounted page.
export function RouteFallbackHeader() {
  const [saved] = useCloudState('favorites', []);
  const [checkins, setCheckins] = useCloudState('checkins', []);
  const home = () => { window.location.hash = ''; };
  const pending = (action, value) => {
    sessionStorage.setItem('classroom.pendingHomeAction', JSON.stringify({ action, value }));
    home();
  };
  return <PageHeader><ClassroomHeader assets={import.meta.env.BASE_URL + 'assets/'}
    isSearchPage={window.location.hash.startsWith('#scores') || window.location.hash.startsWith('#song?')}
    savedCount={saved.length} checkedIn={checkins.includes(localDay())}
    onHome={home} onResults={text => { window.location.hash = 'scores?q=' + encodeURIComponent(text || ''); }}
    onCommunity={() => pending('community')} onOpen={value => pending('open', value)}
    onCheckIn={() => setCheckins(items => [...new Set([...items, localDay()])].slice(-1000))}/></PageHeader>;
}
