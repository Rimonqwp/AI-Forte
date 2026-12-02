import React, { useEffect, useRef, useState } from 'react';
import { Star } from '@phosphor-icons/react';
import { useAccount } from './account-context.js';
import { contentRequest, writeContent } from './content-api.js';
import { ratingPath, updateScoreRating } from './score-metrics.js';

export function ScoreRatingControl({songId, versionId, rating, ratingCount}) {
  const {user, openLogin} = useAccount();
  const signedIn = Boolean(user && !user.isAnonymous);
  const [opened, setOpened] = useState(false);
  const [value, setValue] = useState('');
  const [saved, setSaved] = useState(null);
  const [ready, setReady] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const root = useRef(null);
  const trigger = useRef(null);
  const path = ratingPath(songId, versionId);
  const label = versionId === undefined ? '歌曲评分' : '版本评分';

  useEffect(() => {
    if (!opened || !signedIn) return undefined;
    const controller = new AbortController();
    setReady(false);
    setError('');
    contentRequest(path, {signal: controller.signal}).then(data => {
      if (controller.signal.aborted) return;
      setSaved(data.myRating);
      setValue(data.myRating === null ? '' : String(data.myRating));
      setReady(true);
      updateScoreRating(songId, versionId, data);
    }).catch(failure => { if (!controller.signal.aborted) setError(failure.message); });
    return () => controller.abort();
  }, [opened, signedIn, user?.uid, path, songId, versionId]);

  useEffect(() => {
    if (!opened) return undefined;
    const outside = event => { if (!root.current?.contains(event.target)) setOpened(false); };
    document.addEventListener('pointerdown', outside);
    return () => document.removeEventListener('pointerdown', outside);
  }, [opened]);

  const submit = async event => {
    event.preventDefault();
    setPending(true);
    setError('');
    try {
      const data = await writeContent(path, 'PUT', {value: value === '' ? null : Number(value)});
      updateScoreRating(songId, versionId, data);
      setOpened(false);
      trigger.current?.focus();
    } catch (failure) {
      setError(failure.message);
    } finally {
      setPending(false);
    }
  };
  const text = ratingCount ? `${rating.toFixed(1)} 分 · ${ratingCount} 人` : '暂无评分';
  return <div ref={root} className="detail-score-rating" onClick={event => event.stopPropagation()} onKeyDown={event => {
    if (opened && event.key === 'Escape') {
      event.stopPropagation();
      setOpened(false);
      trigger.current?.focus();
    }
  }}>
    <button ref={trigger} type="button" className="detail-score-rating-trigger" aria-expanded={opened && signedIn} aria-label={`${label}，${text}`} onClick={() => {
      if (!signedIn) { openLogin(); return; }
      setOpened(previous => !previous);
    }}><Star size={15} weight="fill" aria-hidden="true"/>{text}</button>
    {opened && signedIn && <form className="detail-rating-popover" aria-label={label} onSubmit={submit}>
      {ready && <>
        <label>我的评分<select value={value} onChange={event => setValue(event.target.value)} disabled={pending}>
          <option value="">{saved === null ? '选择星数' : '撤回评分'}</option>
          {[5, 4, 3, 2, 1].map(stars => <option key={stars} value={stars}>{stars} 星</option>)}
        </select></label>
        <button type="submit" disabled={pending || (value === '' ? null : Number(value)) === saved}>{pending ? '正在保存…' : '保存评分'}</button>
      </>}
      {!ready && !error && <span role="status">正在读取评分…</span>}
      {error && <span role="alert">{error}</span>}
    </form>}
  </div>;
}
