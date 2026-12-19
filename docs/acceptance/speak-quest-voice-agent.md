# 启蒙岛开口说话闯关与常驻语音 Agent 操控底座验收标准（目标 #698）

## 1. 验收范围
- **平台协同**：同路平台前置目标 #699 已建（按审批放开站点麦克风、复用现有实时语音通话、每用户专属常驻 Agent Task 与站点前端感知/操控，前期不计费）。
- **后端底座**：`backend/app/agent_bridge.py`、`backend/app/stage.py`、`backend/app/db.py`、`backend/app/main.py`、`site.json`。
- **前端通话与桥接**：`frontend/js/voice-call-client.js`、`frontend/js/stage.js`、`frontend/app.js`、`frontend/index.html`、`frontend/styles.css`、`frontend/sw.js`。
- **模板与周课**：`templates_src/kit.js`、`templates_src/kit.css`、`templates_src/speak_quest.src.html`、`templates_src/{count_bond,flash_card,pattern_strip}.src.html` → `templates/*.html`、`templates/schemas/speak_quest.json`、`templates/schemas/examples/speak_quest.json`、`courses/island/weeks/speak_quest.json`（3 阶 15 关）。

## 2. 核心验收项
1. **默认常开通话 + 显式开关持久化**：进站默认开启通话，支持模拟同路 `/web/vcall/ws` 16kHz PCM16 上行与 24kHz TTS 播放；点击角落通话按钮可显式关闭并跨刷新持久化，再点可重开。
2. **前端/HTML 实时状态感知与多端仲裁**：前端自动上报 `<24KB` 结构化状态与 HTML 摘要（0 截图请求）；多 `client_id` 并发上报时按 `call_active > visible > ts` 准确仲裁活跃端；关键行为写入 `/agent/events`。
3. **按需单张截图**：仅当 Agent 调用 `/frontend/screenshot/request` 时才触发 `stage.capture` 并回传有效 PNG data URL，平时截图数为 0。
4. **安全沙箱 JS 注入与越权防护**：`stage.eval` 仅在 `sandbox="allow-scripts"` iframe 内执行并回传结果；沙箱无法读取父窗口 `localStorage`/`cookie`/家长令牌；非沙箱舞台拒绝执行；跨 `owner` 访问前端状态/截图/注入/动态关卡均返回 404。
5. **动态增加关卡**：`POST /api/courses/dynamic/lessons` 持久化至 SQLite，立即可在目录可见、可跳关打开、可正常记分攒星，且严格按 `owner_id` 隔离。
6. **必须开口说话新玩法（`speak_quest` 15 关）**：Schema 严格校验通过且非法参数被拒；`weeks/speak_quest.json` 静态直访返回 404；念字词/对话关可通过 Agent `voice_answer` 过关，声控关（吹泡泡/风车/叫醒小熊等）可通过假 WAV 麦克风电平满格过关，无麦/禁麦环境降级兜底可用。
7. **现有小游戏语音答题 + 零回归**：`count_bond`、`flash_card`、`pattern_strip` 可通过语音答题指令过关记分，原点击交互与既有全量 E2E 零回归。
8. **iPad 双屏零滚动 + 正式站上线实测**：1024×768 与 768×1024 零滚动条与真实截图；CI 全绿合入 `master` 并发布至 `https://kids-island.tonglu.ai/`（保持私有与 `/data/kids.db` 不变），线上实测通过并如实核查 `Permissions-Policy` 状态。

## 3. 未验证项说明
- **同路平台真实语音通话端到端直连与线上真开麦**：依赖新建的平台前置目标 #699（放行站点 `Permissions-Policy: microphone=(self)` 与开放动态站点接入 `/web/vcall/ws` + 每用户专属 Agent Task）；当前线上反代仍注入 `permissions-policy: microphone=()`，待 #699 上线部署后即可零改代码直接连上。
- **真机 iPad Safari 真实人声收音与外放回声抑制**：受容器无实体 iPad 硬件限制，通过 Chromium 1024×768 / 768×1024 + fake WAV 音频 + mock 同路 WS 覆盖完整链路，真机体验留待 #699 部署后由属主实测。
