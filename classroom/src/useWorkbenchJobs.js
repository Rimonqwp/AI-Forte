import { useEffect, useState } from 'react';
import { workbenchRequest } from './workbench-api.js';

export function useWorkbenchJobs(uid) {
  const [jobs, setJobs] = useState([]);

  useEffect(() => {
    if (!uid) {
      setJobs([]);
      return undefined;
    }
    let cancelled = false;
    const load = () => {
      workbenchRequest(`/jobs?limit=200&owner_uid=${encodeURIComponent(uid)}`)
        .then(data => { if (!cancelled) setJobs(Array.isArray(data?.items) ? data.items : []); })
        .catch(() => { /* Workbench backend may be offline; keep existing list. */ });
    };
    load();
    window.addEventListener('focus', load);
    return () => {
      cancelled = true;
      window.removeEventListener('focus', load);
    };
  }, [uid]);

  return jobs;
}
