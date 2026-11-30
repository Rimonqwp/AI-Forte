"""Shared administrator labels, stored beside workbench data without changing Auth claims."""
from __future__ import annotations

import json
import threading
import unicodedata
import uuid
from pathlib import Path

from fastapi import HTTPException

from . import jobs

COLORS = frozenset({'coral', 'sage', 'purple', 'teal', 'sand', 'orange'})
_lock = threading.RLock()


def _read(root: Path) -> dict:
    path = root / 'user_tags.json'
    if not path.exists():
        return {'tags': [], 'assignments': {}}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(data, dict) or not isinstance(data.get('tags'), list) or not isinstance(data.get('assignments'), dict):
            raise ValueError('invalid tag store')
        return data
    except (OSError, ValueError):
        raise HTTPException(503, '用户标签数据暂时无法读取，请稍后重试。') from None


def _write(root: Path, data: dict) -> None:
    jobs.write_json(root / 'user_tags.json', data)


def _tag(data: dict, tag_id: str) -> dict:
    tag = next((item for item in data['tags'] if item['id'] == tag_id), None)
    if tag is None:
        raise HTTPException(404, '该标签已不存在，请刷新后重试。')
    return tag


def _validated(data: dict, name: str, color: str, exclude: str = '') -> tuple[str, str]:
    name = name.strip()
    if not 1 <= len(name) <= 24 or any(unicodedata.category(char).startswith('C') for char in name):
        raise HTTPException(422, '标签名称须为 1 至 24 个可见字符。')
    key = unicodedata.normalize('NFKC', name).casefold()
    if any(item['id'] != exclude and unicodedata.normalize('NFKC', item['name']).casefold() == key for item in data['tags']):
        raise HTTPException(409, '已有同名标签，请使用其他名称。')
    if color not in COLORS:
        raise HTTPException(422, '请选择有效的标签颜色。')
    return name, color


def snapshot(root: Path) -> dict:
    with _lock:
        return _read(root)


def for_user(data: dict, uid: str) -> list[dict]:
    selected = set(data['assignments'].get(uid, []))
    return [dict(tag) for tag in data['tags'] if tag['id'] in selected]


def create(root: Path, name: str, color: str) -> dict:
    with _lock:
        data = _read(root)
        name, color = _validated(data, name, color)
        if len(data['tags']) >= 200:
            raise HTTPException(422, '最多可创建 200 个自定义标签。')
        tag = {'id': uuid.uuid4().hex, 'name': name, 'color': color}
        data['tags'].append(tag)
        _write(root, data)
        return tag


def update(root: Path, tag_id: str, name: str, color: str) -> dict:
    with _lock:
        data = _read(root)
        tag = _tag(data, tag_id)
        name, color = _validated(data, name, color, exclude=tag_id)
        tag.update(name=name, color=color)
        _write(root, data)
        return tag


def delete(root: Path, tag_id: str) -> dict:
    with _lock:
        data = _read(root)
        _tag(data, tag_id)
        data['tags'] = [tag for tag in data['tags'] if tag['id'] != tag_id]
        data['assignments'] = {
            uid: [item for item in ids if item != tag_id]
            for uid, ids in data['assignments'].items() if any(item != tag_id for item in ids)
        }
        _write(root, data)
        return {'ok': True}


def assign(root: Path, uid: str, tag_ids: list[str]) -> dict:
    with _lock:
        data = _read(root)
        ids = list(dict.fromkeys(tag_ids))
        if len(ids) > 20:
            raise HTTPException(422, '每位用户最多分配 20 个自定义标签。')
        for tag_id in ids:
            _tag(data, tag_id)
        if ids:
            data['assignments'][uid] = ids
        else:
            data['assignments'].pop(uid, None)
        _write(root, data)
        return {'uid': uid, 'custom_tags': for_user(data, uid)}


def batch_assign(root: Path, uids: list[str], add: list[str], remove: list[str]) -> dict[str, list[dict]]:
    """Add and remove tags for many users in one write: either every user changes or none does."""
    with _lock:
        data = _read(root)
        add = list(dict.fromkeys(add))
        drop = set(remove)
        for tag_id in [*add, *drop]:
            _tag(data, tag_id)
        if drop.intersection(add):
            raise HTTPException(422, '同一个标签不能同时添加和移除。')
        planned: dict[str, list[str]] = {}
        for uid in dict.fromkeys(uids):
            ids = [item for item in data['assignments'].get(uid, []) if item not in drop]
            ids += [item for item in add if item not in ids]
            planned[uid] = ids
        over = sum(len(ids) > 20 for ids in planned.values())
        if over:
            raise HTTPException(422, f'有 {over} 位用户的自定义标签将超过 20 个，请先移除部分标签。')
        for uid, ids in planned.items():
            if ids:
                data['assignments'][uid] = ids
            else:
                data['assignments'].pop(uid, None)
        _write(root, data)
        return {uid: for_user(data, uid) for uid in planned}
