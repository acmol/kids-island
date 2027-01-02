# 目标 #1190 设计说明：启蒙岛接入默认「波波」唤醒词模式、NOMI 四态视觉与显式免唤醒切换

> 关联目标：`#1190`（`acmol/kids-island`）
> 上游底座：`acmol/supai` 目标 `#1189` / PR `#1679`（`docs/history/site-voice-wake-word-nomi/design.md`）

## 1. 架构与契约对齐
1. **单一事实源清单声明**：
   - `site.json` 的 `agent` 与 `site_agent` 两处均声明：
     - `wake_words`: `["波波", "宝宝", "伯伯", "播播"]`（主唤醒词「波波」+ 常见儿童/ASR 同音容错）
     - `voice_trigger_mode`: `"wake_word"`
     - `reply_window_ms`: `6000`
   - `backend/app/main.py` 的 `GET /api/voice-call/config` 读取 `site.json` 返回 `voice_trigger`、`voice_trigger_mode`、`wake_words`、`reply_window_ms`。
   - `tools/build_site_zip.py` 默认 `full` 模式严格校验并保留上述 3 字段；提供 `--legacy-platform-agent-keys` 供主平台尚未部署 `#1189` 时平滑滚动发包（仅剔除 `agent` 中那 3 个新键，保留 `site_agent` 与全部 4 权限 / 4 scopes / 15 APIs），待主平台部署 `#1189` 后，前端通过 `hello` 帧透传唤醒词配置即零改动激活完整服务端四态。
2. **前端协议接入、零回流懒加载与优雅降级（`frontend/js/supai-sdk-bridge.js` + `frontend/js/voice-trigger-ui.js`）**：
   - `SupaiSdkBridge` 在 `api.create(...)` 中显式传入 `wakeWords`、`voiceTriggerMode`、`replyWindowMs`、`voicePromptBar: false`（禁用 SDK 默认黑底胶囊，由启蒙岛绘本风 UI 承接）及 `onVoiceInteractionState`；
   - 全部唤醒词引导、NOMI 四态光环/样式、0ms 轻音效、浮层开关卡片抽离至零静态回流的按需懒加载模块 `frontend/js/voice-trigger-ui.js`（注册进 `FORBIDDEN_LAZY_MODULES`，守住 `shell_wire = 147.91KB < 148KB` 零预警线）；
   - 同时订阅 `window` 事件 `supai:voice-interaction-state` 与 `supai:voice-trigger-mode`，支持 `reply_window` 本地超时自动归位 `standby`；
   - `detectVoiceTriggerCapability(sdk)` 对旧版无新 API 的平台 SDK 做安全特性检测与零报错优雅降级（AI 播报期间同步联动 `busy` 态，本地偏好仍可切换并持久化）。
3. **NOMI 四态活体视觉、0ms 轻音效与清晰引导提示**：
   - `voice-trigger-ui.js` 为波波 SVG 动态注入柔和光环与声波弧，实现四态视觉：`standby`（安静呼吸）、`awake`（翠绿柔光环 + 转向微仰 + 0ms 轻“叮”音）、`busy`（暖琥珀专注旋转光环 + 思考气泡）、`reply_window`（天蓝倾听呼吸光环 + 声波弧 + 轻柔提示音）；
   - 首页波波上方提示气泡（`.companion-hint`）、底栏紧凑状态胶囊（`#voice-wake-pill`，做题舞台亦清晰可见且不遮挡主舞台 iframe）、首次连通温和 toast 协同呈现面向 4–5 岁幼儿与家长的零黑话中文引导；
   - 「和波波说话」浮层（`#talk-layer`）与小助手状态卡片（`#assistant-diag-panel`）均提供显式「开启免唤醒模式 / 切回喊“波波”唤醒」开关，附直白风险说明并持久化至 `localStorage["kids-island:voice-trigger-mode"]`。

## 2. 诊断日志与“再出现时怎么查”
- 所有前端唤醒词模式切换、四态流转均输出脱敏结构化日志 `[kids-island][voice-trigger] state` / `mode_changed`（含 `mode`、`state`、`reason`、`expiresInMs`、`sdkSupported`、`source`，绝不打印 token/cookie/用户隐私全文）。
- 排查步骤：
  1. 若用户反馈“喊波波没亮/没叮声”：在浏览器控制台搜索 `[kids-island][voice-trigger]`，检查 `sdkSupported` 是否为 `true`（确认主平台是否已部署 `#1189` 新 SDK）及当前 `mode` 是否误切到 `free_talk`；
  2. 若用户反馈“上线后依然免唤醒”：检查 `localStorage["kids-island:voice-trigger-mode"]` 是否曾由用户手动开启 `free_talk`，以及服务端 `vcall.interaction_state` 日志确认服务端 `wake_words` 已生效。

## 3. 回滚方案
- 零数据库变更、不触碰平台主代码；
- 如需快速回退线上站点：使用 `rollback_site` 回滚至上一版（v140）或 `git revert` 本 PR 并重新发布，零数据残留。
