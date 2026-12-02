"""Admin console data aggregation and Firebase Admin verification for the workbench API.

Provides read-only platform visibility (Firebase Auth users, conversion jobs, mode tasks,
embellishment model runs, catalog songs, uploads, and compute health) plus admin role toggling
for authenticated administrators.
"""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests
from fastapi import HTTPException, Request
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token

from . import cloud_run, jobs, media, settings, user_tags
from .embellish import MODELS as EMBELLISH_MODELS

PROJECT_ID = os.environ.get('FIREBASE_PROJECT_ID', 'puyadao-75dd0')
IDENTITY_TOOLKIT = f'https://identitytoolkit.googleapis.com/v1/projects/{PROJECT_ID}'
CATALOG_URL = os.environ.get('PUYADAO_CATALOG_URL', 'https://puyadao.top/api/account/content/catalog')

BUILT_IN_ADMINS = frozenset({'119313a@gmail.com'})

PROVIDER_LABELS = {
    'google.com': 'Google 账号',
    'password': '邮箱密码',
    'phone': '手机号短信',
    'github.com': 'GitHub',
    'apple.com': 'Apple',
}

DETTATO_MODE_LABELS = {
    'vocal': '分离人声',
    'mix': '完整混音',
    'mix-refined': '混音精修',
    'vocal-refined': '分离精修',
}

_google_request = google_requests.Request()
_catalog_cache: dict[str, Any] = {'at': 0.0, 'data': None, 'error': None}
_catalog_lock = threading.Lock()
_users_cache: dict[str, Any] = {'at': 0.0, 'items': None, 'error': None}
_users_lock = threading.Lock()
_login_events_lock = threading.Lock()
_SUPPORTED_LOGIN_PROVIDERS = frozenset({'google.com', 'password', 'phone', 'github.com', 'apple.com', 'custom'})


def extract_client_ip(request: Request) -> str:
    for header in ('cf-connecting-ip', 'x-forwarded-for', 'x-real-ip'):
        raw = (request.headers.get(header) or '').strip()
        if raw:
            first = raw.split(',')[0].strip().strip('[]')
            if first and len(first) <= 64:
                return first
    host = (request.client.host if request.client else '') or ''
    host = host.strip().strip('[]')
    return host[:64] if host else ''


def _describe_agent(agent: str) -> str:
    text = agent or ''
    if 'Android' in text:
        os_name = 'Android'
    elif any(k in text for k in ('iPhone', 'iPad', 'iPod')):
        os_name = 'iOS / iPadOS'
    elif 'Windows' in text:
        os_name = 'Windows'
    elif 'Macintosh' in text or 'Mac OS X' in text:
        os_name = 'macOS'
    elif 'Linux' in text:
        os_name = 'Linux'
    else:
        os_name = ''
    if 'Edg/' in text:
        browser = 'Edge'
    elif 'Firefox/' in text:
        browser = 'Firefox'
    elif 'Chrome/' in text or 'CriOS/' in text:
        browser = 'Chrome'
    elif 'Safari/' in text:
        browser = 'Safari / WebKit'
    else:
        browser = ''
    return ' · '.join(part for part in (os_name, browser) if part)


def _login_events_path(store: jobs.Store) -> Path:
    return store.root / 'login_events.json'


def _read_login_events(store: jobs.Store) -> dict[str, Any]:
    data = jobs.read_json(_login_events_path(store))
    return data if isinstance(data, dict) else {}


def _write_login_events(store: jobs.Store, data: dict[str, Any]) -> None:
    path = _login_events_path(store)
    tmp = path.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(path)


def record_login_event(
    store: jobs.Store,
    request: Request,
    claims: dict[str, Any],
    *,
    at: int | None = None,
    provider: str | None = None,
    device: str | None = None,
) -> dict[str, Any]:
    uid = claims.get('uid') or claims.get('sub') or ''
    fb = claims.get('firebase') or {}
    sign_in_provider = (provider or fb.get('sign_in_provider') or '').strip()
    if not uid or sign_in_provider == 'anonymous':
        return {'recorded': False, 'ip': ''}
    if sign_in_provider not in _SUPPORTED_LOGIN_PROVIDERS:
        sign_in_provider = 'custom'
    auth_time = claims.get('auth_time')
    ts_ms = int(at) if isinstance(at, (int, float)) and at > 0 else (int(auth_time * 1000) if isinstance(auth_time, (int, float)) and auth_time > 0 else int(time.time() * 1000))
    ip = extract_client_ip(request)
    dev = (device or '').strip()[:100] or _describe_agent(request.headers.get('user-agent', ''))
    entry = {'at': ts_ms, 'provider': sign_in_provider, 'device': dev, 'ip': ip}
    with _login_events_lock:
        all_data = _read_login_events(store)
        bucket = all_data.get(uid) if isinstance(all_data.get(uid), dict) else {}
        existing = bucket.get('events') if isinstance(bucket.get('events'), list) else []
        merged: dict[str, dict[str, Any]] = {}
        for item in [entry, *existing]:
            if not isinstance(item, dict):
                continue
            item_at = item.get('at')
            item_provider = item.get('provider')
            if not isinstance(item_at, (int, float)) or item_at <= 0 or item_provider not in _SUPPORTED_LOGIN_PROVIDERS:
                continue
            key = f'{int(item_at)}:{item_provider}'
            prev = merged.get(key)
            if not prev or (not prev.get('ip') and item.get('ip')):
                merged[key] = {
                    'at': int(item_at),
                    'provider': item_provider,
                    'device': str(item.get('device') or '')[:100],
                    'ip': str(item.get('ip') or '')[:64],
                }
        ordered = sorted(merged.values(), key=lambda x: -x['at'])[:50]
        latest_ip = next((item['ip'] for item in ordered if item.get('ip')), ip)
        all_data[uid] = {
            'last_ip': latest_ip,
            'last_at': ordered[0]['at'] if ordered else ts_ms,
            'events': ordered,
        }
        _write_login_events(store, all_data)
    return {'recorded': True, **entry}


def delete_login_events(store: jobs.Store, uid: str, *, at: int | None = None, provider: str | None = None) -> dict[str, Any]:
    with _login_events_lock:
        all_data = _read_login_events(store)
        bucket = all_data.get(uid)
        if not isinstance(bucket, dict):
            return {'ok': True, 'remaining': 0}
        if at is None and not provider:
            all_data.pop(uid, None)
            _write_login_events(store, all_data)
            return {'ok': True, 'remaining': 0}
        existing = bucket.get('events') if isinstance(bucket.get('events'), list) else []
        kept = [
            item for item in existing
            if not (isinstance(item, dict) and item.get('at') == at and (not provider or item.get('provider') == provider))
        ]
        if kept:
            latest_ip = next((item.get('ip') or '' for item in kept if item.get('ip')), '')
            all_data[uid] = {
                'last_ip': latest_ip,
                'last_at': kept[0].get('at'),
                'events': kept,
            }
        else:
            all_data.pop(uid, None)
        _write_login_events(store, all_data)
        return {'ok': True, 'remaining': len(kept)}


def admin_emails() -> set[str]:
    extra = os.environ.get('WORKBENCH_ADMIN_EMAILS', '')
    parsed = {item.strip().lower() for item in extra.split(',') if item.strip()}
    return set(BUILT_IN_ADMINS) | parsed


def is_admin_claims(claims: dict[str, Any]) -> bool:
    if not claims:
        return False
    provider = (claims.get('firebase') or {}).get('sign_in_provider')
    if provider == 'anonymous':
        return False
    if claims.get('admin') is True:
        return True
    email = (claims.get('email') or '').strip().lower()
    return bool(email and email in admin_emails())


def verify_bearer(request: Request) -> dict[str, Any]:
    header = request.headers.get('authorization', '')
    scheme, _, token = header.partition(' ')
    if scheme.lower() != 'bearer' or not token.strip():
        raise HTTPException(401, '需要登录账号后才能访问管理员控制台。')
    try:
        claims = google_id_token.verify_firebase_token(token.strip(), _google_request, audience=PROJECT_ID)
    except Exception:
        raise HTTPException(401, '登录凭证无效或已过期，请重新登录。') from None
    if not isinstance(claims, dict) or not claims.get('sub'):
        raise HTTPException(401, '登录凭证无效。')
    claims.setdefault('uid', claims.get('user_id') or claims.get('sub'))
    return claims


def require_admin(request: Request) -> dict[str, Any]:
    claims = verify_bearer(request)
    if not is_admin_claims(claims):
        raise HTTPException(403, '当前账号没有管理员权限。')
    return claims


def _identity_call(method: str, path: str, *, params: dict[str, Any] | None = None, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    last_error = None
    for attempt in range(2):
        try:
            access_token = cloud_run._token.get(refresh=attempt > 0)
        except Exception as exc:
            raise RuntimeError(f'无法获取 Google Cloud 访问凭证：{exc}') from exc
        headers = {
            'Authorization': f'Bearer {access_token}',
            'x-goog-user-project': PROJECT_ID,
        }
        if payload is not None:
            headers['Content-Type'] = 'application/json'
        try:
            resp = requests.request(
                method,
                f'{IDENTITY_TOOLKIT}/{path}',
                headers=headers,
                params=params,
                json=payload,
                timeout=(5, 20),
            )
        except requests.RequestException as exc:
            last_error = f'连接 Firebase 身份服务失败：{type(exc).__name__}'
            continue
        if resp.status_code == 401 and attempt == 0:
            continue
        if not resp.ok:
            try:
                msg = resp.json().get('error', {}).get('message')
            except ValueError:
                msg = None
            raise RuntimeError(f'Firebase 身份接口返回 HTTP {resp.status_code}' + (f'：{msg}' if msg else ''))
        return resp.json()
    raise RuntimeError(last_error or '连接 Firebase 身份服务失败')


def _parse_ms(value: Any) -> str | None:
    if value in (None, ''):
        return None
    try:
        ms = int(str(value))
        return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(ms / 1000.0))
    except (TypeError, ValueError):
        return str(value)


def _format_user(raw: dict[str, Any]) -> dict[str, Any]:
    uid = raw.get('localId', '')
    provider_infos = raw.get('providerUserInfo') or []
    providers = []
    for info in provider_infos:
        pid = info.get('providerId') or ''
        providers.append({
            'provider_id': pid,
            'label': PROVIDER_LABELS.get(pid, pid or '未知方式'),
            'email': info.get('email') or '',
            'display_name': info.get('displayName') or '',
            'photo_url': info.get('photoUrl') or '',
            'raw_id': info.get('rawId') or info.get('federatedId') or '',
        })
    email = raw.get('email') or next((p['email'] for p in providers if p['email']), '')
    display_name = raw.get('displayName') or next((p['display_name'] for p in providers if p['display_name']), '')
    photo_url = raw.get('photoUrl') or next((p['photo_url'] for p in providers if p['photo_url']), '')
    phone_number = raw.get('phoneNumber') or ''

    custom_claims: dict[str, Any] = {}
    if raw.get('customAttributes'):
        try:
            parsed = json.loads(raw['customAttributes'])
            if isinstance(parsed, dict):
                custom_claims = parsed
        except ValueError:
            custom_claims = {}

    is_anonymous = not email and not phone_number and not providers
    has_password_provider = any(p['provider_id'] == 'password' for p in providers)
    password_hash = raw.get('passwordHash') or ''
    has_password = bool(password_hash) or has_password_provider
    # Mask scrypt hash digest cleanly so admins can verify hash presence without exposing raw material.
    hash_preview = ''
    if password_hash:
        hash_preview = f'{password_hash[:8]}...{password_hash[-6:]} ({len(password_hash)} chars)' if len(password_hash) > 16 else f'{len(password_hash)} chars'

    built_in = email.lower() in BUILT_IN_ADMINS if email else False
    is_admin = (not is_anonymous) and (custom_claims.get('admin') is True or (email.lower() in admin_emails() if email else False))
    raw_level = custom_claims.get('level')
    level_custom = isinstance(raw_level, int) and not isinstance(raw_level, bool) and 1 <= raw_level <= 99
    level = raw_level if level_custom else 6

    return {
        'uid': uid,
        'display_name': display_name,
        'email': email,
        'email_verified': bool(raw.get('emailVerified')),
        'phone_number': phone_number,
        'photo_url': photo_url,
        'disabled': bool(raw.get('disabled')),
        'is_anonymous': is_anonymous,
        'is_admin': is_admin,
        'built_in_admin': built_in,
        'level': level,
        'level_custom': level_custom,
        'custom_claims': custom_claims,
        'providers': providers,
        'email_login_enabled': has_password,
        'password': {
            'has_password': has_password,
            'provider_linked': has_password_provider,
            'hash_present': bool(password_hash),
            'salt_present': bool(raw.get('salt')),
            'hash_preview': hash_preview,
            'updated_at': _parse_ms(raw.get('passwordUpdatedAt')),
            'label': '已设置密码（Firebase Scrypt 哈希）' if has_password else ('匿名访客无密码' if is_anonymous else '未设置密码（仅第三方登录）'),
        },
        'created_at': _parse_ms(raw.get('createdAt')),
        'last_login_at': _parse_ms(raw.get('lastLoginAt')),
        'last_refresh_at': raw.get('lastRefreshAt') or None,
    }


def fetch_firebase_users(force: bool = False) -> tuple[list[dict[str, Any]], str | None]:
    with _users_lock:
        if not force and _users_cache['items'] is not None and time.time() - _users_cache['at'] < 30:
            return list(_users_cache['items']), _users_cache['error']
    items: list[dict[str, Any]] = []
    next_token: str | None = None
    try:
        for _ in range(20):
            params: dict[str, Any] = {'maxResults': 500}
            if next_token:
                params['nextPageToken'] = next_token
            data = _identity_call('GET', 'accounts:batchGet', params=params)
            for raw in data.get('users') or []:
                items.append(_format_user(raw))
            next_token = data.get('nextPageToken')
            if not next_token:
                break
        items.sort(key=lambda u: (
            0 if u['is_admin'] else (1 if not u['is_anonymous'] else 2),
            -(int(time.mktime(time.strptime(u['last_login_at'], '%Y-%m-%dT%H:%M:%SZ'))) if u.get('last_login_at') else 0),
        ))
        with _users_lock:
            _users_cache.update(at=time.time(), items=items, error=None)
        return items, None
    except Exception as exc:
        err = str(exc)
        with _users_lock:
            if _users_cache['items'] is not None:
                return list(_users_cache['items']), err
            _users_cache.update(at=time.time(), items=[], error=err)
        return [], err


def set_user_admin_role(uid: str, make_admin: bool, actor_uid: str) -> dict[str, Any]:
    data = _identity_call('POST', 'accounts:lookup', payload={'localId': [uid]})
    users = data.get('users') or []
    if not users:
        raise HTTPException(404, '找不到该用户。')
    target = users[0]
    email = (target.get('email') or '').strip().lower()
    if not make_admin and email in BUILT_IN_ADMINS:
        raise HTTPException(400, '内置主管理员账号不能取消管理员权限。')
    if not make_admin and uid == actor_uid:
        raise HTTPException(400, '不能取消当前登录管理员自身的权限。')
    if not email and not target.get('providerUserInfo'):
        raise HTTPException(400, '匿名访客不能设为管理员。')
    claims: dict[str, Any] = {}
    if target.get('customAttributes'):
        try:
            parsed = json.loads(target['customAttributes'])
            if isinstance(parsed, dict):
                claims = parsed
        except ValueError:
            claims = {}
    if make_admin:
        claims['admin'] = True
    else:
        claims.pop('admin', None)
    _identity_call('POST', 'accounts:update', payload={'localId': uid, 'customAttributes': json.dumps(claims)})
    with _users_lock:
        _users_cache['at'] = 0.0
    refreshed = _identity_call('POST', 'accounts:lookup', payload={'localId': [uid]})
    updated = (refreshed.get('users') or [target])[0]
    return _format_user(updated)


def set_user_tags(store: jobs.Store, uid: str, tag_ids: list[str]) -> dict[str, Any]:
    result = _identity_call('POST', 'accounts:lookup', payload={'localId': [uid]})
    if not any(user.get('localId') == uid for user in result.get('users') or []):
        raise HTTPException(404, '找不到该用户。')
    return user_tags.assign(store.root, uid, tag_ids)


def batch_update_users(store: jobs.Store, uids: list[str], actor_uid: str, *, add_tags: list[str],
                       remove_tags: list[str], account: dict[str, Any], make_admin: bool | None) -> dict[str, Any]:
    """Apply one set of changes to many users. Tags change atomically; account changes run per user
    and each refusal (such as disabling the primary administrator) is reported without stopping the rest."""
    uids = list(dict.fromkeys(uids))
    found: set[str] = set()
    for start in range(0, len(uids), 100):
        result = _identity_call('POST', 'accounts:lookup', payload={'localId': uids[start:start + 100]})
        found.update(user.get('localId') for user in result.get('users') or [])
    missing = [uid for uid in uids if uid not in found]
    if missing:
        raise HTTPException(404, f'找不到其中 {len(missing)} 位用户，请刷新列表后重试。')
    if add_tags or remove_tags:
        user_tags.batch_assign(store.root, uids, add_tags, remove_tags)
    failed: list[dict[str, str]] = []
    if account or make_admin is not None:
        for uid in uids:
            try:
                if account:
                    update_user_account(uid, dict(account), actor_uid)
                if make_admin is not None:
                    set_user_admin_role(uid, make_admin, actor_uid)
            except HTTPException as exc:
                failed.append({'uid': uid, 'error': str(exc.detail)})
            except RuntimeError as exc:
                failed.append({'uid': uid, 'error': str(exc)})
    return {'updated': len(uids) - len(failed), 'failed': failed}


def update_user_account(uid: str, updates: dict[str, Any], actor_uid: str) -> dict[str, Any]:
    data = _identity_call('POST', 'accounts:lookup', payload={'localId': [uid]})
    users = data.get('users') or []
    if not users:
        raise HTTPException(404, '找不到该用户。')
    target = users[0]
    current_email = (target.get('email') or '').strip().lower()
    is_built_in = current_email in BUILT_IN_ADMINS
    is_self = uid == actor_uid

    payload: dict[str, Any] = {'localId': uid}
    delete_attributes: list[str] = []
    delete_providers: list[str] = []

    if 'display_name' in updates and updates['display_name'] is not None:
        name = str(updates['display_name']).strip()
        if len(name) > 100:
            raise HTTPException(422, '显示名称最多 100 个字符。')
        if name:
            payload['displayName'] = name
        else:
            delete_attributes.append('DISPLAY_NAME')

    if 'photo_url' in updates and updates['photo_url'] is not None:
        photo = str(updates['photo_url']).strip()
        if len(photo) > 2000:
            raise HTTPException(422, '头像链接过长。')
        if photo:
            if not photo.startswith(('https://', 'http://', '/')):
                raise HTTPException(422, '头像链接需以 http://、https:// 或 / 开头。')
            payload['photoUrl'] = photo
        else:
            delete_attributes.append('PHOTO_URL')

    if 'email' in updates and updates['email'] is not None:
        new_email = str(updates['email']).strip()
        if not new_email:
            raise HTTPException(422, '邮箱地址不能为空。')
        if '@' not in new_email or '.' not in new_email.split('@')[-1]:
            raise HTTPException(422, '请输入有效的邮箱地址。')
        if is_built_in and new_email.lower() != current_email:
            raise HTTPException(400, '内置主管理员邮箱不可直接修改，避免失去主管理权限。')
        payload['email'] = new_email

    if 'email_verified' in updates and updates['email_verified'] is not None:
        payload['emailVerified'] = bool(updates['email_verified'])

    if 'phone_number' in updates and updates['phone_number'] is not None:
        phone = str(updates['phone_number']).strip()
        if phone:
            if not phone.startswith('+') or len(phone) < 8 or len(phone) > 20:
                raise HTTPException(422, '手机号需使用国际区号格式（如 +85212345678）。')
            payload['phoneNumber'] = phone
        else:
            delete_providers.append('phone')

    if 'password' in updates and updates['password'] is not None:
        pw = str(updates['password'])
        if len(pw) < 6:
            raise HTTPException(422, '新密码至少需要 6 位字符。')
        if len(pw) > 128:
            raise HTTPException(422, '新密码长度不能超过 128 位。')
        if not (payload.get('email') or target.get('email')):
            raise HTTPException(400, '该账号尚未绑定邮箱，请先填写邮箱后再开启普通邮箱登录。')
        payload['password'] = pw

    if updates.get('delete_password'):
        other_providers = [
            p for p in (target.get('providerUserInfo') or [])
            if (p.get('providerId') or '') not in ('', 'password')
        ]
        if not other_providers:
            raise HTTPException(400, '该账号仅绑定了邮箱密码登录，无法关闭普通邮箱登录。')
        delete_providers.append('password')

    if updates.get('delete_provider'):
        pid = str(updates['delete_provider']).strip()
        if pid:
            delete_providers.append(pid)

    if 'disabled' in updates and updates['disabled'] is not None:
        disable = bool(updates['disabled'])
        if disable and (is_built_in or is_self):
            raise HTTPException(400, '不能禁用内置主管理员或当前登录的管理员账号。')
        payload['disableUser'] = disable

    if 'level' in updates and updates['level'] is not None:
        try:
            lvl = int(updates['level'])
        except (TypeError, ValueError):
            raise HTTPException(422, '等级必须是 1 到 99 之间的整数。') from None
        if not 1 <= lvl <= 99:
            raise HTTPException(422, '等级必须是 1 到 99 之间的整数。')
        claims: dict[str, Any] = {}
        if target.get('customAttributes'):
            try:
                parsed = json.loads(target['customAttributes'])
                if isinstance(parsed, dict):
                    claims = parsed
            except ValueError:
                claims = {}
        claims['level'] = lvl
        payload['customAttributes'] = json.dumps(claims)

    if delete_attributes:
        payload['deleteAttribute'] = list(dict.fromkeys(delete_attributes))
    if delete_providers:
        payload['deleteProvider'] = list(dict.fromkeys(delete_providers))

    if len(payload) <= 1:
        raise HTTPException(422, '没有需要修改的字段。')

    try:
        _identity_call('POST', 'accounts:update', payload=payload)
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from None

    with _users_lock:
        _users_cache['at'] = 0.0
    refreshed = _identity_call('POST', 'accounts:lookup', payload={'localId': [uid]})
    updated = (refreshed.get('users') or [target])[0]
    return _format_user(updated)


def delete_user_account(uid: str, actor_uid: str) -> dict[str, Any]:
    data = _identity_call('POST', 'accounts:lookup', payload={'localId': [uid]})
    users = data.get('users') or []
    if not users:
        raise HTTPException(404, '找不到该用户。')
    target = users[0]
    email = (target.get('email') or '').strip().lower()
    if email in BUILT_IN_ADMINS:
        raise HTTPException(400, '内置主管理员账号不能删除。')
    if uid == actor_uid:
        raise HTTPException(400, '不能删除当前正在登录的管理员账号。')
    try:
        _identity_call('POST', 'accounts:delete', payload={'localId': uid})
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from None
    with _users_lock:
        _users_cache['at'] = 0.0
    return {'ok': True, 'uid': uid}


def delete_workbench_job(store: jobs.Store, job_id: str) -> dict[str, Any]:
    try:
        job = store.get(job_id)
    except KeyError:
        raise HTTPException(404, '任务不存在。') from None
    if job.get('state') in ('queued', 'running'):
        raise HTTPException(409, '请先取消正在运行或排队中的任务，再执行删除。')
    folder = store.folder(job_id)
    with store.lock:
        if folder.exists():
            shutil.rmtree(folder)
    return {'ok': True, 'job_id': job_id}


def fetch_catalog(force: bool = False) -> tuple[dict[str, Any], str | None]:
    with _catalog_lock:
        if not force and _catalog_cache['data'] is not None and time.time() - _catalog_cache['at'] < 45:
            return _catalog_cache['data'], _catalog_cache['error']
    try:
        resp = requests.get(CATALOG_URL, timeout=(4, 12))
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict):
            data = {'songs': [], 'versions': []}
        with _catalog_lock:
            _catalog_cache.update(at=time.time(), data=data, error=None)
        return data, None
    except Exception as exc:
        err = f'曲库接口暂不可达：{type(exc).__name__}'
        with _catalog_lock:
            if _catalog_cache['data'] is not None:
                return _catalog_cache['data'], err
            empty = {'songs': [], 'versions': []}
            _catalog_cache.update(at=time.time(), data=empty, error=err)
        return empty, err


def _job_elapsed_seconds(job: dict[str, Any]) -> float | None:
    starts = [s.get('started_at') for s in job.get('steps') or [] if isinstance(s.get('started_at'), (int, float))]
    ends = [s.get('finished_at') for s in job.get('steps') or [] if isinstance(s.get('finished_at'), (int, float))]
    if starts and ends:
        return round(max(0.0, max(ends) - min(starts)), 2)
    created = job.get('created_at')
    updated = job.get('updated_at')
    if isinstance(created, (int, float)) and isinstance(updated, (int, float)):
        return round(max(0.0, updated - created), 2)
    return None


def _collect_job_embellishments(folder: Path, job: dict[str, Any]) -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    candidates_raw = jobs.read_json(folder / 'arrangement' / 'candidates.json')
    candidate_count = len(candidates_raw) if isinstance(candidates_raw, list) else None
    arr_dir = folder / 'arrangement'
    if not arr_dir.is_dir():
        return runs

    seen_models: set[str] = set()
    variant_dirs: list[tuple[str, Path]] = []
    if (arr_dir / 'final' / 'embellish.json').is_file():
        variant_dirs.append(('final', arr_dir / 'final' / 'embellish.json'))
    for child in sorted(arr_dir.iterdir()):
        if child.is_dir() and child.name.startswith('embellish-'):
            target = child / 'embellish.json'
            if target.is_file():
                variant_dirs.append((child.name.removeprefix('embellish-'), target))

    video = job.get('video') or {}
    suggestion = video.get('suggestion') or {}
    song_title = suggestion.get('title') or video.get('title') or job['id']
    artist = suggestion.get('artist') or video.get('channel') or ''

    for variant, path in variant_dirs:
        data = jobs.read_json(path)
        if not isinstance(data, dict):
            continue
        model_id = data.get('model') or ('rules' if variant == 'rules' else variant)
        if variant != 'final' and model_id in seen_models:
            continue
        seen_models.add(model_id)
        keep = data.get('keep') if isinstance(data.get('keep'), list) else []
        kept_count = len(keep)
        keep_ratio = round(kept_count / candidate_count, 3) if candidate_count else None
        usage = data.get('usage') if isinstance(data.get('usage'), dict) else {}
        runs.append({
            'id': f"{job['id']}:{variant}:{model_id}",
            'job_id': job['id'],
            'song_title': song_title,
            'artist': artist,
            'variant': variant,
            'model': model_id,
            'model_label': EMBELLISH_MODELS.get(model_id, {}).get('label') or ('仅规则加花' if model_id == 'rules' else model_id),
            'status': data.get('status') or 'unknown',
            'kept_count': kept_count,
            'candidate_count': candidate_count,
            'keep_ratio': keep_ratio,
            'summary': data.get('summary') or '',
            'sections': data.get('sections') or [],
            'usage': {
                'prompt_tokens': int(usage.get('prompt_tokens') or 0),
                'completion_tokens': int(usage.get('completion_tokens') or 0),
                'total_tokens': int(usage.get('total_tokens') or 0),
            },
            'error': data.get('error') or '',
            'updated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(path.stat().st_mtime)),
        })
    return runs


def _inspect_job(store: jobs.Store, job: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    folder = store.folder(job['id'])
    analysis = jobs.read_json(folder / 'analysis.json') or {}
    check = jobs.read_json(folder / 'arrangement' / 'final' / 'check.json') or {}
    notes_doc = jobs.read_json(folder / 'transcription' / 'notes.json') or {}
    remote_info = jobs.read_json(folder / 'transcription' / 'remote.json') or {}

    raw_notes = notes_doc.get('notes') if isinstance(notes_doc, dict) and isinstance(notes_doc.get('notes'), list) else []
    voice_notes = sum(1 for n in raw_notes if isinstance(n, dict) and n.get('instrument') == 'voice')
    embellish_runs = _collect_job_embellishments(folder, job)

    files_present = []
    for key, rel in jobs.FILES.items():
        fp = folder / rel
        if fp.is_file():
            files_present.append({'name': key, 'size': fp.stat().st_size})

    key_info = analysis.get('key') if isinstance(analysis.get('key'), dict) else {}
    timing_info = analysis.get('timing') if isinstance(analysis.get('timing'), dict) else {}
    mr_info = analysis.get('model_review') if isinstance(analysis.get('model_review'), dict) else {}
    vr_info = analysis.get('vocal_refined') if isinstance(analysis.get('vocal_refined'), dict) else {}
    mp_info = analysis.get('mix_pitch') if isinstance(analysis.get('mix_pitch'), dict) else {}

    opts = job.get('options') or {}
    video = job.get('video') or {}
    suggestion = video.get('suggestion') or {}
    song_title = suggestion.get('title') or video.get('title') or job['id']
    artist = suggestion.get('artist') or video.get('channel') or ''

    enriched = {
        'id': job['id'],
        'state': job.get('state') or 'unknown',
        'created_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(job['created_at'])) if job.get('created_at') else None,
        'updated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(job['updated_at'])) if job.get('updated_at') else None,
        'created_ts': job.get('created_at') or 0,
        'elapsed_seconds': _job_elapsed_seconds(job),
        'owner_uid': job.get('owner_uid') or '',
        'owner_name': job.get('owner_name') or '',
        'song_title': song_title,
        'artist': artist,
        'video': video,
        'options': opts,
        'transcriber': opts.get('transcriber') or 'muscriptor-large',
        'transcriber_label': jobs.TRANSCRIBERS.get(opts.get('transcriber') or 'muscriptor-large', opts.get('transcriber') or ''),
        'dettato_input': opts.get('dettato_input') if opts.get('transcriber') == 'dettato' else None,
        'dettato_input_label': DETTATO_MODE_LABELS.get(opts.get('dettato_input', ''), '') if opts.get('transcriber') == 'dettato' else '',
        'arranger': opts.get('arranger') or '',
        'arranger_label': jobs.ARRANGERS.get(opts.get('arranger') or '', opts.get('arranger') or ''),
        'device': opts.get('device') or 'mac',
        'device_label': jobs.DEVICES.get(opts.get('device') or 'mac', opts.get('device') or ''),
        'instrument': opts.get('instrument') or 'guitar',
        'instrument_label': jobs.INSTRUMENTS.get(opts.get('instrument') or 'guitar', opts.get('instrument') or ''),
        'comparison_parent': job.get('comparison_parent') or '',
        'dettato_source_job': job.get('dettato_source_job') or '',
        'steps': job.get('steps') or [],
        'error': job.get('error') or '',
        'published': job.get('published'),
        'remote_device': (remote_info.get('device') or {}).get('name') if isinstance(remote_info, dict) else None,
        'analysis': {
            'bpm': analysis.get('bpm'),
            'key': key_info.get('name') or '',
            'mode': key_info.get('mode') or '',
            'beats': len(analysis.get('beats') or []) if isinstance(analysis.get('beats'), list) else 0,
            'raw_notes': len(raw_notes),
            'voice_notes': voice_notes,
            'lead_notes': vr_info.get('lead_notes') or mp_info.get('lead_notes'),
            'model_review_status': mr_info.get('status') or ('enabled' if opts.get('model_review') else 'off'),
            'timing_status': timing_info.get('status') or '',
            'grid_source_job': analysis.get('grid_source_job') or '',
        },
        'check': {
            'events': check.get('events'),
            'capo': check.get('capo'),
            'problems_count': len(check.get('problems') or []) if isinstance(check.get('problems'), list) else 0,
            'problems': (check.get('problems') or [])[:10] if isinstance(check.get('problems'), list) else [],
        },
        'embellishments': embellish_runs,
        'files_count': len(files_present),
        'files': files_present,
    }
    return enriched, embellish_runs


def _list_uploads() -> list[dict[str, Any]]:
    root = media.UPLOADS
    if not root.is_dir():
        return []
    items = []
    for folder in root.iterdir():
        if not folder.is_dir() or folder.name.startswith('._'):
            continue
        info = jobs.read_json(folder / 'info.json')
        if not isinstance(info, dict):
            continue
        items.append({
            'upload_id': info.get('upload_id') or folder.name,
            'filename': info.get('filename') or '',
            'title': (info.get('suggestion') or {}).get('title') or info.get('title') or folder.name,
            'artist': (info.get('suggestion') or {}).get('artist') or info.get('channel') or '',
            'duration': info.get('duration'),
            'size_bytes': info.get('size_bytes') or 0,
            'has_cover': bool(info.get('has_cover')),
            'created_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime((folder / 'info.json').stat().st_mtime)),
        })
    items.sort(key=lambda x: x['created_at'], reverse=True)
    return items


def build_overview(store: jobs.Store, relay_keys_fn, devices_fn, force: bool = False) -> dict[str, Any]:
    raw_jobs = store.list(limit=500)
    enriched_jobs: list[dict[str, Any]] = []
    all_embellish_runs: list[dict[str, Any]] = []
    for job in raw_jobs:
        enriched, runs = _inspect_job(store, job)
        enriched_jobs.append(enriched)
        all_embellish_runs.extend(runs)

    users, users_error = fetch_firebase_users(force=force)
    catalog, catalog_error = fetch_catalog(force=force)
    catalog_songs = catalog.get('songs') or []
    catalog_versions = catalog.get('versions') or []

    # Map jobs and catalog songs onto each user.
    # Unbound local jobs (owner_uid is None) are also shown in the primary admin's "My Scores"
    # via Store.list(owner_uid=...), so surface them on the built-in primary admin here too.
    primary_admin_uid = next((u['uid'] for u in users if u.get('built_in_admin')), '')
    jobs_by_uid: dict[str, list[dict[str, Any]]] = {}
    for j in enriched_jobs:
        uid = j.get('owner_uid') or primary_admin_uid
        if uid:
            jobs_by_uid.setdefault(uid, []).append({
                'id': j['id'],
                'title': j['song_title'],
                'artist': j['artist'],
                'state': j['state'],
                'transcriber': j['transcriber_label'],
                'dettato_input': j['dettato_input_label'],
                'arranger': j['arranger_label'],
                'created_at': j['created_at'],
                'updated_at': j.get('updated_at'),
                'published': j['published'],
                'legacy_local': not bool(j.get('owner_uid')),
                'source': j['video'].get('source') or 'youtube',
                'video_id': j['video'].get('video_id') or '',
                'upload_id': j['video'].get('upload_id') or '',
                'has_cover': bool(j['video'].get('has_cover')),
                'thumbnail': j['video'].get('thumbnail') or '',
                'duration': j['video'].get('duration'),
                'bpm': j['analysis'].get('bpm'),
                'key': j['analysis'].get('key'),
                'instrument': j.get('instrument_label') or '吉他',
            })

    songs_by_uid: dict[str, list[dict[str, Any]]] = {}
    songs_by_name: dict[str, list[dict[str, Any]]] = {}
    for song in catalog_songs:
        src = song.get('source') or {}
        pub_uid = src.get('published_by') or ''
        pub_name = src.get('published_by_name') or ''
        entry = {
            'id': song.get('id'),
            'title': song.get('title'),
            'artist': song.get('artist'),
            'instrument': song.get('instrument'),
            'key': song.get('key'),
            'bpm': song.get('bpm'),
            'platform': src.get('platform') or 'catalog',
            'created_at': src.get('created_at') or song.get('date') or '',
        }
        if pub_uid:
            songs_by_uid.setdefault(pub_uid, []).append(entry)
        if pub_name:
            songs_by_name.setdefault(pub_name, []).append(entry)

    # Also match published workbench jobs owned by a user to their songs list.
    with _login_events_lock:
        login_events_map = _read_login_events(store)
    song_lookup = {s.get('id'): s for s in catalog_songs}
    enriched_users = []
    tag_data = user_tags.snapshot(store.root)
    for u in users:
        u_jobs = jobs_by_uid.get(u['uid'], [])
        u_songs_map: dict[str, dict[str, Any]] = {}
        for s in songs_by_uid.get(u['uid'], []):
            if s.get('id'):
                u_songs_map[s['id']] = s
        if u['display_name']:
            for s in songs_by_name.get(u['display_name'], []):
                if s.get('id') and s['id'] not in u_songs_map:
                    u_songs_map[s['id']] = s
        for j in u_jobs:
            pub = j.get('published')
            if isinstance(pub, dict) and pub.get('song_id') and pub['song_id'] not in u_songs_map:
                cat = song_lookup.get(pub['song_id'])
                u_songs_map[pub['song_id']] = {
                    'id': pub['song_id'],
                    'title': cat.get('title') if cat else j['title'],
                    'artist': cat.get('artist') if cat else j['artist'],
                    'instrument': cat.get('instrument') if cat else '吉他',
                    'key': cat.get('key') if cat else '',
                    'bpm': cat.get('bpm') if cat else None,
                    'platform': 'workbench',
                    'created_at': j['created_at'],
                }
        u_songs = list(u_songs_map.values())
        login_bucket = login_events_map.get(u['uid']) if isinstance(login_events_map.get(u['uid']), dict) else {}
        u_login_events = login_bucket.get('events') if isinstance(login_bucket.get('events'), list) else []
        u_last_ip = str(login_bucket.get('last_ip') or '')
        enriched_users.append({
            **u,
            'custom_tags': user_tags.for_user(tag_data, u['uid']),
            'last_login_ip': u_last_ip,
            'login_events': u_login_events,
            'jobs': u_jobs,
            'job_count': len(u_jobs),
            'songs': u_songs,
            'song_count': len(u_songs),
        })

    # Build Mode Tasks grouping (group by root video/audio).
    mode_groups_map: dict[str, dict[str, Any]] = {}
    transcriber_counts: dict[str, int] = {}
    dettato_mode_counts: dict[str, int] = {}
    device_counts: dict[str, int] = {}
    for j in enriched_jobs:
        t_id = j['transcriber']
        transcriber_counts[t_id] = transcriber_counts.get(t_id, 0) + 1
        if j['dettato_input']:
            dettato_mode_counts[j['dettato_input']] = dettato_mode_counts.get(j['dettato_input'], 0) + 1
        d_id = j['device']
        device_counts[d_id] = device_counts.get(d_id, 0) + 1

        root_key = j['comparison_parent'] or j['dettato_source_job'] or (j['video'].get('video_id') or j['id'])
        group = mode_groups_map.setdefault(root_key, {
            'group_id': root_key,
            'song_title': j['song_title'],
            'artist': j['artist'],
            'source': j['video'].get('source') or 'youtube',
            'thumbnail': j['video'].get('thumbnail') or '',
            'duration': j['video'].get('duration'),
            'latest_at': j['created_at'],
            'latest_ts': j['created_ts'],
            'runs': [],
        })
        if j['created_ts'] > group['latest_ts']:
            group['latest_ts'] = j['created_ts']
            group['latest_at'] = j['created_at']
        group['runs'].append({
            'job_id': j['id'],
            'state': j['state'],
            'transcriber': j['transcriber'],
            'transcriber_label': j['transcriber_label'],
            'dettato_input': j['dettato_input'],
            'dettato_input_label': j['dettato_input_label'],
            'device': j['device'],
            'device_label': j['device_label'],
            'arranger': j['arranger'],
            'arranger_label': j['arranger_label'],
            'model_review': bool((j.get('options') or {}).get('model_review')),
            'model_review_status': j['analysis']['model_review_status'],
            'timing_status': j['analysis']['timing_status'],
            'bpm': j['analysis']['bpm'],
            'key': j['analysis']['key'],
            'raw_notes': j['analysis']['raw_notes'],
            'voice_notes': j['analysis']['voice_notes'],
            'lead_notes': j['analysis']['lead_notes'],
            'events': j['check']['events'],
            'problems_count': j['check']['problems_count'],
            'elapsed_seconds': j['elapsed_seconds'],
            'created_at': j['created_at'],
            'comparison_parent': j['comparison_parent'],
            'dettato_source_job': j['dettato_source_job'],
            'published': j['published'],
        })
    mode_groups = sorted(mode_groups_map.values(), key=lambda g: -g['latest_ts'])

    # Build Embellishment Models summary.
    keys = relay_keys_fn()
    model_stats: dict[str, dict[str, Any]] = {}
    default_arranger = settings.default_arranger()
    for model_id, info in EMBELLISH_MODELS.items():
        host = urlparse(settings.endpoint_url(info['endpoint'])).netloc
        model_stats[model_id] = {
            'id': model_id,
            'label': info['label'],
            'endpoint_host': host,
            'key_env': info['key_env'],
            'key_configured': bool(keys.get(model_id)),
            'is_default': model_id == default_arranger,
            'enabled': info['enabled'],
            'runs': 0,
            'model_applied': 0,
            'fallback_count': 0,
            'prompt_tokens': 0,
            'completion_tokens': 0,
            'total_tokens': 0,
            '_ratios': [],
        }
    model_stats['rules'] = {
        'id': 'rules',
        'label': settings.rules().get('label') or '仅规则加花（本地规则）',
        'endpoint_host': 'local',
        'key_env': '',
        'key_configured': True,
        'is_default': default_arranger == 'rules',
        'enabled': bool(settings.rules().get('enabled', True)),
        'runs': 0,
        'model_applied': 0,
        'fallback_count': 0,
        'prompt_tokens': 0,
        'completion_tokens': 0,
        'total_tokens': 0,
        '_ratios': [],
    }
    for run in all_embellish_runs:
        m = run['model']
        bucket = model_stats.setdefault(m, {
            'id': m,
            'label': run['model_label'],
            'endpoint_host': '',
            'key_env': '',
            'key_configured': False,
            'is_default': False,
            'runs': 0,
            'model_applied': 0,
            'fallback_count': 0,
            'prompt_tokens': 0,
            'completion_tokens': 0,
            'total_tokens': 0,
            '_ratios': [],
        })
        bucket['runs'] += 1
        if run['status'] == 'model':
            bucket['model_applied'] += 1
        elif run['status'] in ('fallback', 'error'):
            bucket['fallback_count'] += 1
        usage = run['usage']
        bucket['prompt_tokens'] += usage['prompt_tokens']
        bucket['completion_tokens'] += usage['completion_tokens']
        bucket['total_tokens'] += usage['total_tokens']
        if run['keep_ratio'] is not None:
            bucket['_ratios'].append(run['keep_ratio'])

    embellish_models_out = []
    for bucket in model_stats.values():
        ratios = bucket.pop('_ratios')
        bucket['avg_keep_ratio'] = round(sum(ratios) / len(ratios), 3) if ratios else None
        embellish_models_out.append(bucket)

    state_counts: dict[str, int] = {}
    published_jobs_count = 0
    for j in enriched_jobs:
        state_counts[j['state']] = state_counts.get(j['state'], 0) + 1
        if j.get('published'):
            published_jobs_count += 1

    uploads = _list_uploads()
    devices = devices_fn()
    registered_users = [u for u in enriched_users if not u['is_anonymous']]
    anonymous_users = [u for u in enriched_users if u['is_anonymous']]
    admin_users = [u for u in enriched_users if u['is_admin']]
    total_tokens = sum(r['usage']['total_tokens'] for r in all_embellish_runs)

    version_counts_by_song: dict[str, int] = {}
    for v in catalog_versions:
        sid = v.get('song_id')
        if sid:
            version_counts_by_song[sid] = version_counts_by_song.get(sid, 0) + 1
    songs_out = [
        {
            'id': s.get('id'),
            'title': s.get('title'),
            'artist': s.get('artist'),
            'instrument': s.get('instrument'),
            'level': s.get('level'),
            'key': s.get('key'),
            'bpm': s.get('bpm'),
            'style': s.get('style'),
            'language': s.get('language'),
            'cover': s.get('cover'),
            'date': s.get('date'),
            'home': bool(s.get('home')),
            'tags': s.get('tags') or [],
            'version_count': version_counts_by_song.get(s.get('id'), 0),
            'source': s.get('source'),
        }
        for s in catalog_songs
    ]

    return {
        'generated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'summary': {
            'users_total': len(enriched_users),
            'users_registered': len(registered_users),
            'users_anonymous': len(anonymous_users),
            'users_admin': len(admin_users),
            'jobs_total': len(enriched_jobs),
            'jobs_done': state_counts.get('done', 0),
            'jobs_running': state_counts.get('running', 0) + state_counts.get('queued', 0),
            'jobs_failed': state_counts.get('failed', 0) + state_counts.get('error', 0),
            'jobs_cancelled': state_counts.get('cancelled', 0),
            'jobs_published': published_jobs_count,
            'mode_groups_total': len(mode_groups),
            'embellish_runs_total': len(all_embellish_runs),
            'embellish_tokens_total': total_tokens,
            'catalog_songs_total': len(catalog_songs),
            'catalog_versions_total': len(catalog_versions),
            'uploads_total': len(uploads),
            'devices_available': sum(1 for d in devices if d.get('available')),
            'devices_total': len(devices),
        },
        'system': {
            'project_id': PROJECT_ID,
            'weights_ready': jobs.WEIGHTS.exists(),
            'relay_ready': any(keys.values()),
            'devices': devices,
            'transcribers': jobs.TRANSCRIBERS,
            'instruments': jobs.INSTRUMENTS,
            'users_error': users_error,
            'catalog_error': catalog_error,
        },
        'users': enriched_users,
        'user_tags': tag_data['tags'],
        'jobs': enriched_jobs,
        'mode_tasks': {
            'groups': mode_groups,
            'transcriber_counts': transcriber_counts,
            'dettato_mode_counts': dettato_mode_counts,
            'device_counts': device_counts,
            'dettato_mode_labels': DETTATO_MODE_LABELS,
        },
        'embellishment': {
            'models': embellish_models_out,
            'runs': all_embellish_runs,
        },
        'catalog': {
            'songs': songs_out,
            'versions_count': len(catalog_versions),
            'error': catalog_error,
        },
        'uploads': uploads,
    }


def read_job_detail(store: jobs.Store, job_id: str) -> dict[str, Any]:
    try:
        job = store.get(job_id)
    except KeyError:
        raise HTTPException(404, '任务不存在。') from None
    folder = store.folder(job_id)
    enriched, runs = _inspect_job(store, job)
    log_path = folder / 'log.txt'
    log_lines: list[str] = []
    if log_path.is_file():
        try:
            log_lines = log_path.read_text(encoding='utf-8', errors='replace').splitlines()[-120:]
        except OSError:
            log_lines = []
    timing_report = jobs.read_json(folder / 'transcription' / 'timing.json')
    return {
        'job': enriched,
        'embellishments': runs,
        'comparison': jobs.comparison(store, job),
        'log': '\n'.join(log_lines),
        'timing_summary': {
            k: v for k, v in (timing_report or {}).items()
            if k in ('timing', 'vocal_alignment', 'piano_cleanup', 'model_review')
        } if isinstance(timing_report, dict) else None,
    }
