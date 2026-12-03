import React from 'react';
import { Fire, Star } from '@phosphor-icons/react';
import { tr } from './language.js';

export function ScoreBadge({badge}) {
  if (!badge) return null;
  const Icon = badge.color === 'purple' ? Star : Fire;
  return <span className={`score-badge ${badge.color}`}><Icon size={12} weight="fill" aria-hidden="true"/>{tr(badge.label)}</span>;
}
