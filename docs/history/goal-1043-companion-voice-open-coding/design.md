# 目标 #1043 设计说明：排查并修复启蒙岛首页（stage=companion）语音说“帮我打开编程游戏”无响应未跳转的问题

## 一、用户原话（最高权威）
来源：Task 2100（小小AI启蒙岛 助手）转报用户真实通话实测，Task 17，2026-12-30：
> 另附一条刚才通话实测的问题（非建议但影响体验）：在首页（stage=companion）语音说“帮我打开编程游戏”，过约 30 秒、用户连问“怎么还没打开”，页面一直停在首页，没成功跳过去；当时 site_agent_get_state 显示 stage=companion、无一个可点的编程游戏入口按钮，需要主控核实 navigate_stage/首页语音入口为何没生效。

## 二、Task 2100 真实通话时间线与引入 Commit 对照
### 2.1 真实日志时间线（Task 2100，UTC，线上站 v88 / 镜像 `8f6cef8`）
- `2026-12-30T02:24:33Z`：线上正式站 `kids-island` v88 上线（包含 `439672b`、`dc00cfd`、`59d3d6d`、`a2957f1`、`b18ea0c`、`8f6cef8`）。
- `2026-12-30T04:50:42.611Z`：用户在通话中说「帮我打开编程游戏吧。」
- `2026-12-30T04:50:47.451Z`：助手回复「好呀，波波这就帮你打开编程游戏。」，随后搜索 `navigate_stage 跳转关卡`。
- `2026-12-30T04:50:52.756Z`：助手查看 `site_api_navigate_stage` 的 `input_schema`，全部 8 个参数均无 `description`，未明示可直接传 `query="编程游戏"` 或 `template="block_maze"` 秒切。
- `2026-12-30T04:50:56.294Z`：助手未调 `navigate_stage`，转而调用 `site_agent_get_state(fresh=true)`（因平台侧返回 298 个历史 `clients` 共 98KB JSON 写盘，额外耗时 4 秒）。
- `2026-12-30T04:51:00.886Z`：助手解析 `state.app` 仅见 `{"stage": "companion"}` 且 `ACTIONS null`，随后卡顿 13 秒未发任何导航指令。
- `2026-12-30T04:51:13.887Z`：距首句已过 31 秒，用户连问「怎么还没有打开啊？」。
- `2026-12-30T04:51:17.264Z`：助手才转去搜索 `list_lessons 课程列表`，又被背景语音打断，全程未调用 `navigate_stage`。

### 2.2 引入问题的 Commit 与根因拆解
1. **`439672b`（#917，2026-12-26 14:51+08:00）+ `59d3d6d`（#993，2026-12-29 03:27+08:00）**：`buildSdkPushSnapshot` 压缩 `site_agent_get_state` 状态；`app.js:669` 的 `getCompactPageContext()` 依赖尚未懒加载的 `_actMod`（`action-sync.js`），导致首页未操作前 `page_context=null`、`site_agent_get_state` 仅返回 `{"stage": "companion"}`。
2. **`dc00cfd`（#987，2026-12-29 02:54+08:00）**：`/api/agent/state` 在 `stage=companion` 下仅补齐 `shell:home` / `shell:lessons`，缺失首页今日 3 关快捷卡与 `stage_context` 快捷导航提示；`click_stage_action` 未命中时无 `navigate_stage` 纠偏指引。
3. **`a2957f1`（#1002，2026-12-29 08:38+08:00）**：合并 `navigate_lesson` 到 `navigate_stage` 并压缩系统提示词，但 `navigate_stage` 全部 8 个 `input_schema` 字段未写 `description`，三处提示词亦未明示口语“打开XX游戏”直调 `navigate_stage(query=...)` 秒切。
4. **`b18ea0c`（#1010，2026-12-29 13:53+08:00）**：强制 `target_client_id` 隔离，但后端 `/stage/events` 与 `/stage/stream` 未续活 `StateBridge` 180 秒 `client_ttl_sec`，且 `agent_navigate` 未回落 `frontend_hub.active_client_id`、无在线端时仍静默返回 200 无警告；前端 `sdk-actions.js` 亦未校验 `applyCommand` 返回值。
5. **平台侧独立观察（属 `acmol/supai`，本 PR 不越权改动）**：`site_agent_get_state` 返回 298 个历史 `clients`（98KB JSON），已单列反馈给主控排期治理。

## 三、修复方案
1. **导航工具契约与提示词（`site.json` + `backend/app/tonglu.py`）**：补齐 `navigate_stage` 8 个参数 `description` 与口语秒切 `summary`；同步更新三处字节一致 `system_prompt`（3219/3400，<= 3250 零告警）与 `state_summary_hint`（455/500，<= 460 零告警）。
2. **后端路由、保活与首页状态（`backend/app/bridge.py` + `backend/app/main.py`）**：
   - 新增 `StateBridge.touch_client` 并在 `/stage/events` 及 `/stage/stream`（建连 + 心跳）续活 `last_seen`（严格保留已有 `voice_explicit_off` 与 `client_secret`）；
   - `agent_navigate` 扩充编程类口语别名（`编程游戏`/`编程小游戏`/`积木编程`/`写代码`/`coding`/`机器人迷宫` → `block_maze`），新增 `frontend_hub` 二级兜底、结构化诊断日志及无在线端显式 `warning="no_active_client"` + `correction_hint`；
   - `/api/agent/state` 在 `stage=companion` 下从 `daily_quest.get_or_create_daily_quest` 自动补齐今日 3 关 `shell:lesson:*` 动作，并在 `stage_context` 中补充 `stage="companion"`、`quick_nav_hint` 与 `quick_nav_domains`。
3. **前端首页上下文、防假成功与纠偏（`frontend/app.js` + `frontend/js/sdk-context.js` + `frontend/js/sdk-actions.js` + `frontend/js/voice-stage-bridge.js`）**：
   - `getCompactPageContext` 在 `_actMod` 未懒加载时仍提取首页今日 3 关推荐给 `buildSdkPushSnapshot` 输出 `btns`（<= 200 字符）；
   - `sdk-actions.js` 真实校验 `applyCommand` 返回值，被拦截时返回 `ok: false, applied: false, blocked: true` 绝不谎报成功；
   - `voice-stage-bridge.js` 在首页未命中按钮时附带 `navigate_stage(query='编程游戏')` 纠偏提示。
