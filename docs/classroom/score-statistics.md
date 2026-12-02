# 曲谱统计与发布信息接入

账号数据服务路由位于 `sql_service/content.py`，业务表位于 `sql_service/content_schema.py`。网页通过 `classroom/src/content-api.js` 调用 `/api/account/content`，收藏继续使用原有 `/api/account/state`。

## 读写接口

| 方法和路径（相对 `/api/account/content`） | 调用方式 |
| --- | --- |
| `GET /catalog` | 曲库全集。`songs[]` 含 `totalPracticeCount`、`rating`、`ratingCount`，`versions[]` 含 `practiceCount`、`rating`、`ratingCount`。已发布 AI 六线谱同时返回公开的 `publisherName`。 |
| `GET /songs` | 分页搜索。`items[]` 含同样的歌曲聚合字段。`sort=最热门` 使用实际练习总数。 |
| `GET /songs/{song_id}` | 单曲及旗下版本，字段与 `/catalog` 一致。详情打开时重新读取聚合数据。 |
| `POST /songs/{song_id}/versions/{version_id}/practice` | 具体谱本打开时发送 `{ "event_id": "<32 位小写十六进制随机值>" }`。公开接口，无需 Firebase 令牌。响应含 `practiceCount` 和 `totalPracticeCount`。 |
| `GET /songs/{song_id}/rating` | 读歌曲评分。加 `?version_id={version_id}` 读取指定版本。响应为 `{rating, ratingCount, myRating}`，`myRating` 仅来自当前认证账号，缺值时为 `null`。 |
| `PUT /songs/{song_id}/rating` | 评分。目标与 GET 一致。正式 Firebase 账号发送整数 `{"value": 1}` 到 `{"value": 5}`，同一账号再次提交会更新原评分，发送 `{"value": null}` 撤回。返回更新后的评分字段。 |

## 前端接线

- 歌曲详情、卡片／列表、收藏夹、分享链接等入口应汇入 `SongDetail.jsx` 选择具体版本。首次打开和关闭后重新进入各算一次。进入歌曲详情只读取统计，点击两小节预览会打开完整谱本并记录一次。试听、切调和组件重渲染共用本次打开记录。
- `score-metrics.js` 负责发送打开事件、共享已确认的计数，并更新搜索卡片、歌曲详情与练习页。请求失败可使用原 `event_id` 重试，新的打开动作生成新 ID。后端在同一事务内登记幂等键和累加版本计数，歌曲总数是所有版本的实际计数之和。
- 评分为空时 `rating: null`、`ratingCount: 0`。歌曲与版本分别有评分记录。显示平均值时配合评人数，单人改分或撤回后更新聚合。网页使用 `ScoreRatingControl.jsx`，访客点击评分进入登录流程。
- 歌曲收藏使用 `useCloudState('favorites', [])`，条目为 `song_id`。版本收藏使用 `useCloudState('practice-favorites', [], 'classroom.practice.saved')`，条目为 `${song_id}:${version_id}`。继续共享账号状态 API 的版本与访客升级逻辑，其他页面也从这两个键读取。
- `sheet === 'workbench-tab'` 标识已发布的 AI 六线谱。每个版本的发布信息优先使用其 `publisherName`，历史后端响应可读取 `author`。发布者按提交发布的已认证账号确定；缺少公开昵称时，服务端从该账号生成稳定的谱友编号。接口不返回发布者 UID。列表名使用 `歌名 · AI 转译`。
- `GET /scores/{song_id}/{version_id}` 返回可播放的 `guitar-tab-v1`。两小节预览取小节数与对应 `0 <= step < 32` 的 `events`，每小节 16 步。两小节同排，谱线和品位数字随卡片宽度缩放。卡片与练习页共用谱面读取和转调计算。变调夹选项按谱面最高品位限定，选调时和弦和试听音高一起更新。

## 数据库与上线顺序

1. 用有 DDL 权限的身份运行为曲库准备表的 `python -m scripts.prepare_content_database --grant-role <数据服务数据库角色>`，创建并授权 `catalog_practice_events`、`catalog_practice_counts`、`catalog_song_ratings` 和 `catalog_arrangement_ratings`。现有谱本没有打开事件或评分时默认聚合为零和空评分。账号历史、旧页面中的占位数字、练习时长无须导入这几张表。
2. 发布 `puyadao-data` 后核对 `/catalog` 字段、匿名 POST 及同一事件 ID 的重试，确认数据库已迁移再上线前端。
3. 核对登录用户的歌曲和版本评分可读取、改分、撤回。确认搜索卡片、详情、练习页的数字一致，原有歌曲与版本收藏也能正确读取和写回。

`tests/test_content_api.py` 覆盖真实 SQL 写入、无身份与登录访问、重复请求、评分归属和并发计数。`FYP_SQL_INTEGRATION=1` 和指向可建独立 schema 的 PostgreSQL `DATABASE_URL` 可以运行 PostgreSQL 用例。

### 本机预览

正式数据服务尚未迁移时，可运行 `python scripts/dev_score_metrics.py --port 8029`，并在 `classroom/.env.local` 配置 `PUYADAO_SCORE_METRICS_PROXY=http://127.0.0.1:8029`。代理读取线上曲库，在本机 SQLite 保存练习次数和评分。完整谱面、讨论、发布和收藏继续使用原有接口。数据库默认写入 `.runtime/dev-score-metrics.sqlite3`，也可用 `--database` 指定本机磁盘上的文件。

双击 `启动网站.command` 会按 `classroom/.env.local` 中的地址和端口自动启动代理，代理已在运行则直接复用；启动失败时本次改为直接读取线上曲库。单独启动可运行 `SCORE_METRICS_PORT=8029 sh scripts/start_score_metrics.sh`，缺少的 SQLAlchemy 会装进工作台虚拟环境。

用代理的 `/health` 核对数据库连接，再通过 5173 验证歌曲详情和练习写入。正式统计上线后移除本机代理配置，继续使用 Cloud SQL 的真实计数。本机数字不会自动并入正式统计。
