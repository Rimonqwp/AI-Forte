/**
 * Resolve the user's avatar source and fallback presentation.
 * Priority: explicit/custom photoURL -> provider photoURL -> login-method fallback.
 */
export function resolveUserAvatar(user, assets = `${import.meta.env?.BASE_URL || '/'}assets/`) {
  const photo = user?.photoURL || user?.providerData?.find(item => item?.photoURL)?.photoURL || '';
  const providers = (user?.providerData || []).map(item => item?.providerId).filter(Boolean);
  const hasGoogle = providers.includes('google.com');
  const hasPassword = providers.includes('password');
  const hasPhone = providers.includes('phone');
  const emailLogin = hasPassword || (!hasGoogle && !hasPhone && Boolean(user?.email));
  const phoneLogin = !emailLogin && hasPhone && !hasGoogle;

  return {
    photo,
    fallbackType: emailLogin ? 'email' : phoneLogin ? 'phone' : 'default',
    fallbackSrc: `${assets}avatar-musician.png`,
  };
}
