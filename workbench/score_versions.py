"""Every score of one song that can be reviewed and published on its own, and which jobs can be reused for a link.

A version is what is on the page: guitar scores differ by transcription model, melody source, embellishment
model and accompaniment style, piano scores by kind and difficulty. Sound, volume and display are not versions.
Its identity is sql_service/score_identity.py; whether it is published is the catalogue's to say.
"""
import threading
import time

from sql_service.score_identity import version_id

from . import jobs

STYLES = {'auto': '弹唱伴奏 · 自动分段', 'arpeggio': '弹唱伴奏 · 分解和弦', 'strum': '弹唱伴奏 · 轻扫弦'}
INPUTS = {'vocal': '分离人声主旋律', 'vocal-refined': '分离精修（高精度）', 'mix': '混音直转', 'mix-refined': '混音直转（优化）'}
ACTIVE = ('queued', 'running')
_cache, _cache_lock = {}, threading.Lock()


def platform(video):
    return 'upload' if (video or {}).get('source') == 'upload' else 'youtube'


def source_of(job):
    """(platform, id) of the recording a job was made from; None for jobs without a stable source."""
    video = job.get('video') or {}
    return (platform(video), video['video_id']) if video.get('video_id') else None


def related(store, job):
    """The jobs of the same recording this job may be shown beside. A public link is the same for everybody;
    an uploaded file's other jobs stay with the account that made them."""
    source = source_of(job)
    if source is None:
        return [job]
    found = [other for other in store.list(None) if source_of(other) == source]
    if source[0] == 'upload':
        root = job.get('comparison_parent') or job['id']
        found = [other for other in found if (other.get('comparison_parent') or other['id']) == root
                 or (job.get('owner_uid') and other.get('owner_uid') == job['owner_uid'])]
    return sorted(found, key=lambda other: other['created_at'])


def stamp(*paths):
    marks = []
    for path in paths:
        try:
            stat = path.stat()
            marks.append((stat.st_mtime_ns, stat.st_size))
        except OSError:
            marks.append(None)
    return tuple(marks)


def cached(key, marks, make):
    with _cache_lock:
        if key in _cache and _cache[key][0] == marks:
            return _cache[key][1]
    value = make()
    with _cache_lock:
        if len(_cache) > 4000:
            _cache.clear()
        _cache[key] = (marks, value)
    return value


def identity(tab):
    return version_id(tab) if tab and (tab.get('events') or tab.get('notes')) else None


def guitar_identity(folder, variant):
    arranged = folder/'arrangement'
    source = arranged/(variant if variant in ('final', *jobs.EMBELLISHMENT_BASES) else f'models/{variant}')

    def make():
        version = jobs.embellishment_version(folder, variant)
        return identity(version and version['tab'])
    return cached((str(folder), variant), stamp(arranged/'final'/'tab.json', *(source/n for n in ('tab.json', 'check.json', 'embellish.json'))), make)


def accompaniment_identity(folder, style):
    transcription = folder/'transcription'
    files = [folder/'arrangement'/'final'/'tab.json', folder/'arrangement'/'final'/'embellish.json', folder/'analysis.json',
             *(transcription/name for name in jobs.ACCOMPANIMENT_NOTES)]

    def make():
        tab = jobs.accompaniment_tab(folder, style, allow_network=False)
        return identity(tab)
    return cached((str(folder), 'accompaniment', style), stamp(*files), make)


def piano_identity(folder, mode, level):
    out = jobs.piano().score_folder(folder, mode)
    out = out if level == 'none' else out/level

    def make():
        version = jobs.piano().version(folder, mode, level)
        return identity(version and version['tab'])
    return cached((str(folder), mode, level), stamp(out/'tab.json', out/'check.json'), make)


def state_of(job):
    return job['state'] if job['state'] in (*ACTIVE, 'failed') else 'missing'


def guitar_versions(store, job):
    model = jobs.transcriber(job)
    name = '吉他 · ' + jobs.TRANSCRIBERS.get(model, model)
    if model == 'dettato':
        name += ' · ' + INPUTS[jobs.dettato_input(job)]
    if job.get('version'):
        name += f" · {job.get('version_label') or job['version']}"
    if job['state'] != 'done':
        return [{'label': name, 'instrument': 'guitar', 'job_id': job['id'], 'state': state_of(job), 'variant': 'final'}]
    folder, items = store.folder(job['id']), []
    for option in jobs.embellishment_options(folder, {}):
        found = guitar_identity(folder, option['id']) if option['ready'] else None
        if found or not option['ready']:
            items.append({'label': f"{name} · {option['label']}", 'variant': option['id'], 'version_id': found})
    for style, label in STYLES.items():
        found = accompaniment_identity(folder, style)
        if found:
            items.append({'label': f'{name} · {label}', 'variant': 'final', 'style': style, 'version_id': found})
    return [{'instrument': 'guitar', 'job_id': job['id'], 'state': 'ready' if item['version_id'] else 'missing', **item} for item in items]


def piano_versions(store, job):
    piano, base = jobs.piano(), {'instrument': 'piano', 'job_id': job['id']}
    if job['state'] != 'done':
        mode = piano.mode_of(job)
        return [{**base, 'label': f'钢琴 · {piano.MODES[mode]}', 'state': state_of(job), 'mode': mode, 'level': 'none'}]
    folder, items = store.folder(job['id']), []
    for mode, label in piano.MODES.items():
        if piano_identity(folder, mode, 'none') is None:
            continue  # This song has no score of that kind.
        for level, text in piano.LEVELS.items():
            found = piano_identity(folder, mode, level)
            items.append({**base, 'label': f'钢琴 · {label}' + ('' if level == 'none' else f' · {text}'), 'mode': mode, 'level': level,
                          'state': 'ready' if found else 'missing', 'version_id': found})
    return items


def versions(store, job):
    """Every version of the job's recording. Scores that are the same on the page are one version, with every
    place it can be opened at in `places`."""
    seen, items = {}, []
    for other in related(store, job):
        for item in (piano_versions if jobs.is_piano(other) else guitar_versions)(store, other):
            place = {key: item.pop(key) for key in ('job_id', 'variant', 'style', 'mode', 'level') if key in item}
            found = item.get('version_id')
            if found and found in seen:
                seen[found]['places'].append(place)
                continue
            item = dict(item, version_id=found, places=[place], created_at=other['created_at'])
            items.append(item)
            if found:
                seen[found] = item
    ready = {item['label'] for item in items if item['state'] == 'ready'}
    # A conversion that failed or was never made says nothing once another one of the same kind is there.
    items = [item for item in items if item['state'] in ('ready', *ACTIVE) or item['label'] not in ready]
    labels = [item['label'] for item in items]
    for item in items:
        if labels.count(item['label']) > 1 and item['state'] == 'ready':
            item['label'] += time.strftime('（%m-%d %H:%M 转换）', time.localtime(item['created_at']))
    return items


def has_score(store, job):
    if job['state'] != 'done':
        return False
    folder = store.folder(job['id'])
    if jobs.is_piano(job):
        return any(piano_identity(folder, mode, 'none') for mode in jobs.piano().MODES)
    return guitar_identity(folder, 'final') is not None


def for_source(store, source):
    """What can be reused for a public recording: a finished job whose score loads, else one that is under way."""
    found = [job for job in store.list(None) if source_of(job) == source]
    done = [job for job in found if has_score(store, job)]
    active = [job for job in found if job['state'] in ACTIVE]
    # The run the conversion started with shows every model and source; a running one shows the furthest progress.
    done.sort(key=lambda job: (bool(job.get('comparison_parent')), -job['created_at']))
    active.sort(key=lambda job: (job['state'] != 'running', bool(job.get('comparison_parent')), job['created_at']))
    return {'done': done[0] if done else None, 'active': active[0] if active else None}


def same_conversion(store, source, wanted):
    """A job of this public recording that already is (or is doing) the conversion asked for.
    wanted: instrument, arranger, models, dettato_input, model_review (guitar) or instrument, arranger (piano)."""
    if source[0] != 'youtube':
        return None
    for job in store.list(None):
        if source_of(job) != source or job.get('comparison_parent') or job.get('version_family'):
            continue
        options = job['options']
        if options.get('instrument', 'guitar') != wanted['instrument'] or options.get('arranger') != wanted['arranger']:
            continue
        if wanted['instrument'] == 'piano':
            runs = [job]
        else:
            if bool(options.get('model_review', True)) != wanted['model_review']:
                continue
            group = jobs.comparison(store, job)
            ids = {item['model']: item['id'] for item in group['models']}
            ids.update({('dettato', item['mode']): item['id'] for item in group['dettato_inputs']})
            keys = [(m, wanted['dettato_input']) if m == 'dettato' else m for m in wanted['models']]
            if not all(ids.get(key) for key in keys):
                continue
            runs = [store.get(ids[key]) for key in keys]
        if all(run['state'] in ACTIVE or has_score(store, run) for run in runs):
            return runs[0]
    return None

