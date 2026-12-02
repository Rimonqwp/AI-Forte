"""The piano pipeline: every model runs on Google Cloud, this Mac only arranges the notes that come back.

Job folder, beside what every job has (jobs.py):
  transcription/notes.json, muscriptor.mid   MuScriptor over the mix (reused from an earlier job of the same audio)
  transcription/piano/piano.json, *.mid      Transkun over the piano stem and over the mix; remote.json, log.txt
  transcription/piano/lead.wav               the lead singer without harmonies, for the tune's octaves and syllables
  transcription/piano/tune.npz, harmony.json the tune's note probabilities and the chords, by SheetSage2-Refined
  transcription/piano/beats.json             the beats and bars it follows through free time (piano_beats.py)
  arrangement/piano/<solo|original>/         tab.json (piano-score-v1), check.json, MIDI files, MusicXML
    <easy|medium|hard>/                      the same files of each level, with its expression (piano_levels.py)
    flow.json, flow_request.json             what did not flow in the score, what was mended, and who chose it
    levels.json, levels_request.json         who planned the levels and how; what was sent to the arranging model
"""
import concurrent.futures
import threading
import time

from . import jobs, lyrics, media, piano_arrange, piano_beats, piano_cloud, piano_export, piano_flow, piano_lead, piano_levels, piano_polish, piano_ring, piano_smooth, piano_tune, piano_voice, remote
from .analysis import analyse
from .audio_grid import calibrate_grid

STEPS = [('download', '获取视频音频'), ('model', '连接 Google Cloud'), ('transcribe', '云端转录与主唱分离'),
         ('analyse', '估计节拍与调性'), ('arrange', '编配左右手'), ('flow', '流畅度检查'),
         ('check', '可弹性检查与导出'), ('levels', '难易度与听感优化')]
MODES = piano_arrange.MODES
NAMES = {'muscriptor': 'MuScriptor', 'piano': 'Transkun', 'lead': '主唱分离', 'tune': 'SheetSage2', 'beats': 'SheetSage2 拍点'}
PIANO = 'transcription/piano/piano.json'
LEAD = 'transcription/piano/lead.wav'
TUNE = ['transcription/piano/tune.npz', 'transcription/piano/harmony.json']
BEATS = 'transcription/piano/beats.json'


def score_folder(folder, mode):
    return folder/'arrangement'/'piano'/mode


def mode_of(job):
    return job['options'].get('piano_mode') or 'solo'


class PianoPipeline(jobs.Pipeline):
    STEPS = STEPS

    def do_model(self, job):
        self.step('model', 'running', .3, '连接 Google Cloud')
        wav = self.folder/'source'/'song.wav'
        digest = jobs.audio_digest(wav)

        def same_audio(folder):
            other = folder/'source'/'song.wav'
            return other.is_file() and jobs.audio_digest(other) == digest
        video = job['video']['video_id']
        # A job resumed after a restart already has what it downloaded.
        have_mix = (self.folder/'transcription'/'notes.json').is_file() or bool(self.reuse(
            video, ['transcription/notes.json', 'transcription/muscriptor.mid'],
            lambda folder: jobs.with_vocal_pass(folder) and same_audio(folder)))
        have_piano = (self.folder/PIANO).is_file() or bool(self.reuse(
            video, [PIANO, 'transcription/piano/piano-stem.mid', 'transcription/piano/piano-mix.mid'],
            lambda folder: same_audio(folder)))
        # An earlier transcription without singing needs no singer separated.
        sung = not have_mix or any(n['instrument'] == 'voice' for n in jobs.read_json(self.folder/'transcription'/'notes.json')['notes'])
        have_lead = not sung or (self.folder/LEAD).is_file() or bool(self.reuse(video, [LEAD], same_audio))
        have_tune = all((self.folder/name).is_file() for name in TUNE) or bool(self.reuse(video, TUNE, same_audio))
        have_beats = (self.folder/BEATS).is_file() or bool(self.reuse(video, [BEATS], same_audio))
        self.parts = [part for part, have in (('muscriptor', have_mix), ('piano', have_piano), ('lead', have_lead), ('tune', have_tune),
                                              ('beats', have_beats)) if not have]
        self.remote = None
        if not self.parts:
            self.step('model', 'done', 1, '沿用这份音频之前的云端转录，不再使用 GPU')
            return
        self.remote = piano_cloud.find()
        self.step('model', 'done', 1, self.remote['detail'])

    def do_transcribe(self, job):
        if not self.remote:
            self.step('transcribe', 'done', 1, '沿用之前的云端转录和主唱音轨')
            return
        out = self.folder/'transcription'/'piano'
        out.mkdir(parents=True, exist_ok=True)
        wav, client = self.folder/'source'/'song.wav', self.remote['client']
        parts = self.parts
        started, shown = time.time(), [0.]

        def uploaded(fraction):
            if fraction-shown[0] >= .1 or fraction >= 1:
                shown[0] = fraction
                self.step('transcribe', detail=f'上传音频到 Google Cloud：{fraction*100:.0f}%')
        self.step('transcribe', 'running', 0, f'上传音频到 Google Cloud（{wav.stat().st_size >> 20} MB）')
        worker = self.resumable(client, out)
        if worker:
            parts = jobs.read_json(out/'remote.json', {}).get('parts', parts)
            self.step('transcribe', detail='继续等待 Google Cloud 上的转录')
        else:
            try:
                worker = client.upload(wav, job['video'].get('video_id', ''), uploaded, parts=parts)['id']
            except remote.RemoteError as exc:
                raise RuntimeError(f'上传失败：{exc}') from None
            self.log(f'Google Cloud 钢琴任务 {worker}：已上传，{" + ".join(NAMES[part] for part in parts)}')
        sent = {'device': self.remote['device'], 'host': self.remote.get('host'), 'url': self.remote.get('url'),
                'worker_job': worker, 'parts': parts}
        jobs.write_json(out/'remote.json', dict(sent, state='running'))
        try:
            status = self.follow(client, worker)
        except jobs.Cancelled:
            try:
                client.cancel(worker)
            except remote.RemoteError:
                pass
            jobs.write_json(out/'remote.json', dict(sent, state='cancelled'))
            raise
        except RuntimeError:
            jobs.write_json(out/'remote.json', dict(sent, state='failed'))
            raise
        self.step('transcribe', detail='从 Google Cloud 取回转录结果')
        mix = self.folder/'transcription'
        wanted = [('log.txt', out)]
        for part in parts:
            if part in piano_cloud.OPTIONAL and piano_cloud.PARTS[part][0] not in status.get('made', ()):
                self.log(f"{NAMES[part]} 未完成，{'拍点沿用转录音符的估计' if part == 'beats' else '主旋律改用其余的转录结果'}")
                continue
            wanted += [(name, mix if part == 'muscriptor' else out) for name in piano_cloud.PARTS[part]]
        for name, folder in wanted:
            try:
                client.download(worker, name, folder/name)
            except remote.RemoteError as exc:
                raise RuntimeError(f'取回 {name} 失败：{exc}') from None
        jobs.write_json(out/'remote.json', dict(sent, state='done', gpu_seconds=status.get('seconds'), timings=status.get('timings'),
                                                total_seconds=round(time.time()-started, 1)))
        self.step('transcribe', 'done', 1, f"完成 {'、'.join(NAMES[part] for part in parts)}，GPU 用时 {status.get('seconds') or 0:.0f} 秒，"
                  f'共 {(time.time()-started)/60:.1f} 分钟（含排队和传输）')

    def follow(self, client, worker):
        failures = 0
        while True:
            time.sleep(1)
            try:
                status = client.status(worker)
                failures = 0
            except remote.RemoteError as exc:
                failures += 1
                if failures >= 30:
                    raise RuntimeError(f'与 Google Cloud 的连接中断：{exc}') from None
                self.step('transcribe', detail=f'暂时连接不到 Google Cloud，重试中（{failures}/30）')
                continue
            if status['state'] == 'done':
                return status
            if status['state'] in ('failed', 'cancelled'):
                raise RuntimeError(f"Google Cloud 转录失败：{status.get('error') or status['state']}")
            if status.get('total'):
                self.step('transcribe', progress=status['completed']/status['total'],
                          detail=f"MuScriptor：第 {status['completed']}/{status['total']} 段（每段 5 秒）")
            else:
                self.step('transcribe', detail=status.get('detail') or 'Google Cloud 正在转录')

    def do_analyse(self, job):
        self.step('analyse', 'running', .2, '从转录音符估计节拍和调性')
        self.notes = jobs.read_json(self.folder/'transcription'/'notes.json')['notes']
        self.piano = jobs.read_json(self.folder/PIANO)
        self.analysis = analyse(self.notes)
        try:
            # Onset strength only; the beat model stays off because it would run on this Mac.
            self.analysis.update(calibrate_grid(self.folder/'source'/'song.wav', self.analysis, allow_model=False))
        except Exception as exc:
            self.log('音频节拍核对未完成，沿用转录拍点：'+str(exc))
        self.follow_beats()
        jobs.write_json(self.folder/'analysis.json', self.analysis)
        a = self.analysis
        self.step('analyse', 'done', 1, f"{a['bpm']:g} BPM，{a['key']['name']} 调（{'大调' if a['key']['mode'] == 'major' else '小调'}）")

    def follow_beats(self):
        """The beats of passages that leave the song's tempo, such as a free introduction."""
        path = self.folder/BEATS
        if not path.is_file():
            return
        try:
            changes = piano_beats.follow(self.analysis, jobs.read_json(path), self.notes)
        except Exception as exc:
            self.log('拍点识别的结果无法使用，沿用转录拍点：'+str(exc))
            return
        self.analysis.update(changes)
        if changes:
            spans = '、'.join(f'{a:.0f}–{b:.0f} 秒' for a, b in changes['beat_model']['passages'])
            self.log('拍点改用 SheetSage2：'+(f'速度自由的段落 {spans}' if spans else '')+('，小节线按其重新对齐' if changes['beat_model']['bar_moved'] else ''))

    def do_arrange(self, job):
        """Both kinds of score come from the same notes, so the other one is ready to switch to."""
        self.step('arrange', 'running', .1, '分配左右手')
        title = job['video']['suggestion']['title'] or job['video']['title']
        self.scores, self.unavailable = {}, {}
        try:
            notes = piano_voice.measure(self.folder/'source'/'song.wav', self.notes)
        except Exception as exc:
            notes = self.notes
            self.log('主唱与和声的录音核对未完成，按音高连贯性挑选主旋律：'+str(exc))
        piano = self.ringing()
        heard, harmony = self.heard_tune()
        lead = self.lead_singing(job, notes, heard)
        tune = piano_tune.played(heard, [n for n in notes if n['instrument'] == 'voice']) if heard else ()
        for mode, label in MODES.items():
            try:
                self.scores[mode] = piano_arrange.make(mode, notes, piano, self.analysis, title, lead, tune, harmony)
            except piano_arrange.PianoError as exc:
                self.unavailable[mode] = str(exc)
                self.log(f'{label}：{exc}')
        wanted = mode_of(job)
        if not self.scores:
            raise RuntimeError(self.unavailable[wanted])
        self.shown = wanted if wanted in self.scores else next(iter(self.scores))
        score, report = self.scores[self.shown]
        detail = f"{MODES[self.shown]}：{score['bars']} 小节，右手 {report['right']} 个音，左手 {report['left']} 个音"
        if self.shown != wanted:
            self.step('arrange', 'warning', 1, f'{self.unavailable[wanted]}已改为{MODES[self.shown]}。{detail}')
        else:
            self.step('arrange', 'done', 1, detail)

    def ringing(self):
        """Transkun's notes with how they fade in the recording, which tells of pedal it did not hear."""
        try:
            path = self.folder/'source'/'song.wav'
            return dict(self.piano, **{name: dict(self.piano[name], notes=piano_ring.measure(path, self.piano[name]['notes'])) for name in ('stem', 'mix')})
        except Exception as exc:
            self.log('钢琴余音的录音核对未完成，踏板沿用转录：'+str(exc))
            return self.piano

    def heard_tune(self):
        """(what SheetSage2-Refined heard of the tune or None, its chords)."""
        path, chords = (self.folder/name for name in TUNE)
        if not path.is_file():
            return None, ()
        try:
            return piano_tune.read(path), jobs.read_json(chords)['chords']
        except Exception as exc:
            self.log('主旋律与和弦识别的结果无法读取，改用其余的转录结果：'+str(exc))
            return None, ()

    def lead_singing(self, job, notes, heard=None):
        """The sung tune as SheetSage2-Refined heard it, else measured from the separated lead, or [] to take it from the transcription."""
        path = self.folder/LEAD
        voice, scale = [n for n in notes if n['instrument'] == 'voice'], piano_arrange.key_scale(self.analysis)
        lines, wave = (), None
        try:
            if path.is_file():
                lines, wave = self.lyric_lines(job), piano_lead.read(path)
        except Exception as exc:
            self.log('主唱音轨无法读取：'+str(exc))
        source = '参考同步歌词的字数' if lines else '没有同步歌词'
        if heard is not None:
            try:
                found = piano_tune.sung(heard, voice, wave, scale, lines)
                if found:
                    self.log(f'SheetSage2 识别出 {len(found)} 个旋律音（{source}）')
                    return found
                if voice:
                    self.log('SheetSage2 的旋律与转录的人声对不上，改用主唱音轨')
            except Exception as exc:
                self.log('SheetSage2 的旋律整理未完成，改用主唱音轨：'+str(exc))
        if wave is None:
            return []
        try:
            found = piano_lead.lead_notes(wave, voice, scale, lines)
        except Exception as exc:
            self.log('主唱音高测量未完成，主旋律沿用转录的人声：'+str(exc))
            return []
        self.log(f'按主唱音轨切分出 {len(found)} 个旋律音（{source}）' if found else '主唱音轨与转录的人声对不上，主旋律沿用转录的人声')
        return found

    def lyric_lines(self, job):
        """[(seconds, syllables)] of the song's synchronised lyrics, or [] without any."""
        try:
            info = {**(jobs.read_json(self.folder/'source'/'info.json') or {}), **(job.get('video') or {})}
            network = bool(media.VIDEO_ID.match(str(info.get('video_id') or ''))) or info.get('source') == 'upload'
            found = lyrics.fetch_synced_lrc(info, cache_dir=jobs.LOCAL_CACHE.parent/'lyrics', allow_network=network)
            return [(t, len(lyrics.tokenize_phrase(text))) for t, text in lyrics.parse_lrc_lines(found or '')]
        except Exception as exc:
            self.log('没有取得同步歌词：'+str(exc))
            return []

    def do_flow(self, job):
        """The scores are mended where they do not flow, before anything is made of them."""
        model, key = job['options'].get('arranger') or 'rules', None
        if model != 'rules':
            key = self.runner.keys.get(self.id) or self.runner.relay_keys().get(model)
        self.step('flow', 'running', .2, '对照录音检查' if model == 'rules' else f'对照录音检查，请 {model} 修补不流畅的地方')
        with concurrent.futures.ThreadPoolExecutor(len(MODES)) as pool:
            found = dict(zip(self.scores, pool.map(lambda mode: self.flow_of(mode, model, key), self.scores)))
        key = None
        error = next((about['error'] for about in found.values() if about and about['error']), None)
        about = found[self.shown]
        self.step('flow', 'warning' if error or not about else 'done', 1, error or (mended(about)+(f'，由 {model} 检查' if about['status'] == 'model' else '') if about else '没有做完，谱子保持原样'))

    def flow_of(self, mode, model, key):
        score, report = self.scores[mode]
        try:
            score, about = smooth(self.folder, mode, score, model, key)
        except Exception as exc:
            self.log(f'{MODES[mode]}：流畅度检查没有做完：{exc}')
            return None
        self.scores[mode] = score, dict(report, **piano_arrange.report_for(score, piano_arrange.check(score)))
        self.log(f"{MODES[mode]}：{about['error'] or mended(about)}"+(f"（{about['summary']}）" if about['summary'] else ''))
        return about

    def do_check(self, job):
        self.step('check', 'running', .2, '检查两只手并导出')
        composer = (job['video'].get('suggestion') or {}).get('composer') or ''
        for mode, (score, report) in self.scores.items():
            folder = score_folder(self.folder, mode)
            piano_export.export(folder, score, composer)
            jobs.write_json(folder/'tab.json', score)
            jobs.write_json(folder/'check.json', report)
        jobs.write_json(self.folder/'arrangement'/'piano'/'modes.json', {'shown': self.shown, 'unavailable': self.unavailable})
        problems = self.scores[self.shown][1]['problems']
        self.step('check', 'done' if not problems else 'warning', 1,
                  '0 个问题，按规则判断可以弹奏' if not problems else f'{len(problems)} 个问题')

    def do_levels(self, job):
        """The three levels of each score. They are an addition: whatever goes wrong here leaves the job finished."""
        model = job['options'].get('arranger') or 'rules'
        key = None
        if model != 'rules':
            key = self.runner.keys.pop(self.id, None) or self.runner.relay_keys().get(model)
        self.step('levels', 'running', .1, '按规则编排三档难易度' if model == 'rules' else f'请 {model} 设计力度、织体和表情')
        with concurrent.futures.ThreadPoolExecutor(len(MODES)) as pool:
            done = list(pool.map(lambda mode: self.levels_of(mode, model, key), self.scores))
        key = None
        failed = [error for error in done if error]
        names = '、'.join(piano_levels.LEVELS.values())
        if not failed:
            self.step('levels', 'done', 1, f'{names}三档已生成，按规则编排' if model == 'rules' else f'{names}三档已生成，表情由 {model} 设计')
        else:
            self.step('levels', 'warning', 1, failed[0])

    def levels_of(self, mode, model, key):
        """What went wrong, or None."""
        try:
            error = make_levels(self.folder, mode, model, key)['error']
        except Exception as exc:
            error = f'难易度没有生成：{exc}'
        if error:
            self.log(f'{MODES[mode]}：{error}')
        return error


LEVELS = {'none': '无', **piano_levels.LEVELS}
MENDED = {'gap': '接上 {} 处断音', 'pedal': '补了 {} 个半小节的踏板', 'scatter': '合并 {} 个拆散的和弦', 'faint': '提亮 {} 个过轻的旋律音',
          'balance': '调整 {} 段力度'}
_making = threading.Lock()


def mended(about):
    """What the check of the flow did, in words."""
    return '、'.join(MENDED[kind].format(count) for kind, count in about['done'].items()) or '没有需要修的地方'


def recording_of(folder, score):
    """(the recording's loudness, per bar as well), as far as it can be read."""
    path = folder/'source'/'song.wav'
    try:
        return piano_flow.Recording(path, (jobs.read_json(folder/'transcription'/'notes.json') or {}).get('notes', ())), piano_levels.loudness(path, score)
    except Exception:
        return None, []  # The notes alone are judged then.


def smooth(folder, mode, score, model, key):
    """(the score, what was mended in it); what was asked and answered is kept beside the score."""
    recording, loud = recording_of(folder, score)
    score, about, request = piano_smooth.make(score, score.get('title') or '', model, key, recording, loud)
    out = score_folder(folder, mode)
    out.mkdir(parents=True, exist_ok=True)
    if request:
        jobs.write_json(out/'flow_request.json', request)
    jobs.write_json(out/'flow.json', about)
    return score, about


def make_levels(folder, mode, model, key):
    """Plan, build and save the levels of a finished score; also for jobs from before there were any. Such a score is
    made to flow first."""
    out = score_folder(folder, mode)
    score = jobs.read_json(out/'tab.json')
    if not score:
        raise RuntimeError('这首歌没有这种钢琴谱。')
    info = jobs.read_json(folder/'source'/'info.json') or {}
    video = (jobs.read_json(folder/'job.json') or {}).get('video') or {}
    composer = ((video.get('suggestion') or info.get('suggestion') or {}).get('composer')) or ''
    if jobs.read_json(out/'flow.json', {}).get('status') not in ('model', model):
        score, _ = smooth(folder, mode, score, model, key)
        with _making:
            piano_export.export(out, score, composer)
            jobs.write_json(out/'tab.json', score)
            jobs.write_json(out/'check.json', dict(jobs.read_json(out/'check.json', {}), **piano_arrange.report_for(score, piano_arrange.check(score))))
    recording, loud = recording_of(folder, score)
    about, made, request = piano_polish.make(score, score.get('title') or '', model, key, loud, recording)
    with _making:
        piano_polish.save(out, made, composer)
        if request:
            jobs.write_json(out/'levels_request.json', request)
        jobs.write_json(out/'levels.json', about)
    return about


def levels_info(folder, mode):
    """What the difficulty selector needs: which levels are ready and who made them."""
    out = score_folder(folder, mode)
    about, flow = jobs.read_json(out/'levels.json', {}), jobs.read_json(out/'flow.json')
    return {'flow': {'text': (flow['error'] or '').rstrip('。') or mended(flow), 'summary': flow['summary'],
                     'model': flow['model'] if flow['status'] == 'model' else None} if flow else None,
            'items': [{'id': level, 'label': label, 'ready': level == 'none' or (out/level/'tab.json').is_file()} for level, label in LEVELS.items()],
            'status': about.get('status'), 'model': about.get('model'), 'error': about.get('error'), 'summary': (about.get('plan') or {}).get('summary', '')}


def modes(folder):
    """The scores the review page can switch between."""
    saved = jobs.read_json(folder/'arrangement'/'piano'/'modes.json', {})
    return [{'id': mode, 'label': label, 'ready': (score_folder(folder, mode)/'tab.json').is_file(),
             'reason': saved.get('unavailable', {}).get(mode), 'levels': levels_info(folder, mode)} for mode, label in MODES.items()]


def version(folder, mode, level='none'):
    """{mode, level, tab, check, files} of one score, or None when the song has none of that kind."""
    if mode not in MODES or level not in LEVELS:
        return None
    out = score_folder(folder, mode)
    if level != 'none':
        out = out/level
    tab, check = jobs.read_json(out/'tab.json'), jobs.read_json(out/'check.json')
    if not (tab and check):
        return None
    prefix = f'piano-{mode}-' + ('' if level == 'none' else f'{level}-')
    return {'mode': mode, 'level': level, 'tab': tab, 'check': check,
            'files': {prefix+name: (folder/jobs.FILES[prefix+name]).exists() for name in ('xml', 'midi', 'right', 'left')}}


def result(store, job):
    folder = store.folder(job['id'])
    saved = jobs.read_json(folder/'arrangement'/'piano'/'modes.json', {})
    shown = version(folder, saved.get('shown') or mode_of(job)) or {}
    return {'job': job, 'analysis': jobs.read_json(folder/'analysis.json'), 'tab': shown.get('tab'), 'check': shown.get('check'),
            'piano_mode': shown.get('mode'), 'piano_modes': modes(folder), 'versions': [], 'rules_tab': None, 'embellish': None,
            'video': jobs.read_json(folder/'source'/'info.json'),
            'files': {name: (folder/path).exists() for name, path in jobs.FILES.items()}}
