// The name an account shows to others: the one it chose, else the one its sign-in provider gives. Never its email address.
export const publicAccountName = user => [user?.displayName, ...(user?.providerData || []).map(item => item?.displayName)]
  .map(name => name?.trim()).find(name => name && !name.includes('@')) || '';

// Who published a score. Publishers see their own account as it is now; everyone else sees what the catalogue records.
export const publisherLabel = (version, user) => version.owned && user && !user.isAnonymous && publicAccountName(user)
  || version.publisherName || version.author;
