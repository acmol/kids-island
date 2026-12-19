# 阶段 5 设计文档：状态注入桥与同路动态站点/授权联调（#621 对齐 #699）

## 1. 背景与目标对齐

本阶段实现 `docs/architecture.md` §3、§4.2、§6 定义的状态注入桥、同路动态站点授权与常驻 Agent Task 适配层、AI 导演快速导航与现场改题闭环，并与平台侧目标 #699（动态站点通用底层能力 / AI 浏览器底座）保持接口、权限声明与安全边界的完全对齐。

## 2. 总体架构

```
浏览器前端（iPad / 桌面全屏 PWA）
  ├─ frontend/js/bridge.js（StateBridgeClient）
  │    ├─ sessionStorage client_id + visibility + voice_active
  │    ├─ 定期(120s)/切页静默同步 -> POST /api/profiles/{pid}/bridge/sync (<8KB)
  │    ├─ 20s 停顿自动检测 -> POST /api/profiles/{pid}/events (stage.idle)
  │    ├─ 最近 3 步操作队列 -> 随黄金节点注入
  │    └─ 仅响应 capture_snapshot 指令 -> Canvas 脱敏单张 JPEG (<=200KB)
  ├─ frontend/js/voice.js（VoiceCompanion）
  │    ├─ 启动探测 GET /_supai/voice-call/info
  │    ├─ 平台开放时：默认常开通话（可显式关闭/重开），复用 /_supai/voice-call/ws
  │    └─ 平台未开放(404/403)/断网：静默降级为本地语音伴随 + 快捷/文字开口浮层
  └─ frontend/app.js（主舞台 + 字幕轨 + 沙箱 iframe）
       └─ 所有 template / AI 微调 html 强制 sandbox="allow-scripts"（无 allow-same-origin）
                           │
                           ▼  同源 HTTP / SSE + 600ms 轮询兜底
FastAPI 后端（backend/app/）
  ├─ bridge.py（StateBridge）：<8KB 快照清洗、多端 client_id 仲裁、按需截图冷却与魔数校验、脱敏诊断日志
  ├─ tonglu.py（TongluSiteProvider）：按 (site_id, owner_id) 持久化专属常驻 Task（site_agent_bindings），
  │    支持旧 Task 404/410 自动重建；未配置/无令牌/4xx/5xx/断网时优雅降级至 fallback
  ├─ director.py（DirectorEngine + build_remix_commands）：4 类黄金节点 + 快速导航 + 模板参数微调/安全沙箱微调 HTML
  └─ main.py：/api/profiles/{pid}/bridge/* + 标准化站点工具 /api/agent/*（对齐 site.json api[]）
```

## 3. 核心设计决策记录

| 决策项 | 选定方案 | 否决备选 | 理由 |
|---|---|---|---|
| 同路平台 HTTP 客户端 | Python 标准库 `urllib.request` | 新增 `httpx`/`requests` 进生产镜像 | 零新增生产镜像依赖，容器构建更快更稳，且完全支持超时/自定义头/状态码 |
| 专属 Agent Task 绑定维度 | SQLite `site_agent_bindings(site_id, owner_id)` | 仅内存字典或按 `client_id` 绑定 | 符合 #699 要求：刷新/换端/重启后复用同一专属 Task，旧 Task 404/410 自动重建 |
| 多浏览器标签页仲裁 | `voice_active + visible > voice_active > visible > last_seen` | 后到覆盖先到 | 后台隐藏标签页不会夺走活跃权或覆盖前台状态，按需截图只发给活跃端 |
| 按需截图方式 | 仅响应服务端 `capture_snapshot` 后用 Canvas 生成脱敏 JPEG | 定时截屏或引入第三方 html2canvas CDN | 线上 CSP 禁外联且流量需受控；Canvas 零依赖、天然不绘制家长锁、严格 <=200KB |
| 线上发布清单兼容 | 仓库 `site.json` 保留完整 #699 契约；`tools/build_site_zip.py --mode compat` 生成当前线上兼容包 | 删减仓库 `site.json` 权限或硬推触发 400/409 | 既与 #699 完全对齐，又不阻塞在 #699 上线前完成线上实测；#699 上线后 `--mode full` 零改造切换 |
| 语音入口 UI 落位 | 融入已有底部 `#subtitle-rail` 右侧圆形按钮 + 点击弹层 | 在主舞台顶部/底部新增常驻状态栏 | 严格守住 iPad 横竖屏主舞台 75%～85% 占比铁律，不挤占主内容区 |

## 4. 安全边界与可观测排障

- **沙箱隔离**：`<iframe sandbox="allow-scripts">` 绝不加 `allow-same-origin`；后端 `validate_sandbox_html()` 拦截 `document.cookie` / `localStorage` / `parent_token` / 外联 `fetch` 等危险片段与 >64KB 超大载荷。
- **零凭据泄露**：`sanitize_value()` 递归剥离 `cookie`/`token`/`secret`/`password`/`parent_lock`/`challenge` 等键与 `Bearer`/`supai_session` 值；前端遇到家长锁/家长看板层时快照摘要自动替换为 `[parent_private_layer]`，Canvas 截图自动遮蔽。
- **跨用户隔离**：`/api/profiles/{pid}/bridge/*` 与 `/api/agent/*` 全部校验 `owner_id`，访问他人档案统一返回 404。
- **再出现异常时怎么查**：
  1. `GET /healthz` 核对 `bridge: "ok"`、`ai_provider`、`ai_fallback`；
  2. `GET /api/profiles/{pid}/bridge/status` 查看 `active_client_id`、`snapshot_bytes`、`tonglu.mode`、`tonglu.last_reason`、`tonglu.last_http_status` 与 `task_binding`；
  3. `GET /api/profiles/{pid}/bridge/logs` 查看最近 50 条脱敏触发日志（含 `trigger_type`、`provider`、`outcome`、`fallback_reason`、`command_ops`）；
  4. 容器日志检索关键词 `kids.tonglu` / `tonglu fallback` / `drop invalid command`。
