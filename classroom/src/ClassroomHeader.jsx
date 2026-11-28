import { MotionPresence, useMotionPresence, useCompactNavigation } from './Motion.jsx';
import React, { useEffect, useRef, useState } from 'react';
import { MusicNotes, Globe, Bell, CaretDown, Heart, Check, List, PianoKeys, Guitar, UserCircle, SignOut, GearSix, Sparkle, ChatCircleText, Gift, Info, X, Checks, Trash, ShieldCheck } from '@phosphor-icons/react';
import { useAccount } from './account-context.js';
import { checkAdminAccess, isKnownAdminEmail } from './admin-api.js';
import { languages, setLanguage, tr, useLanguage } from './language.js';
import { BrandIdentity } from './BrandIdentity.jsx';
import { UserAvatar } from './UserAvatar.jsx';
import { useNotifications } from './notifications/useNotifications.js';
import { localize } from './notifications/store.js';
import './classroom-header.css';

export function shortenName(name) {
  const characters = typeof Intl.Segmenter === 'function'
    ? [...new Intl.Segmenter(undefined, { granularity: 'grapheme' }).segment(name)].map(item => item.segment)
    : Array.from(name);
  return characters.length > 4 ? characters.slice(0, 4).join('') + '.....' : name;
}

const notificationIcons = { music: MusicNotes, bell: Bell, heart: Heart, sparkle: Sparkle, guitar: Guitar, chat: ChatCircleText, gift: Gift, info: Info };
const formatNotificationDate = (at, language) => new Date(at).toLocaleDateString(language, { month: 'short', day: 'numeric' });

export function ClassroomHeader({ idPrefix = 'header', userName = '音乐同学', assets, isSearchPage, isAuthPage = false, onHome, onResults, onCommunity, onOpen, checkedIn, onCheckIn, savedCount, onSettings }) {
  const language = useLanguage();
  const account = useAccount();
  const openSettings = onSettings || account.openSettings;
  const signedIn = !isAuthPage && !!account.user && !account.user.isAnonymous;
  const [isAdmin, setIsAdmin] = useState(() => isKnownAdminEmail(account.user));
  useEffect(() => {
    let active = true;
    if (!signedIn) { setIsAdmin(false); return; }
    if (isKnownAdminEmail(account.user)) { setIsAdmin(true); return; }
    checkAdminAccess().then(res => { if (active) setIsAdmin(Boolean(res?.is_admin)); }).catch(() => { if (active) setIsAdmin(false); });
    return () => { active = false; };
  }, [signedIn, account.user?.uid, account.user?.email]);
  const [menu, setMenu] = useState(null);
  const [mobileNav, setMobileNav] = useState(false);
  const navMotion = useMotionPresence(mobileNav);
  const compact = useCompactNavigation();
  const header = useRef(null);
  const profile = useRef(null);
  const course = useRef(null);
  const languageMenu = useRef(null);
  const notifications = useRef(null);
  const inbox = useNotifications(signedIn ? account.user : null);
  const unreadLabel = inbox.unread > 9 ? '9+' : String(inbox.unread);
  const text = value => localize(value, language, tr);
  const runNotificationAction = action => {
    if (!action) return;
    if (action.type === 'scores') onResults('');
    else if (action.type === 'community') onCommunity();
    else if (action.type === 'home') onHome();
    else if (action.type === 'check-in') onCheckIn();
    else if (action.type === 'settings') openSettings(action.section);
    else if (action.type === 'link') {
      if (action.href.startsWith('https://')) window.open(action.href, '_blank', 'noopener,noreferrer');
      else if (action.href.startsWith('#')) window.location.hash = action.href;
      else window.location.assign(action.href);
    }
  };
  const fullName = signedIn ? account.user.displayName || account.user.email?.split('@')[0] || tr('我的账号') : tr('登录 / 注册');
  const run = action => { setMenu(null); setMobileNav(false); action(); };
  const toggle = value => setMenu(previous => previous === value ? null : value);

  // 看过的通知在关闭弹层后自动标记为已读，铃铛角标随之清除。
  const viewedNotifications = useRef(false);
  useEffect(() => {
    if (menu === 'notification') viewedNotifications.current = true;
    else if (viewedNotifications.current) { viewedNotifications.current = false; inbox.markAllRead(); }
  }, [menu]);

  useEffect(() => {
    const dismiss = event => {
      const active = menu === 'profile' ? profile : menu === 'course' ? course : menu === 'notification' ? notifications : languageMenu;
      if (!active.current?.contains(event.target)) setMenu(null);
      if (!header.current?.contains(event.target)) setMobileNav(false);
    };
    const escape = event => {
      if (event.key !== 'Escape' || event.isComposing) return;
      if ((menu || mobileNav) && header.current?.contains(document.activeElement)) { event.preventDefault(); event.stopPropagation(); }
      const active = menu === 'profile' ? profile : menu === 'course' ? course : menu === 'notification' ? notifications : languageMenu;
      if (menu) active.current?.querySelector('button')?.focus();
      setMenu(null); setMobileNav(false);
    };
    document.addEventListener('pointerdown', dismiss);
    document.addEventListener('focusin', dismiss);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('pointerdown', dismiss);
      document.removeEventListener('focusin', dismiss);
      document.removeEventListener('keydown', escape);
    };
  }, [menu, mobileNav]);

  return <header className="site-header" ref={header}>
    <div className="header-inner">
      <a href="#" className="brand" aria-label={tr('谱芽岛') + ' · ' + tr('首页')} onClick={event => { event.preventDefault(); run(onHome); }}><BrandIdentity showTagline={false}/></a>
      <nav aria-label={tr('主导航')} className={navMotion.present ? 'open' : ''} data-nav-motion={compact && navMotion.present ? navMotion.phase : undefined} inert={compact && !mobileNav ? true : undefined}>
        <button className={!isAuthPage && !isSearchPage ? 'nav-active' : ''} onClick={() => run(onHome)}>{tr('首页')}</button>
        <button className={isSearchPage ? 'nav-active' : ''} onClick={() => run(() => onResults(''))}>{tr('乐谱')}</button>
        <button onClick={() => run(() => onResults(''))}>{tr('乐谱练习')}</button>
        <div className="dropdown-wrap" ref={course}><button aria-expanded={menu === 'course'} aria-controls={`${idPrefix}-course-menu`} onClick={() => toggle('course')}>{tr('乐器课程')} <CaretDown size={13}/></button><div id={`${idPrefix}-course-menu`} className={`dropdown course-menu ${menu === 'course' ? 'is-open' : ''}`} aria-hidden={menu !== 'course'} inert={menu !== 'course'}>{['钢琴', '吉他', '尤克里里'].map(name => <button key={name} onClick={() => run(() => onOpen({ type: 'lesson', title: name + '入门课程' }))}>{name === '钢琴' ? <PianoKeys size={20}/> : <Guitar size={20}/>} {tr(name + '入门课程')}</button>)}</div></div>
        <button onClick={() => run(onCheckIn)}>{tr(checkedIn ? '已打卡' : '每日打卡')}</button>
        <button onClick={() => run(onCommunity)}>{tr('社区问答')}</button>
      </nav>
      <div className="header-actions">
        <div className="dropdown-wrap language-wrap" ref={languageMenu}>
          <button className="icon-button language-trigger" aria-label={tr('语言')} title={languages.find(item => item.code === language).label} aria-expanded={menu === 'language'} aria-controls={`${idPrefix}-language-menu`} onClick={() => toggle('language')}><Globe size={23}/></button>
          <MotionPresence show={menu === 'language'}>{menu === 'language' && <div className="dropdown language-menu" id={`${idPrefix}-language-menu`} role="group" aria-label={tr('语言')}>{languages.map(item => <button key={item.code} lang={item.code} aria-pressed={language === item.code} onClick={() => { setLanguage(item.code); setMenu(null); languageMenu.current?.querySelector('button')?.focus(); }}><span>{item.label}</span>{language === item.code && <Check size={16}/>}</button>)}</div>}</MotionPresence>
        </div>
        {signedIn && <div className="dropdown-wrap notification-wrap" ref={notifications}>
          <button className="icon-button notification" aria-label={tr('通知') + (inbox.unread ? `（${inbox.unread} ${tr('条未读')}）` : '')} aria-expanded={menu === 'notification'} aria-controls={`${idPrefix}-notification-menu`} onClick={() => toggle('notification')}><Bell size={23}/>{inbox.unread > 0 && <span aria-hidden="true">{unreadLabel}</span>}</button>
          <MotionPresence show={menu === 'notification'}>{menu === 'notification' && <section className="dropdown notification-menu" id={`${idPrefix}-notification-menu`} aria-labelledby={`${idPrefix}-notification-heading`}>
            <div className="notification-heading">
              <h2 id={`${idPrefix}-notification-heading`}>{tr('通知')}</h2>
              {(inbox.unread > 0 || inbox.items.length > 0) && <div className="notification-heading-actions">
                {inbox.unread > 0 && <button className="notification-read-all" onClick={inbox.markAllRead}><Checks size={15}/>{tr('全部已读')}</button>}
                {inbox.items.length > 0 && <button className="notification-clear-all" aria-label={tr('删除全部通知')} title={tr('删除全部通知')} onClick={() => { inbox.dismissAll(); notifications.current?.querySelector('button')?.focus(); }}><Trash size={14}/>{tr('删除全部')}</button>}
              </div>}
            </div>
            {inbox.items.length === 0 ? <p className="notification-empty"><Bell size={26} weight="duotone" aria-hidden="true"/>{tr('暂时没有新通知')}</p> : <ul className="notification-list">{inbox.items.map(item => {
              const Icon = notificationIcons[item.icon] || Bell;
              return <li key={item.id} className={`notification-message ${item.read ? 'is-read' : 'is-unread'}`}>
                <Icon size={26} weight="duotone" aria-hidden="true"/>
                <div>
                  <h3>{!item.read && <i className="notification-dot" aria-label={tr('未读')}/>}{text(item.title)}</h3>
                  {item.body && <p>{text(item.body)}</p>}
                  <small><time dateTime={new Date(item.at).toISOString()}>{formatNotificationDate(item.at, language)}</time></small>
                  {item.action && <button className="notification-discover" onClick={() => { inbox.markRead(item.id); run(() => runNotificationAction(item.action)); }}>{text(item.action.label)}</button>}
                </div>
                <button className="notification-dismiss" aria-label={tr('移除通知') + '：' + text(item.title)} title={tr('移除通知')} onClick={() => { inbox.dismiss(item.id); notifications.current?.querySelector('button')?.focus(); }}><X size={14}/></button>
              </li>;
            })}</ul>}
          </section>}</MotionPresence>
        </div>}
        <div className="dropdown-wrap" ref={profile}>
          <button className={`profile ${signedIn ? '' : 'login-trigger'}`} title={fullName} aria-label={fullName} aria-expanded={signedIn ? menu === 'profile' : undefined} aria-controls={signedIn ? `${idPrefix}-profile-menu` : undefined} onClick={() => signedIn ? toggle('profile') : run(account.openLogin)}>{signedIn ? <UserAvatar user={account.user} assets={assets} alt={tr('我的头像')}/> : <UserCircle size={25}/>}<span>{signedIn ? shortenName(fullName) : fullName}</span>{signedIn && <CaretDown size={13}/>}</button>
          <MotionPresence show={menu === 'profile' && signedIn}>{menu === 'profile' && signedIn && <div className="dropdown profile-menu" id={`${idPrefix}-profile-menu`}><strong>{tr('你好，')}{fullName}</strong><small className="account-email">{account.user.email}</small><button onClick={() => run(() => openSettings('favorites'))}><Heart size={18}/>{tr('我的收藏')}{Number.isFinite(savedCount) && `（${savedCount}）`}</button><button onClick={() => run(openSettings)}><GearSix size={18}/>{tr('设定')}</button>{isAdmin && <button onClick={() => run(() => { window.location.hash = 'admin'; })}><ShieldCheck size={18}/>{tr('管理员控制台')}</button>}<div className="account-menu-divider" role="separator"/><button className="account-signout" disabled={account.busy} onClick={() => run(account.logout)}><SignOut size={18}/>{tr('退出登录')}</button></div>}</MotionPresence>
        </div>
        <button className="icon-button mobile-toggle" aria-label={tr('展开导航')} aria-expanded={mobileNav} onClick={() => { setMenu(null); setMobileNav(previous => !previous); }}><List size={25}/></button>
      </div>
    </div>
  </header>;
}
