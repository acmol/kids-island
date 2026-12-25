# 后端确定性底座（阶段 1）

FastAPI + SQLite。**不依赖任何 AI / 外部网络 / 密钥**；课程、记分、统计、舞台指令全部由确定性代码完成。

## 运行

```bash
pip install -r backend/requirements-dev.txt
python -m pytest                                   # 全量测试
python -m uvicorn backend.app.main:app_factory --factory --port 8000
# http://localhost:8000/healthz   /docs   /openapi.json
```

环境变量（全部可选，无密钥默认值）：

| 变量 | 默认 | 说明 |
|---|---|---|
| `KIDS_DB` | `data/kids.db` | SQLite 文件（后端 `db.py` 统一开启 `WAL`、`busy_timeout`、`synchronous=NORMAL`、`IMMEDIATE` 事务与外键级联） |
| `KIDS_DB_BUSY_TIMEOUT_MS` | `10000` | SQLite 锁等待上限（毫秒，范围 `1000–120000`）；同步作用于连接级 `timeout` 与 `PRAGMA busy_timeout` |
| `KIDS_COURSES_DIR` / `KIDS_TEMPLATES_DIR` / `KIDS_MEDIA_DIR` | `courses/` `templates/` `media/` | 静态与课程目录 |
| `KIDS_WHOAMI_HEADERS` | `x-supai-user,x-supai-user-id,x-supai-uid` | 平台代理注入的访客身份头（真实头名 `X-Supai-User`，源码核对自 supai 的 site_proxy.py；按序取第一个非空） |
| `KIDS_ALLOW_LOCAL_OWNER` | `1` | 无身份头时降级 `local_owner`；**线上必须设为 `0`** |
| `KIDS_TZ` | `Asia/Shanghai` | “每天”的边界（时长、日统计） |
| `KIDS_AI_PROVIDER` | `mock` | `none` / `mock`（规则引擎）；M3 再接同路授权桥 |
| `KIDS_SECRET` | 启动时随机 | 家长算术锁令牌签名密钥；不配则重启后旧令牌失效 |

> 站点沙箱（supai）里只有 `/data` 持久；镜像默认把库放 `/tmp/kids.db`（根只读），发布时必须设 `KIDS_DB=/data/kids.db`，否则站点更新或重启后数据丢失（测试环境实测）。完整发布示例见 `docs/deploy-testenv.md`。
>
> 身份头只在站点位于可信代理（同路）之后才可信，代理必须丢弃客户端自带的同名头。

## 结构

```text
backend/app/
  main.py      路由与应用工厂 create_app()
  courses.py   课程包加载/校验（courses/<pack_id>/course-pack.json），目录与单课详情
  scoring.py   lesson.result 结算、星星、错题本、已认汉字、统计、时长
  stage.py     指令协议模型 + 按档案分流的 SSE 通道（环形缓冲可重放）
  ai.py        AIProvider 适配层（Null / Mock）
  auth.py      身份识别与家长算术锁（无状态签名令牌）
```

## 课程包格式（`course-pack.json`）

```json
{ "pack_id": "sample", "title": "...",
  "domains": [{"id": "math", "name": "数感与逻辑"}],      // 可省略，默认四大领域
  "outfits": [{"id": "hat_red", "name": "...", "stars_required": 3}],
  "weeks": [{"week": 1, "title": "...", "lessons": [
    {"id": "l1", "domain": "math", "kind": "template", "template": "count_bond", "args": {}, "hanzi": [], "subtitle": "..."},
    {"id": "l2", "domain": "science", "kind": "image", "src": "media/x.svg", "caption": "..."}
  ]}]}
```

`kind` ∈ `template | html | image | video | companion`。`src` 相对路径自动解析为 `/courses/<pack_id>/...`。坏包不会拖垮服务：记入 `/api/courses` 的 `invalid` 与 `/healthz` 的 `invalid_packs`，并写 warning 日志。

## 记分规则（服务端权威，客户端 `stars` 仅记录）

- 星星：≥90 分且零错误 = 3；≥70 = 2；≥40 = 1；否则 0。
- 累计星星只奖励**超过该课历史最佳**的部分，刷同一关不会刷星。
- 星星达到课程包 `outfits[].stars_required` 自动解锁换装。
- 该课一次“干净过关”（零错误且 ≥70）会把此前该课错题标为已攻克。
- 已认汉字：过关（≥1 星）才记，取请求 `learned_chars`，缺省取课程 `hanzi`。
- 领域 `accuracy` = 该领域平均得分/100；`clean_rate` = 零错误结算占比；薄弱点 = 平均分 <70 或累计错误 ≥2 的课程（前 5）。

## API 速览

| 方法 路径 | 说明 |
|---|---|
| `GET /healthz` `GET /_supai/whoami` | 健康检查 / 身份 |
| `GET/POST /api/profiles` `GET/PATCH /api/profiles/{pid}` | 孩子档案（按身份隔离，别人访问一律 404） |
| `GET /api/courses` `/{pack}/catalog` `/{pack}/lessons/{id}` `GET /api/templates` | 课程目录 |
| `POST /api/profiles/{pid}/lesson-result` 或 `/events` | 上行 `lesson.result` / `stage.wrong` / `stage.idle` / `child.speak` |
| `GET /api/profiles/{pid}/stats \| progress \| wrong-book \| hanzi` | 统计 |
| `GET/POST /api/profiles/{pid}/playtime` | 护眼计时（前端心跳，每次 1–300 秒）；首次越线触发 `eyecare.reached` |
| `POST /api/stage/navigate` | 人工点播/AI 导航：课程 → `stage.show`（+课程字幕） |
| `POST /api/stage/command` | 推一条标准指令（经协议校验，html ≤64KB） |
| `GET /api/profiles/{pid}/stage/stream` | **SSE** 实时通道；`Last-Event-ID`/`after` 断线重放 |
| `GET /api/profiles/{pid}/stage/events?after=` `.../stage/state` | 轮询兜底 / 重连后恢复当前舞台与字幕 |
| `POST /api/parent/challenge` → `POST /api/parent/unlock` | 算术锁，得到 10 分钟 `X-Parent-Token` |
| `GET /api/parent/profiles/{pid}/report` `PATCH .../settings` `DELETE ...` | 家长后台（需令牌，令牌绑定身份） |
| `/templates/*` `/media/*` `/courses/<pack>/*` | 静态资源（`course-pack.json` 不对外） |

## 给后续阶段的约定

- 前端用 `EventSource('/api/profiles/{pid}/stage/stream')` 收指令；断线自动用 `Last-Event-ID` 重放；重连后可先取 `stage/state`。
- AI 导演（阶段 5）实现 `AIProvider.on_signal(signal, context) -> [command]`，或直接调用 `POST /api/stage/command`；Provider 拿不到数据库，只能收精简上下文、发标准指令。
- 进程内 `TestClient` 会缓冲无限 SSE：测试用 `?max_events=N` 或真实 uvicorn（见 `backend/tests/test_stage.py`）。
- 未做（留给后续阶段）：同路平台真实 whoami 头名核对与授权桥、前端、6 个正式模板、生成器。
