"""Admin-editable lists of embellishment models and transcription devices.

Kept in .runtime/workbench/settings.json (WORKBENCH_SETTINGS overrides the path). Until an administrator saves
something the built-in lists below are used, so a fresh checkout behaves exactly as before.

Secrets never go into settings.json: a relay key typed in the admin console is written to .env under a
generated name (WORKBENCH_MODEL_KEY_<ID>), a worker token under WORKBENCH_DEVICE_TOKEN_<ID>, and settings.json
keeps only that variable name. The API reports whether a secret is set, never its value.
"""
from __future__ import annotations

import copy
import json
import os
import re
import threading
from pathlib import Path
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT/'.env'

RULES_ID = 'rules'
DEVICE_KINDS = {
    'mac': '本机 Mac',
    'gpu': '局域网 GPU 电脑',
    'cloud': 'SSH 云服务器（.env）',
    'gcp': 'Google Cloud Run',
    'worker': 'GPU 转录服务（地址 + 令牌）',
    'ssh': 'SSH 云服务器',
}
BUILTIN_DEVICE_KINDS = ('mac', 'gpu', 'cloud', 'gcp')
CUSTOM_DEVICE_KINDS = ('worker', 'ssh')


def builtin_models() -> list[dict[str, Any]]:
    opus = os.environ.get('WORKBENCH_OPUS_ENDPOINT', 'https://happyapi.org/v1/chat/completions')
    gemini = os.environ.get('WORKBENCH_GEMINI_ENDPOINT', 'https://cn.happyapi.org/v1/chat/completions')
    return [
        {'id': 'claude-opus-5-5', 'model': 'claude-opus-5-5', 'label': 'Claude Opus 5.5', 'endpoint': opus,
         'key_env': 'WORKBENCH_OPUS_KEY', 'enabled': True},
        {'id': 'gemini-4-argon', 'model': 'gemini-4-argon', 'label': 'Gemini 4 Argon', 'endpoint': gemini,
         'key_env': 'WORKBENCH_GEMINI_KEY', 'enabled': True},
        {'id': 'gemini-4-carbon', 'model': 'gemini-4-carbon', 'label': 'Gemini 4 Carbon', 'endpoint': gemini,
         'key_env': 'WORKBENCH_GEMINI_KEY', 'enabled': True},
        {'id': 'gemini-4-hydrogen', 'model': 'gemini-4-hydrogen', 'label': 'Gemini 4 Hydrogen', 'endpoint': gemini,
         'key_env': 'WORKBENCH_GEMINI_KEY', 'enabled': True},
    ]


def builtin_devices() -> list[dict[str, Any]]:
    return [
        {'id': 'mac', 'kind': 'mac', 'label': '本机 Mac（Apple 芯片）', 'enabled': True},
        {'id': 'gpu', 'kind': 'gpu', 'label': 'RTX 4060 Ti（局域网另一台电脑）', 'enabled': True},
        {'id': 'cloud', 'kind': 'cloud', 'label': '云 GPU 服务器（SSH 隧道）', 'enabled': True},
        {'id': 'gcp', 'kind': 'gcp', 'label': 'Google Cloud RTX PRO 6000（按需启动，转完自动关机）', 'enabled': True},
    ]


def defaults() -> dict[str, Any]:
    return {
        'models': builtin_models(),
        'rules': {'label': '仅规则加花（不调用模型）', 'enabled': True},
        'default_arranger': 'claude-opus-5-5',
        'devices': builtin_devices(),
        'default_device': 'gcp',
    }


class SettingsError(ValueError):
    pass


class Live(Mapping):
    """A read-only mapping that asks the settings again on every use, so console edits apply at once."""

    def __init__(self, read):
        self._read = read

    def __getitem__(self, key):
        return self._read()[key]

    def __iter__(self):
        return iter(self._read())

    def __len__(self):
        return len(self._read())

    def __contains__(self, key):
        return key in self._read()


_lock = threading.RLock()
_cache: dict[str, Any] = {'key': None, 'value': None}


def path() -> Path:
    return Path(os.environ.get('WORKBENCH_SETTINGS') or ROOT/'.runtime'/'workbench'/'settings.json')


def load() -> dict[str, Any]:
    """The current settings (a fresh copy). Missing sections fall back to the built-in lists."""
    file = path()
    try:
        stat = file.stat()
        key = (str(file), stat.st_mtime_ns, stat.st_size)
    except OSError:
        key = (str(file), None, None)
    with _lock:
        if _cache['key'] != key:
            value = defaults()
            if key[1] is not None:
                try:
                    stored = json.loads(file.read_text(encoding='utf-8'))
                except (OSError, ValueError):
                    stored = {}
                if isinstance(stored, dict):
                    for name in ('models', 'devices'):
                        if isinstance(stored.get(name), list):
                            value[name] = [dict(item) for item in stored[name] if isinstance(item, dict) and item.get('id')]
                    if isinstance(stored.get('rules'), dict):
                        value['rules'].update({k: stored['rules'][k] for k in ('label', 'enabled') if k in stored['rules']})
                    for name in ('default_arranger', 'default_device'):
                        if isinstance(stored.get(name), str):
                            value[name] = stored[name]
            # Built-in devices are tied to .env settings, so they always exist (an admin can only hide them).
            have = {d['id'] for d in value['devices']}
            value['devices'] += [d for d in builtin_devices() if d['id'] not in have]
            _cache.update(key=key, value=value)
        return copy.deepcopy(_cache['value'])


def save(value: dict[str, Any]) -> None:
    file = path()
    file.parent.mkdir(parents=True, exist_ok=True)
    partial = file.with_name(file.name+'.part')
    partial.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(partial, file)
    with _lock:
        _cache.update(key=None, value=None)


# ---------- Reading ----------

def models(enabled_only: bool = False) -> dict[str, dict[str, Any]]:
    """{id: {model, label, endpoint, key_env, enabled}} in display order (the rules engine is not included)."""
    out = {}
    for item in load()['models']:
        if enabled_only and not item.get('enabled', True):
            continue
        out[item['id']] = {'model': item.get('model') or item['id'], 'label': item.get('label') or item['id'],
                           'endpoint': item.get('endpoint') or '', 'key_env': item.get('key_env') or '',
                           'enabled': bool(item.get('enabled', True))}
    return out


def rules() -> dict[str, Any]:
    return load()['rules']


def arranger_labels(enabled_only: bool = False) -> dict[str, str]:
    labels = {key: info['label']+'（中转站）' for key, info in models(enabled_only).items()}
    rule = rules()
    if rule.get('enabled', True) or not enabled_only:
        labels[RULES_ID] = rule.get('label') or '仅规则加花（不调用模型）'
    return labels


def default_arranger() -> str:
    data = load()
    usable = list(arranger_labels(enabled_only=True))
    chosen = data.get('default_arranger')
    if chosen in usable:
        return chosen
    return usable[0] if usable else RULES_ID


def devices(enabled_only: bool = False) -> list[dict[str, Any]]:
    out = []
    for item in load()['devices']:
        if enabled_only and not item.get('enabled', True):
            continue
        out.append(dict(item, enabled=bool(item.get('enabled', True))))
    return out


def device(device_id: str) -> dict[str, Any] | None:
    return next((d for d in devices() if d['id'] == device_id), None)


def device_labels() -> dict[str, str]:
    return {d['id']: d.get('label') or d['id'] for d in devices()}


def custom_devices() -> list[dict[str, Any]]:
    return [d for d in devices() if d.get('kind') in CUSTOM_DEVICE_KINDS]


def default_device() -> str:
    usable = [d['id'] for d in devices(enabled_only=True)]
    chosen = load().get('default_device')
    if chosen in usable:
        return chosen
    return usable[0] if usable else 'mac'


def endpoint_url(endpoint: str) -> str:
    """Accept a relay base URL (https://host/v1) as well as the full chat-completions address."""
    url = (endpoint or '').strip().rstrip('/')
    if not url:
        return url
    if url.endswith('/chat/completions'):
        return url
    if re.search(r'/v\d+[a-z]*$', url):
        return url+'/chat/completions'
    return url+'/v1/chat/completions'


# ---------- .env secrets ----------

def read_env(file: Path | None = None) -> dict[str, str]:
    try:
        lines = (file or ENV).read_text(encoding='utf-8').splitlines()
    except OSError:
        return {}
    pairs = (line.strip().partition('=') for line in lines)
    return {name.strip(): value.strip().strip('"\'') for name, sep, value in pairs if sep and name and not name.startswith('#')}


def env_value(name: str, file: Path | None = None) -> str | None:
    """.env wins over the process environment, so a value saved from the console works without a restart."""
    if not name:
        return None
    return read_env(file).get(name) or os.environ.get(name) or None


def write_env(name: str, value: str | None, file: Path | None = None) -> None:
    """Set (or with None remove) one KEY=VALUE line in .env, keeping every other line as it was."""
    if not re.fullmatch(r'[A-Z][A-Z0-9_]{2,80}', name):
        raise SettingsError('环境变量名称无效。')
    if value is not None and (not value or '\n' in value or '\r' in value):
        raise SettingsError('密钥不能为空或包含换行。')
    target = file or ENV
    try:
        lines = target.read_text(encoding='utf-8').splitlines()
    except OSError:
        lines = []
    out, written = [], False
    for line in lines:
        if line.strip().partition('=')[0].strip() == name:
            if value is not None and not written:
                out.append(f'{name}={value}')
                written = True
            continue
        out.append(line)
    if value is not None and not written:
        out.append(f'{name}={value}')
    partial = target.with_name(target.name+'.part')
    partial.write_text('\n'.join(out)+'\n', encoding='utf-8')
    try:
        os.chmod(partial, 0o600)
    except OSError:
        pass
    os.replace(partial, target)
    if value is None:
        os.environ.pop(name, None)


def _slug(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')[:48]


def _env_name(prefix: str, ident: str) -> str:
    return prefix+re.sub(r'[^A-Z0-9]+', '_', ident.upper()).strip('_')[:48]


# ---------- Admin view and updates ----------

def admin_view(file: Path | None = None) -> dict[str, Any]:
    data = load()
    shared = env_value('WORKBENCH_RELAY_KEY', file) or env_value('HAPPYAPI_KEY', file)
    models_out = []
    for item in data['models']:
        own = bool(env_value(item.get('key_env') or '', file))
        models_out.append({
            'id': item['id'], 'model': item.get('model') or item['id'], 'label': item.get('label') or item['id'],
            'endpoint': item.get('endpoint') or '', 'endpoint_host': urlparse(endpoint_url(item.get('endpoint') or '')).netloc,
            'key_env': item.get('key_env') or '', 'key_set': own, 'key_source': 'own' if own else 'shared' if shared else 'none',
            'enabled': bool(item.get('enabled', True)), 'builtin': item['id'] in {m['id'] for m in builtin_models()},
        })
    devices_out = []
    for item in devices():
        row = {'id': item['id'], 'kind': item.get('kind'), 'kind_label': DEVICE_KINDS.get(item.get('kind'), item.get('kind')),
               'label': item.get('label') or item['id'], 'enabled': item['enabled'],
               'builtin': item.get('kind') in BUILTIN_DEVICE_KINDS}
        if item.get('kind') == 'worker':
            row.update(url=item.get('url') or '', token_env=item.get('token_env') or '',
                       token_set=bool(env_value(item.get('token_env') or '', file)))
        elif item.get('kind') == 'ssh':
            row.update(ssh=item.get('ssh') or '', ssh_key=item.get('ssh_key') or '', home=item.get('home') or '')
        devices_out.append(row)
    return {
        'models': models_out,
        'rules': {'label': data['rules'].get('label') or '仅规则加花（不调用模型）', 'enabled': bool(data['rules'].get('enabled', True))},
        'default_arranger': default_arranger(),
        'shared_key_set': bool(shared),
        'devices': devices_out,
        'default_device': default_device(),
        'device_kinds': DEVICE_KINDS,
    }


def _text(value: Any, name: str, limit: int, required: bool = True) -> str:
    text = str(value or '').strip()
    if required and not text:
        raise SettingsError(f'{name}不能为空。')
    if len(text) > limit or any(ch in text for ch in '\r\n'):
        raise SettingsError(f'{name}过长或含有换行。')
    return text


def _http_url(value: Any, name: str) -> str:
    url = _text(value, name, 300)
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        raise SettingsError(f'{name}必须是 http(s):// 开头的完整地址。')
    return url


def update_models(body: dict[str, Any], file: Path | None = None) -> dict[str, Any]:
    """Replace the model list. Each item: {id?, model, label, endpoint, enabled, api_key?, clear_key?}."""
    items = body.get('models')
    if not isinstance(items, list) or len(items) > 30:
        raise SettingsError('模型列表格式不对。')
    with _lock:
        data = load()
        current = {m['id']: m for m in data['models']}
        seen, out, secrets = set(), [], []
        for raw in items:
            if not isinstance(raw, dict):
                raise SettingsError('模型列表格式不对。')
            model_name = _text(raw.get('model'), '模型 ID', 120)
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:/@-]*', model_name):
                raise SettingsError(f'模型 ID「{model_name}」只能包含字母、数字和 . _ - : / @。')
            if raw.get('id'):
                ident = str(raw['id'])
                if ident == RULES_ID or not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,63}', ident) or ident in seen:
                    raise SettingsError(f'模型标识「{ident}」无效或重复。')
            else:
                base = _slug(model_name) or 'model'
                ident, n = base, 2
                while ident in seen or ident in current or ident == RULES_ID:
                    ident, n = f'{base}-{n}', n+1
            seen.add(ident)
            previous = current.get(ident, {})
            key_env = previous.get('key_env') or _env_name('WORKBENCH_MODEL_KEY_', ident)
            shared_env = any(m.get('key_env') == key_env for m in data['models'] if m['id'] != ident)
            api_key = str(raw.get('api_key') or '').strip()
            if api_key or raw.get('clear_key'):
                if shared_env:
                    # Other models use the same variable: give this one its own instead of changing theirs.
                    key_env = _env_name('WORKBENCH_MODEL_KEY_', ident)
                secrets.append((key_env, _text(api_key, 'API Key', 400) if api_key else None))
            out.append({'id': ident, 'model': model_name, 'label': _text(raw.get('label'), '显示名称', 60),
                        'endpoint': _http_url(raw.get('endpoint'), '接口地址'), 'key_env': key_env,
                        'enabled': bool(raw.get('enabled', True))})
        rule = body.get('rules') if isinstance(body.get('rules'), dict) else data['rules']
        data['rules'] = {'label': _text(rule.get('label'), '规则加花名称', 60), 'enabled': bool(rule.get('enabled', True))}
        data['models'] = out
        usable = [m['id'] for m in out if m['enabled']] + ([RULES_ID] if data['rules']['enabled'] else [])
        if not usable:
            raise SettingsError('至少要保留一个启用的加花模型或规则加花。')
        chosen = body.get('default_arranger') or data.get('default_arranger')
        if chosen not in usable:
            raise SettingsError('默认加花模型必须是已启用的模型。')
        data['default_arranger'] = chosen
        for name, value in secrets:
            write_env(name, value, file)
        save(data)
    return admin_view(file)


def update_devices(body: dict[str, Any], file: Path | None = None) -> dict[str, Any]:
    """Replace the device list. Built-in devices can be renamed, hidden or reordered; custom ones also added
    or removed. Custom items: {id?, kind: worker|ssh, label, enabled, url?, token?, clear_token?, ssh?, ssh_key?, home?}."""
    items = body.get('devices')
    if not isinstance(items, list) or len(items) > 30:
        raise SettingsError('显卡列表格式不对。')
    with _lock:
        data = load()
        current = {d['id']: d for d in data['devices']}
        seen, out, secrets = set(), [], []
        for raw in items:
            if not isinstance(raw, dict):
                raise SettingsError('显卡列表格式不对。')
            ident = str(raw.get('id') or '')
            previous = current.get(ident)
            kind = previous['kind'] if previous else raw.get('kind')
            label = _text(raw.get('label'), '显卡名称', 80)
            if kind in BUILTIN_DEVICE_KINDS:
                if not previous:
                    raise SettingsError('内置设备不能重复添加。')
                item = {'id': ident, 'kind': kind, 'label': label, 'enabled': bool(raw.get('enabled', True))}
            elif kind in CUSTOM_DEVICE_KINDS:
                if not previous:
                    base = 'dev-'+(_slug(label) or 'gpu')[:24]
                    ident, n = base, 2
                    while ident in current or ident in seen:
                        ident, n = f'{base}-{n}', n+1
                item = {'id': ident, 'kind': kind, 'label': label, 'enabled': bool(raw.get('enabled', True))}
                if kind == 'worker':
                    item['url'] = _http_url(raw.get('url'), '转录服务地址').rstrip('/')
                    item['token_env'] = (previous or {}).get('token_env') or _env_name('WORKBENCH_DEVICE_TOKEN_', ident)
                    token = str(raw.get('token') or '').strip()
                    if token:
                        if len(token) < 16:
                            raise SettingsError('转录服务令牌太短，请复制显卡电脑上显示的完整令牌。')
                        secrets.append((item['token_env'], _text(token, '令牌', 300)))
                    elif raw.get('clear_token'):
                        secrets.append((item['token_env'], None))
                    elif not env_value(item['token_env'], file):
                        raise SettingsError(f'请填写「{label}」的转录服务令牌。')
                else:
                    spec = _text(raw.get('ssh'), 'SSH 地址', 200)
                    if not re.fullmatch(r'[A-Za-z0-9._-]+@[A-Za-z0-9._-]+(:\d{1,5})?', spec):
                        raise SettingsError('SSH 地址格式应为 用户@主机:端口，例如 root@1.2.3.4:22。')
                    item['ssh'] = spec
                    item['ssh_key'] = _text(raw.get('ssh_key'), 'SSH 私钥路径', 300, required=False)
                    item['home'] = _text(raw.get('home'), '服务目录', 200, required=False)
                    if item['home'] and not item['home'].startswith('/'):
                        raise SettingsError('服务目录必须是服务器上的绝对路径。')
            else:
                raise SettingsError('不支持的显卡连接方式。')
            if ident in seen:
                raise SettingsError(f'显卡「{label}」重复。')
            seen.add(ident)
            out.append(item)
        missing = [d['id'] for d in data['devices'] if d.get('kind') in BUILTIN_DEVICE_KINDS and d['id'] not in seen]
        if missing:
            raise SettingsError('内置设备只能停用，不能删除。')
        removed = [d for d in data['devices'] if d['id'] not in seen and d.get('token_env')]
        secrets += [(d['token_env'], None) for d in removed]
        usable = [d['id'] for d in out if d['enabled']]
        if not usable:
            raise SettingsError('至少要保留一个启用的转录设备。')
        chosen = body.get('default_device') or data.get('default_device')
        if chosen not in usable:
            raise SettingsError('默认显卡必须是已启用的设备。')
        data['devices'], data['default_device'] = out, chosen
        for name, value in secrets:
            write_env(name, value, file)
        save(data)
    return admin_view(file)
