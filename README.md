# 弦迹 · YouTube 旋律转吉他谱

## 谱芽岛转谱工作台（本机 MuScriptor + Claude Opus 5.5）

在网站首页或曲库搜索框粘贴 YouTube 链接，会打开 `#workbench` 工作台：先显示视频信息，选择乐器（吉他指弹六线谱，或[双手钢琴谱](#双手钢琴谱)）。选吉他时再选加花模型（默认 Claude Opus 5.5），然后在本机运行：

1. yt-dlp 下载音频，转成 44.1 kHz WAV；
2. MuScriptor large 在本机转录全部乐器（Apple MPS，约 3–10 分钟一首；首次会把 `models/muscriptor-large` 权重复制到本机硬盘缓存）；
3. 从转录音符估计速度、小节起点和调性，按顺阶和弦编出旋律 + 低音 + 内声部，规则放入泛音、击勾滑、揉弦和乐句间装饰音；
4. 把这些加花候选（只有音符、和弦和候选编号，不含音频或链接）经中转站 `https://happyapi.org/v1/chat/completions` 发给 `claude-opus-5-5` 挑选；模型只能保留或去掉候选，不能改音；
5. 重新做可弹性检查，导出 GP5、MIDI（整体 / 旋律 / 伴奏）和文字谱，在页面上显示六线谱，可与原曲对照试听。

检查无误后填写歌名、原唱、作词、作曲等信息并发布：歌曲、来源视频、编配作者、模型和完整六线谱写入曲库数据库，封面使用视频缩略图，之后可以在曲库搜索并在歌曲页面练习。发布需要登录正式账号。

```sh
./scripts/start_workbench.sh          # 首次运行会在 ~/Library/Caches/puyadao-workbench/venv 建立环境
cd classroom && npm run dev            # Vite 把 /api/workbench 转到 127.0.0.1:8010
```

- 加花模型可选 Claude Opus 5.5（默认，`https://happyapi.org`）或 Gemini 4 Argon（`https://cn.happyapi.org`），两者用同一份提示和候选，结果可直接对比；地址可用 `.env` 的 `WORKBENCH_OPUS_ENDPOINT`、`WORKBENCH_GEMINI_ENDPOINT` 修改。不同密钥开通的模型不同，没开通时会注明并改用规则加花。
- 转录设备可选本机 Mac 或局域网里的 RTX 4060 Ti 电脑。在那台 Windows 电脑上双击 `scripts\start_gpu_worker.bat`（可直接从共享文件夹 `\\192.168.50.4\...\FYP\scripts` 运行）：第一次会在 `%LOCALAPPDATA%\puyadao-workbench` 建立 CUDA 版 torch 环境（需 Python 3.11–3.14，推荐 3.12；显卡驱动需支持 CUDA 13.2）并把权重复制到本机硬盘，之后在 8011 端口启动转录服务，把地址和令牌写进 `.runtime/gpu-worker.json`，Mac 工作台从共享文件夹读到后就会显示这个选项。Windows 防火墙第一次询问时要允许 Python 在专用网络通信。若 Mac 读不到这个文件，把窗口里显示的 `WORKBENCH_GPU_URL`、`WORKBENCH_GPU_TOKEN` 写进 Mac 的 `.env`。选 4060 Ti 时音频经局域网上传，转好的音符、MIDI 和日志自动传回本机任务文件夹（另记 `transcription/remote.json`），那台电脑也在 `%LOCALAPPDATA%\puyadao-workbench\jobs` 留一份。
- 也可以用租来的云 GPU（已在 AutoDL 的 RTX 5090 上配置）。服务器上的文件在系统盘的 `/root/puyadao`（AutoDL 保存镜像时只带系统盘，这样把镜像复制到新实例后代码、环境和权重都还在；第一台服务器用的是数据盘 `/root/autodl-tmp/puyadao`，也兼容）：`install.sh` 建立 CUDA 版 torch 环境，`start.sh` 在后台启动转录服务（只监听服务器自己的 127.0.0.1:8011，停了会自动重启），`autodl.sh` 复制为 `/etc/autodl.sh` 后，实例每次开机都自动运行 `start.sh`；脚本原件在 `scripts/cloud_worker/`。Mac 的 `.env` 写 `WORKBENCH_CLOUD_SSH=root@主机:端口`（多台服务器用逗号分隔，工作台用第一台连得上的）和 `WORKBENCH_CLOUD_KEY=~/.ssh/puyadao_cloud` 后，工作台会出现“云 GPU 服务器”选项：它自己用这把 SSH 钥匙打开隧道，经隧道读取服务器上的令牌，不对公网开放端口，令牌也不存在 Mac 上。云服务器按开机时间计费，用完请在控制台关机。
- 也可以用 Google Cloud Run 的 RTX PRO 6000（按需启动，转完自动关机）。`scripts/deploy_muscriptor_gpu.py 项目ID --write-env`（默认新加坡 `asia-southeast1`）建立私有存储桶（权重放在 `models/`，每首歌的文件在 `jobs/` 下、7 天后自动删除）、只能访问这个桶的服务账号、镜像和 Cloud Run 任务 `muscriptor-gpu`（20 vCPU / 80 GiB / 1 张 RTX PRO 6000，不选跨可用区冗余），并在 `.env` 写入 `WORKBENCH_GCP_JOB`、`WORKBENCH_GCP_BUCKET`。工作台选“Google Cloud RTX PRO 6000”时，把音频上传到桶里，再为这首歌启动一次任务执行：GPU 实例只为它开机（等待分配和拉取镜像一般 1–4 分钟，容器启动前不计费），从桶里复制 float16 权重（2.7 GB，Cloud Run 读桶约 50 MB/s，约 1 分钟）、转录、把结果写回桶里后退出，计费随之停止；20 秒片段实测计费约 95 秒（约 0.1 美元），音符与 float32 权重完全相同；Mac 用 gcloud 当前登录的账号调用 Google 的接口，不另存密钥。新加坡每小时约 3.82 美元（GPU 1.58 + CPU 1.56 + 内存 0.69），爱荷华和荷兰约 3.19 美元，但从这里上传下载慢约一倍。容器代码在 `workbench/cloud_job.py` 和 `cloud/muscriptor_gpu/`。
- 中转站密钥：每个加花模型各用一把，写在 `.env` 的 `WORKBENCH_OPUS_KEY=...`（Claude Opus 5.5）和 `WORKBENCH_GEMINI_KEY=...`（Gemini 4 Argon），改完重启工作台；`WORKBENCH_RELAY_KEY` 仍可作为两者共用的备选。某个模型没有密钥时，页面会让你只为这一次任务输入；密钥不写入任务记录，也不会经接口返回。没有密钥时保留全部规则加花，并在结果中注明。
- 人声第二遍：伴奏和人声音区重叠时，MuScriptor 常把歌声标成钢琴、长笛或吉他（《你，好不好？》2,615 个音里只有 34 个人声，指弹主旋律几乎都取自钢琴伴奏）。所以整曲转完后再用 Demucs（htdemucs）分离人声，用同一个模型限定只输出人声转第二遍；这些音取代第一遍的人声，第一遍里与之同音高、起音相差 80 毫秒内的其它乐器音视为标错的歌声删除（`workbench/vocals.py`）。不限定乐器时模型在分离后的人声上也会把最后的副歌改叫吉他，所以必须限定。那首歌的六线谱主旋律由 29 个人声音、577 个钢琴音变为 413 个人声音、115 个钢琴音（钢琴只补没人唱的间奏）。Google Cloud 上多约 30 秒（分离 7 秒）；没装 Demucs 的环境跳过这一步并在 notes.json 里注明，`MUSCRIPTOR_VOCAL_PASS=0` 可关闭。之前转过的歌在没有人声第二遍时会重新转录一次。
- 全部中间文件保存在 `.runtime/workbench/<任务ID>/`：原始音频、WAV、封面、MuScriptor 音符和 MIDI、节拍调性分析、规则全加花版、不加花版、最终版、模型请求与选择结果。同一视频再次转换会沿用已下载的音频和转录。
- 曲库新表 `catalog_song_sources`、`catalog_scores` 需在部署数据服务前由管理员执行 `scripts/prepare_content_database.py --grant-role <服务账号角色>` 建立。本机试发布可运行 `scripts/dev_content_service.py`（SQLite，测试账号），再用 `PUYADAO_CONTENT_PROXY=http://127.0.0.1:8020 npm run dev`。
- MuScriptor 权重为 CC BY-NC 4.0，仅限非商业用途；只转换你有权使用的音乐。速度、调性、和弦和旋律都是自动估计，可弹性检查是经验规则，未经真人试弹。

### 双手钢琴谱

乐器选“钢琴”后，一次转换同时得到两种谱，可随时切换，不再花 GPU 费用：

- **独奏改编**：右手弹主旋律（有人声就用人声）和旋律下方有依据的和音，左手弹转录到的低音与伴奏音型，缺依据时才按和弦补分解和弦。
- **原曲钢琴**：只还原录音里的钢琴，用动态规划分给左右手。录音里钢琴太少时会注明，只给独奏改编。

所有模型都在 Google Cloud 上运行，本机只做节拍调性、编配、检查和导出；Google Cloud 不可用时任务直接报错，不会改用本机，后端也拒绝其它设备。沿用上面的 Cloud Run 任务 `muscriptor-gpu`，不新建任务、不重建镜像：每次执行用启动参数换成 `workbench/piano_runner.py`，一次开机跑完 MuScriptor（含人声第二遍）、htdemucs_6s 分离钢琴、[Transkun](https://github.com/Yujia-Yan/Transkun)（MIT，给出力度和踏板）、主唱分离和 SheetSage2-Refined（主旋律、和弦与拍点）。第一次执行会把 Transkun 的依赖和 htdemucs_6s 存进桶里的 `models/piano/`，主唱分离的权重存进 `models/separation/`，SheetSage2-Refined 的代码和权重存进 `models/sheetsage2/`。同一音频缺什么只补跑什么（以前的吉他任务的 MuScriptor 结果也沿用；没有人声的歌不分离主唱），都有时完全不启动 GPU。钢琴任务有自己的队列，不经中转站，也不用加花模型。

《至少還有你》实测（4 分 39 秒）：从零全跑 GPU 运行 320 秒，连排队和传输 5.7 分钟（其中主唱分离 43 秒，含从桶里读 1.7 GB 权重）；只补跑 Transkun 时 50 秒、1.1 分钟；独奏改编 1,127 个音，原曲钢琴 784 个音，可弹性检查都是 0 处问题。

MuScriptor 常把主唱和和声一起标成人声，也会有差半音的音。`piano_voice.py` 用原录音的谐波强度（左右声道共有的部分，纯计算、不跑模型）判断同时唱的几个音里哪个是主唱，并纠正明显偏了半音的调内音。四首歌中有多个候选的 378 处，与 Dettato + RMVPE 的两份结果对照（这两份也不是人工标注），一致的从 186 处升到约 345 处。人声停顿处补回钢琴或独奏乐器的旋律，间奏优先保留独奏乐器。云端完全没识别到的音补不回来。

独奏改编的主旋律和和弦优先取自 [SheetSage2-Refined](https://github.com/anime-song/SheetSage2-Refined)（`piano_sheetsage.py`，代码 MIT，**权重 CC BY-NC 4.0，只能非商业使用**，版本和校验值都已固定，单独进程运行，失败不影响整个任务）。它听整首歌，给出每 40 毫秒各个旋律音的可能性、是否起音、是人声还是乐器；本机的 `piano_tune.py` 从中选出整条旋律：

- 八度由分离出的主唱音高和 MuScriptor 的人声核对，整条旋律一起决定；某句的音比歌词字数少时，降低这一句起音的门槛补回来。补音不会删掉已有的音。
- 没有人唱、也不是钢琴独奏的小节，主旋律用它听到的乐器旋律；没有人声的歌整首都用它的旋律。
- 和弦（`piano_chords.py`）按半小节取用，含借用和弦、七和弦和转位。左手、内声部按这些和弦编；钢琴分轨里没有旁证的音、转录的贝斯音，既不在调内也不在当时的和弦里的，视为串音去掉。
- 它听到的人声盖不到转录人声的一半、结果读不出来，或云端没有跑成时，自动退回下面的主唱切分。

四首歌与主唱切分相比（少/多的音按每句歌词字数数，两列都用歌词校正；重复句差异是同一句歌词几次唱出的旋律互相差多少，越低越好。这些都不是人工标注的正确率，《我記得》只有三组重复句）：

| 歌曲 | 主唱切分：少/多，重复句差异 | SheetSage2：少/多，重复句差异 |
| --- | --- | --- |
| 嘉宾 | 0/33，20.0% | 3/35，6.9% |
| 至少還有你 | 0/28，16.6% | 0/33，12.6% |
| 我記得 | 5/42，26.7% | 1/31，30.0% |
| 情歌（没有参与主唱切分的调参） | 9/20，22.4% | 10/26，19.8% |

同时试了 GAME 1.0.3 medium（歌声转音符）：会把滑音写成单独的音（《嘉宾》多 121 个），分离不干净时漏得多（《我記得》少 116 个），没有采用。只补跑这一部分 GPU 99 秒，其中大半是从桶里读 2.9 GB 权重。以前转过的歌再转一次会只补跑这一部分。

拍点先由转录音符估计，它按整首歌一个速度找拍，鼓和乐队进来后很准，自由速度的前奏和尾奏会找错：音落在错的拍上，小节数也不对。同一次开机里 SheetSage2-Refined 的节拍头另存 `beats.json`（多用 1–2 秒 GPU；编译用的 numba 存进桶里的 `models/piano/wheels-beats/`），`piano_beats.py` 只在两者明显分开的段落改用它的拍，并对到附近的起音上；其余的拍不动。它按半拍或倍速数拍时换算回来；段落两边的小节对不上、速度与全曲相差太多，或大部分拍都对不上时，沿用原来的拍。没有 `beats.json` 时同样沿用。

独奏改编里只有钢琴在弹的整段（`piano_alone`，按段落而不是逐小节判断）保留录音里的钢琴，包括停顿，不另编左手，也不填旋律；歌手在这一段的最后半小节弱起时，钢琴弹到小节结束。附近没有别的声音时，分轨和整首两份 Transkun 都有的轻音也保留。难易度同样按这样的小节处理。

Transkun 听不准轻柔或带混响的钢琴踏板，只按它的音长和踏板播放会断音。`piano_ring.py` 从原录音量出琴键松开前后这个音的强度（纯计算、不跑模型）：一段里认出的踏板不到六成、而录音里松键后仍在响的，踏板按和声补上，跨小节的踏板不再截断；录音里松键就停的保持原样。向上滚奏的和弦、没有完全同时按下的和弦写成一个和弦，不拆成十六分音符。独奏改编里保留的段落把力度调到与编配部分相当，仍保留自己的强弱。AI 不在这些段落加停顿、延长和渐慢，原曲钢琴不在踏板未松开处加停顿。

编配之后、导出和难易度之前还有一步「流畅度检查」，先修「无」这一档，三档都从修好的谱子生成。`piano_flow.py` 对照录音找出断音（录音没停而谱面全部静默）、拆散的和弦、过轻的旋律音；录音能证实的直接修，其余交给任务所选的 AI（`piano_smooth.py`，提示词 `prompts/piano_smooth.txt`）判断，AI 还可以指定要补踏板或调整力度的小节。AI 不能增删音符，不能改音高、节奏，也不能加花、停顿、延长和渐慢；调小力度一处最多 4 小节；修完手不能弹的改动会撤回。没有密钥、余额不足或回答无效时，只修录音证实的部分，任务照常完成。每档生成后再查一遍断音，「停顿」只在录音本身也停下来的地方才提供给 AI。结果写在谱子旁边的 `flow.json`，以前转过的歌在「重新设计」难易度时补做。原曲钢琴里别的声音在响时，钢琴可以休止，不算断音。

| 歌曲（分钟:秒） | 改用的段落 | 结果 |
| --- | --- | --- |
| 阿拉斯加海灣 | 0:00–0:23 钢琴前奏、3:38–3:57 尾奏 | 前奏小节线与实际弹奏相差不超过 0.05 秒，原来最多差约 1 秒（半小节） |
| 情歌 | 0:01–0:11 弦乐前奏、4:14–4:19 尾奏 | 前奏每拍 1 秒，原来按 0.86 秒数 |
| 我記得 | 5:13–5:30 尾奏 | 长和弦回到拍上 |
| 嘉宾 | 5:19–5:33 尾奏 | 其余 401 拍不变 |
| 至少還有你 | 无 | 289 拍全部不变 |

乐谱仍按 4/4 记谱：歌里插入的 2/4 小节（如《情歌》2:17 和 3:00 附近）不会单独写出，之后的小节线以全曲多数为准。

退回主唱切分时，云端用 [Mel-Band RoFormer 主唱/和声模型](https://huggingface.co/becruily/mel-band-roformer-karaoke)（`piano_separator.py`）直接从原曲分出不含和声的主唱，存成 `transcription/piano/lead.wav`；本机的 `piano_lead.py` 测出它的连续音高（YIN，纯计算、不跑模型），再按音节切分：

- 一个音节一个音。整句一起用动态规划选切点，依据是录音里的辅音（音量、周期性、音色的变化）和 MuScriptor 的起音；音高取这个音节最后稳定下来的音，字头从下方滑上来的不另写一个音，同一音高上连唱的几个字也不会并成一个长音。
- 分离出的主唱没有声音的地方（例如和声盖过主唱的副歌），用转录的人声补上，多个声部时取录音里最强的一个。转录在同一时刻写出 4 个以上人声的，视为模型跑偏，不采用。
- 歌有同步歌词时（LRCLIB，与六线谱的歌词同一来源和缓存），用每句的字数校正这一句切成几个音。歌词时钟的偏移自动估计；估计不可靠，或字数与旋律对不上时，不使用歌词。没有网络或没有歌词也能照常转换。

用每句歌词的字数检查（少的音 + 多的音，有些字本来就唱两个音，所以不会是 0）：

| 歌曲 | 字数 | 旧的切分 | 新的切分，不用歌词 | 新的切分，用歌词 |
| --- | --- | --- | --- | --- |
| 嘉宾 | 537 | 少 7、多 155 | 少 11、多 74 | 少 0、多 33 |
| 至少還有你 | 395 | 少 12、多 54 | 少 9、多 47 | 少 0、多 28 |
| 我記得 | 473 | 少 124、多 33 | 少 30、多 57 | 少 5、多 42 |
| 情歌（没有参与调参） | 360 | 少 13、多 114 | 少 13、多 32 | 少 9、多 20 |

最后一列用歌词校正、又用歌词检查，只能说明数目对得上；音高没有人工标注的参照，《至少還有你》里 Dettato + RMVPE 两份结果一致处的音高符合率由 94.0% 降到 92.2%，主要是字头的滑音不再单独写出。分离失败，或分出的声音盖不到转录人声的三成时，退回 `piano_voice.py` 的挑选方法。这个权重的页面没有写明授权，正式上线前需要确认。以前转过的歌再转一次会只补跑主唱分离。

#### 难易度与听感优化

每次转换的最后一步会为每种谱生成三档难易度，谱面工具栏的“难易度”可切换：**无**（原来的谱，一个音也不改）、**简单**、**中等**、**困难**。以前转过的歌没有这三档，选中时现场生成一次；“重新设计”会用后台的默认模型再做一遍。

- `piano_levels.py`（纯计算）先按规则找出表情候选：倚音、滑音（音阶快速滑入）、和弦琶音、突然停顿、延长、渐慢；音高只用调内音，旋律音高三档都不变。简单档是单音旋律加低音或三音和弦，中等档是旋律、和音加分解或柱式伴奏，困难档可用八度、和弦旋律和大跨度琶音。乐句里有人唱的音全部保留，简单档只省略乐器快速经过的音。
- `piano_polish.py` 把逐小节的和弦、旋律、原录音响度和候选列表发给中转站上的模型（转换设置里的“听感模型”，默认取后台设置），由它按段落决定力度（pp–ff）、渐强渐弱、每档左右手的弹法和用哪些候选；提示词在 `prompts/piano_polish.txt`。只发音符数据、响度数字和歌名，不发音频、链接或账号资料。模型不能写音，返回内容严格校验，每一档都重新做可弹性检查。
- 没有密钥、余额不足、模型失败时改用规则编排，任务照常完成，页面写明原因。每种谱调用一次模型；《嘉宾》（102 小节）用 Gemini 4 Carbon 约 13 秒、1.4 万 token。
- 表情写进谱面、MIDI 和 MusicXML。单独听谱面时停顿、延长和渐慢会真的多占时间；对照原曲时仍按录音的时间走。
- 文件在 `arrangement/piano/<solo|original>/<easy|medium|hard>/`，方案在 `levels.json`。接口：`GET /jobs/{id}/piano/{mode}?level=`、`POST /jobs/{id}/piano/{mode}/levels`。发布带表情的谱需要线上 `sql_service` 先部署新版，旧版会忽略表情。

- 代码：`piano_cloud.py`（云端客户端）、`piano_arrange.py`（编配和检查）、`piano_export.py`（MIDI、MusicXML）、`piano_jobs.py`（任务流程），都在 `workbench/`；前端是 `classroom/src/` 里的 `PianoSheet.jsx`、`piano-abc.js`、`piano-player.js`、`piano-expression.js`。
- 下载：双手 MIDI、左右手 MIDI、MusicXML；PDF 用谱面上的打印按钮存。
- 试听用 Salamander Grand Piano 采样（Alexander Holm，CC BY 3.0，文件和许可在 `classroom/public/assets/piano/`）。
- 发布写入曲库的 `instrument='钢琴'`、`sheet='workbench-piano'`，不改数据库结构；线上 `sql_service` 部署新版之前只能在本机试发布。
- 目前的限制：4/4 拍、最细十六分音符、不写三连音；每只手一个声部，长音在下一个音处截断（MIDI 和试听保留真实时值）；不支持逐音手改；乐队歌曲的钢琴分轨有串音，原曲钢琴不如纯钢琴录音准。

## 整曲分轨与指弹工作台（v2 试用）

打开 [整曲工作台](http://127.0.0.1:8000/v2)。支持最长 10 分钟的整曲或 5–600 秒片段。四声部 `htdemucs_ft` 与六声部 `htdemucs_6s` 分别识别，人声、器乐和贝斯保留独立音符及来源；鼓仅用于节奏参考。按 30 秒核心区间、两侧各 3 秒上下文处理，检查点保存在私有 Cloud Storage。

默认自动旋律使用四声部证据。六声部钢琴、吉他候选可按段试听、手动选择；通过真实歌曲质量验收后才能启用双模型自动选轨。旋律与指弹分开保存，指弹在本机后端生成并检查同弦、品距和同时发声限制。分离与识谱仍有误差，见 [质量验收记录](docs/song-v2-quality.md)。

### MuScriptor 器乐识谱

整曲任务在 Demucs 分轨之后，再用 [MuScriptor](https://github.com/muscriptor/muscriptor)（Kyutai × Mirelo，0.4.0）转录两遍：整曲混音一遍，输出按乐器分组的 `muscriptor-吉他/钢琴/贝斯/人声/其他` 轨；六声部吉他分轨限定为吉他再转一遍，得到 `muscriptor_stem-guitar`。它们与 Demucs + Basic Pitch 的同名声部互相交叉核对。MuScriptor 不给逐音分数，所以用音符前三个泛音相对本音区最强频点的比例检查音频支持，和弦内音不会因整帧最响音而被压低。它在独立的 Python 环境里运行，因为它要求 torch≥2.3、numpy≥2，与 Basic Pitch 冲突。

- 权重按 CC BY-NC 4.0 授权，只能非商业使用，并且需要先在 Hugging Face 上接受 [模型许可](https://huggingface.co/MuScriptor/muscriptor-large)。部署前，把有读取权限的 token 存进 Secret Manager。构建时读取，不写入镜像：

  ```sh
  printf %s "$HF_TOKEN" | gcloud secrets create muscriptor-hf-token --data-file=- --project 你的项目ID
  ```

- `deploy_song.py --muscriptor-model small|medium|large` 选择权重，默认 `large`（1.4B 参数、约 5.5 GB，准确率最高）。large 每个规格都要单独在 Hugging Face 页面接受许可。官方建议 large 使用 GPU；当前 Job 为 8 vCPU / 32 GiB，纯 CPU 下整曲可能接近 6 小时任务上限，耗时需在真实部署中记录，必要时改用 `medium`。
- `SONG_MUSCRIPTOR_VALIDATED=0`（默认）时，MuScriptor 轨只作为可手选的候选。设为 `1` 后，新任务的器乐自动选轨和指弹加花改用 MuScriptor 整曲轨，人声仍使用四声部 pYIN。是否开启以 `scripts/evaluate_song.py` 的 `muscriptor_auto` 门槛为准。

### 部署独立整曲任务

需要项目计费开启及创建 Cloud Run Jobs、存储桶、Artifact Registry 和 Cloud Build 的权限。不会修改旧版 Cloud Run 服务。部署脚本创建专用 Job 服务账号和 7 天生命周期的私有存储桶；CPU 任务配置 8 vCPU / 32 GiB、6 小时超时、单任务、一次自动重试。只有运行时使用计算资源，模型构建、存储和执行仍按 Google Cloud 计费。

```powershell
gcloud auth login
.venv-win/Scripts/python.exe scripts/deploy_song.py 你的项目ID --write-env
```

脚本成功后向 `.env` 写入 `SONG_BUCKET`、`SONG_JOB_RESOURCE` 和 `SONG_DUAL_VALIDATED=0`。Linux/macOS 同样可用对应虚拟环境 Python 执行此脚本。当前项目若报 `UREQ_PROJECT_BILLING_NOT_OPEN`，需恢复计费后重跑；此错误发生在资源构建前。

运行本机服务（Windows）：

```powershell
.venv-win/Scripts/python.exe -m uvicorn app.main:app --env-file .env --host 127.0.0.1 --port 8000
```

本机登录用户需要该 Job 的执行、带参数执行及取消权限，以及专用桶的对象读写权限。部署用户通常已有；权限受限账号需管理员授予 Job 级 `roles/run.developer`、Job 服务账号的 `roles/iam.serviceAccountUser` 及桶级 `roles/storage.objectAdmin`。浏览器不会收到 Google 凭证。不要将本机服务暴露到公网。

### 任务、编辑和导出

- 任务记录和修订保存在 `.runtime/jobs.sqlite3`；关页不取消任务，本机重启后自动恢复查询。下载尚未完成时关闭本机服务会在重启后继续准备；云端已开始的分析独立运行。
- 音频产物单独下载并校验 SHA-256。任务失败可恢复已有检查点；提交结果不明确时仅查询现有执行，不盲目重复启动。可取消任务，云端执行与区间间的取消检查共同停止计算。
- 旋律来源面板允许指定区间使用某轨、休止或恢复自动；该区间的逐音修正会被替换，外部修改保留。可补音、删音、改音及撤销。修订号过期会返回 409，防止多页覆盖。
- 导出原音高主旋律 MIDI、吉他指弹 MIDI、多轨 MIDI、单独分轨 MIDI 及带 JSON 的 ZIP。MIDI Type 1 使用 120 BPM / 960 PPQ 按秒映射，不强制量化；滑音与弦品信息保存在 JSON。双模型重复轨是候选，不能全部同时作为成品播放。
- AI 审阅只在用户点击时处理指定最长 30 秒，密钥不落盘；选择或编配改变后旧建议不再应用。AI 建议、试听、谱面和指弹 MIDI 共享当前修订。
- 旧结果继续在旧版页面打开，可使用 `/v2?reuse=旧任务ID` 创建覆盖开头至旧片段结尾的新结果并保留旧谱旋律和指位。
- 清理入口删除该任务本机音频和分析文件，保留修订记录；清理后不能继续试听、编辑或导出，需要重新处理。云端对象按 7 天生命周期回收。

新增接口详见 `app/song_api.py`。创建任务传 `pipeline_version:2`、`mode:full|segment`；旧调用保持默认 v1。AI 的新版区间接口为 `POST/DELETE /api/jobs/{id}/ai-review-range`，与旧版整段审阅隔离。新结果从旧地址打开时自动转到新版。

### 开发验证与回滚

```powershell
.venv-win/Scripts/python.exe -m pip install -r requirements-dev.txt
.venv-win/Scripts/python.exe -m pytest -q
node tests/test_accompaniment.cjs
node tests/test_fingerstyle.cjs
node tests/test_legato.cjs
```

和弦音频集成测试需要 Vamp Host 和 Chordino 插件，本机不具备时会报依赖缺失；云端镜像通过原有安装脚本安装。v2 模型推理需要在构建后的 Linux 镜像上验证，普通单元测试不下载模型。

回滚时移除首页整曲试用入口或切回旧页面即可，旧任务 API 和云端服务独立运行；不要删除 SQLite 和 v2 本机产物。`SONG_DUAL_VALIDATED=0` 可关闭新任务的双模型自动选择，不会删除六声部候选。

本机网页 + 私有 Google Cloud Run 服务。提取视频中的一段人声旋律，生成吉他六线谱，并根据分离后的伴奏估计和弦、节拍和上下扫弦。可试听分离人声、旋律、扫弦和旋律与扫弦合奏。识谱是自动生成的草稿，需要听音核对。

## 运行本机网页

需要 Python 3.11 或更新版本、Node.js（供 yt-dlp 处理 YouTube JavaScript）和 Google Cloud CLI。FFmpeg 由 `imageio-ffmpeg` 提供，不需要单独安装。

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
# 填写下面云端部署后输出的 URL；不要把账号密钥放到这里。
printf 'CLOUD_RUN_URL=https://你的服务地址.run.app\n' > .env
./scripts/start.sh
```

在浏览器打开 http://127.0.0.1:8000 。此服务只监听本机；处理结果临时保存在 `.runtime/`，删除该目录可清除本机生成音频。完成后的结果可通过结果页地址在重启服务后重新打开；进行中的任务在服务重启后不会继续。

## 部署云端模型

需要已经启用结算的 Google Cloud 项目，以及启用 API、创建构建服务账号、设置 IAM、Cloud Build、Artifact Registry 和部署 Cloud Run 的权限。脚本会创建专用构建账号并授予 Cloud Run Builder 角色。运行前请确认使用合适的项目与计费账户；Cloud Run 和构建过程可能产生费用。

```sh
gcloud auth login
./scripts/deploy.sh 项目ID
```

脚本默认将服务部署至 `asia-southeast1`，使用 4 CPU、16 GiB 内存、单实例单并发、空闲缩容到零。设置 `REGION` 可修改区域；设置 `GCLOUD` 可指定 CLI 路径。部署后的 URL 放入 `.env`，再启动本机网页。部署用户必须具有该服务的 Cloud Run Invoker 权限；开发时通过 `gcloud auth print-identity-token` 调用，凭证不会发送到浏览器。

Cloud Run 中依次运行 Demucs `htdemucs`、Basic Pitch / pYIN 旋律识别，以及 Chordino 和弦分析。基础镜像首次构建和服务冷启动可能需要数分钟。可在 Google Cloud Console 的 Cloud Run 日志中排查模型或内存错误。默认不开 GPU。

## 范围和限制

### 旋律指弹初稿

已有旋律会自动生成一份指弹六线谱与单独试听，保留原始旋律的音高、时间和指位；识别出的主旋律仍可单独试听和逐音修改。谱上同一列表示同时弹奏：绿色为和弦低音，金色为旋律间的和弦分解音。新增音的起止时间可通过音符提示查看，试听和谱子使用同一批音符。

加花参考原曲已识别的和弦，并用分离伴奏的低频信息再次核对低音；只在证据较充分、音域和品距允许时加入低音和分解音。证据不足或旧任务没有伴奏时保持原旋律。它是供核对的初稿，不保证原曲和声或完整指弹编配。修改旋律后指弹谱会重新生成，原曲扫弦与通用和弦可在“其他伴奏”中使用。

### 通用和弦伴奏

点击“先试通用和弦 · 不需要链接”，或打开 `http://127.0.0.1:8000/?practice=1`，即可单独试听 32 秒和弦循环，不会创建云端任务。已有旋律的结果页也默认使用通用和弦，可以选择“原曲识别结果”或“关闭伴奏”。

- 预设：柔和抒情（I–vi–IV–V）、明亮流行（I–V–vi–IV）、小调循环（i–VI–III–VII）。支持 12 个主音，每小节 4 拍、一个和弦。
- 可选轻扫、每拍下扫或流行上下扫；速度 40–200 BPM，可调整起点和伴奏音量。点击“应用并更新试听”后生效。默认 C 大调、90 BPM、轻扫、45% 伴奏音量。
- 固定循环不分析音频，也不会修改旋律或原曲识别结果。它不是适用于所有歌曲的和弦公式：合奏时需要手动选择合适的调性、速度和起点。
- 设置按任务保存在当前浏览器的本地存储；独立练习使用单独设置。清除浏览器数据会重置设置。

### 音频识别

- 默认同时尝试识别所选片段中人声开始前的器乐前奏：Demucs 分离各声部，再用 Basic Pitch 处理器乐声部，并选择一条单音线；人声部分仍采用既有识别流程。前奏音符带 `?`，多乐器重叠时需要逐音核对；无法可靠提取时会显示原因而非伪造音符。
- 若已有从视频中途开始的结果，可点击“从视频开头加入前奏，保留这段旋律”。新任务会覆盖视频开头到原片段结尾，最多 60 秒；原来的任务、已调整的音高和指位会保留，新结果将其按原视频时间接到前奏之后。

- 默认取前 30 秒，可选 5–60 秒；只处理公开、可访问、非直播的 YouTube 视频。YouTube 可能限制特定视频或请求。
- 对重叠音符选置信度最高的单音；用人声音高曲线提取稳定音符，减少漏音、重复切分和滑音误报；证据不足的音符标记为 ?，音高曲线无法取得时回退到 Basic Pitch 的结果。音符映射到标准调弦、0–20 品，必要时按八度调整并标注。可以在结果页逐个升降半音并保存；试听时六线谱标记当前音符，可点击谱子跳转或关闭自动跟随。显示时间相对片段开始位置，试听使用同一组音符和时间。
- 使用你有权处理的音频。人声分离和识谱存在误差，合唱、伴奏混入、弱人声或复杂音色可能降低准确度。
- 和弦改用 Chordino / NNLS Chroma，分别分析原曲和分离伴奏，支持大、小、七、六、减、增和弦及转位。两次结果有分歧时只弹共有音并标 `?`；共有音不足两个、静音或明显单音段保留空位。共有的两个音可能显示为 `F·A`，这是简化双音，不是完整和弦名。交叉核对仍可能同时出错，不能视为原曲的准确和弦谱。
- 扫弦保留原音高与估计的微调音准；上扫只扫较细的三根发声弦，换和弦时截断旧和弦尾音。原曲播放器和对照按钮可在同一时间位置切换原曲、扫弦及合奏。新任务会保存原曲片段和分离伴奏；旧结果没有对照音频时需要重新处理。上下扫是跟随原曲节拍的吉他编配，不能还原原曲所有乐器与演奏方式。
- 未使用数据库；进行中的任务状态仅存于本机服务进程，完成结果保存在本机。不要把本机服务暴露到公网。

## 测试

通用和弦的指法、节拍、边界和输入校验可独立运行，不需要云端模型：

```sh
node tests/test_accompaniment.cjs
node tests/test_fingerstyle.cjs
```

```sh
.venv/bin/pip install pytest httpx 'numpy>=1.26,<2' 'librosa==0.11.0'
# 和弦集成测试需要 Chordino Vamp 插件，Linux 云端构建时会自动安装。
.venv/bin/pip install setuptools wheel
.venv/bin/pip install --no-build-isolation vamp==1.1.0
VAMP_PATH=/你的/Vamp插件目录 .venv/bin/pytest -q
```

## 和弦识别依赖

[Chordino / NNLS Chroma](https://github.com/c4dm/nnls-chroma) 由 Queen Mary University of London 提供，按 GPL-2.0-or-later 发布。构建固定使用提交 `4c5f214a75cb354f8d8c933e161377c5b4d83713`；容器保留许可证及源码地址于 `/usr/share/doc/chordino/`。Python Vamp Host 使用版本 1.1.0。和弦识别失败时不回退到旧版的强制三和弦匹配；旋律结果仍可使用。

试听默认使用 [Meta Nylon Guitar](https://github.com/facebookincubator/Meta-open-sound/tree/251c0be57d5d1b3242b91f53e0cde62ab1cb42d9/systems/instruments/meta-nylon-guitar) 的 CC0 吉他单音采样，按谱上的弦与音高选样并校正采样自身音准；页面可切换到原来的合成音作对照。采样许可证见 `app/static/guitar/LICENSE`，可用 `scripts/build_guitar_bank.py` 从该项目的原始 OGG 文件重建采样库。前奏只在分离后的伴奏音频足以支持时修正短暂跳音，其余不确定处仍需人工核对。

旋律试听和指弹试听默认开启连续延音：让吉他采样自然衰减至下一旋律音开始，并柔和处理相邻音的衔接。音符在同一弦上被重新弹响时，旧音让位于新音；采样结束后声音自然消失。可以关闭延音作对比。此功能只改变试听时的延响，不改变识别出的音高、谱面和音符起始时间，也不自动标记击弦、勾弦或滑音技法。

指弹试听提供“丰富 / 简洁”密度和滑音开关。丰富模式会在两路识别的和弦低音一致且伴奏频谱支持时，适当增加可弹奏的低音和分解音；和声仍属推测。滑音只选择同一弦、非空弦、品距较近的相邻旋律音，谱中 `/` 和 `\` 分别表示上滑和下滑；试听通过连续变速吉他采样模拟滑音，不等同于真实演奏录音。

指弹区域的“用 Claude 审阅指弹加花”可通过 `https://happyapi.org/v1/chat/completions` 调用 `claude-opus-5-5`。输入的密钥只用于当次请求，不写入项目、浏览器存储或审阅结果；请求把音符、指位、候选加花、滑音、推测和弦和低音证据发送给中转站，不发送音频或视频链接；同时会发送歌曲标题。模型只能从现有候选中筛选加花与滑音；服务端校验输出和指位后保存可撤销的建议，主旋律和原始识谱结果不变。模型没有听到音频，结果应与原曲核对；每次调用可能产生中转站费用。

人声节拍核对会对照保存的分离人声：只有起音附近的音高、声音强度和发音证据同时支持时，才做几十毫秒以内的起音微调；不会把所有旋律音强行对齐节拍，也不会改动音高。原曲节拍估计通过稳定性与起音检查后，人声段的部分分解音可在相近的拍点上弹出。重新生成或核对结果仍需试听，谱面列宽按音符排列，并不直接表示时值。
