import React, { useEffect, useState } from 'react';
import { EnvelopeSimple, Phone } from '@phosphor-icons/react';
import { resolveUserAvatar } from './user-avatar.js';
import './user-avatar.css';

const defaultAssets = `${import.meta.env.BASE_URL}assets/`;

/**
 * Unified user avatar component used across headers, settings, workbench, and discussions.
 * Shows custom/provider photo when available; falls back to an email-login badge for email accounts.
 */
export function UserAvatar({ user, src, className = '', alt = '', assets = defaultAssets }) {
  const effectiveUser = src !== undefined ? { ...user, photoURL: src } : user;
  const { photo, fallbackType, fallbackSrc } = resolveUserAvatar(effectiveUser, assets);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
  }, [photo]);

  if (photo && !failed) {
    return (
      <img
        className={className || undefined}
        src={photo}
        alt={alt}
        referrerPolicy="no-referrer"
        onError={() => setFailed(true)}
      />
    );
  }

  if (fallbackType === 'email' || fallbackType === 'phone') {
    const Icon = fallbackType === 'email' ? EnvelopeSimple : Phone;
    const classes = ['user-avatar-badge', `is-${fallbackType}`, className].filter(Boolean).join(' ');
    return (
      <span
        className={classes}
        role={alt ? 'img' : undefined}
        aria-label={alt || undefined}
        aria-hidden={alt ? undefined : true}
      >
        <Icon weight="duotone" aria-hidden="true" />
      </span>
    );
  }

  return <img className={className || undefined} src={fallbackSrc} alt={alt} />;
}
