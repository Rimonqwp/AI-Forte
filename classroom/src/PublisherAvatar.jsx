import React from 'react';
import { UserAvatar } from './UserAvatar.jsx';

// The picture of the account that published a score: one's own account as it is now, else the one the catalogue gives.
export function PublisherAvatar({version, user}) {
  const own = version.owned && user && !user.isAnonymous;
  return <UserAvatar className="detail-publisher-avatar" user={own ? user : {photoURL: version.publisherPhoto}} alt=""/>;
}
