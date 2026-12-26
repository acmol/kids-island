# 目标 #917 决策记录与实现变更摘要（站点上下文 Push / Pull / 纠偏与统一开口总控）

- **目标**：`#917` 制定启蒙岛站点上下文 Push/Pull/纠偏提醒准则并重构精简状态推送（根治杂乱与截断）并上线
- **核心设计规范**：见 [docs/design/agent-context-push-vs-pull.md](../../design/agent-context-push-vs-pull.md)

## 关键架构决策记录

1. **SDK Push 快照与后端 8KB Pull 快照彻底解耦（选定方案 A）**
   - **背景**：平台 `site_agent.py` 对每条语音/状态变化硬限 480 字符、重要事件硬限 360 字符，超长即按字符暴力截断成非法 JSON；而启蒙岛后端 `/api/agent/state` 仍需完整 8KB 快照支持 `get_stage_state` Pull 查询与按需截图。
   - **决策**：保留 `StateBridgeClient.buildSnapshot()` 服务自家后端与 Pull API；新增 `frontend/js/sdk-context.js`（`buildSdkPushSnapshot`）专供 `SupaiSdkBridge`，硬预算 `<=200 字符 / <=380 UTF-8 字节`，按优先级字段级裁剪，100% 保证合法 JSON。
   - **被否决备选**：直接缩减 `StateBridgeClient.buildSnapshot()` 会导致后端 `get_stage_state` 与本地按需截图丢失星星、时长与摘要信息，故否决。

2. **`localSpeech` 仅在活跃态上报 `{ speaking: true }`，空闲态完全省略**
   - **背景**：`#821` 音频仲裁需要 AI 实时知道本地点读正在发声（防抢话），但旧快照在空闲态长期携带 `endedAt`（13 位毫秒时间戳）和 120 字 `lastSpokenText`，每次播完必造假 diff。
   - **决策**：Push 快照仅在 `localSpeech.speaking === true` 时输出 `{"speaking": true}`；空闲态完全省略该键，配合 `SupaiSdkBridge` 语义签名去重消除一切抖动。

3. **统一开口总控：`advisory: true` 后台自动提示语分流（属主 2026-12-26 拍板）**
   - **背景**：语音通话模式下仅带 `[say]` 前缀会朗读，不带 `[say]` 静默不出声。
   - **决策**：后端 `SubtitleSpeak` 增可选 `advisory` / `event_kind`，`navigate()` 与 `director.py` 后台自动提示语打标；语音在线时前端仅静默更新字幕并将脱敏极简 `suggested_speech`（≤60 字）推给助手由助手统一决定说不说/怎么说（可沉默）；语音离线及用户主动点读保持原有本地播报，零回归。

4. **犯错才提醒：`correction_hint` 仅在异常响应返回**
   - **决策**：`/api/agent/navigate`、`/api/stage/navigate`、`/api/agent/command` 在 404/422 错误 `detail` 中返回结构化 `correction_hint`，指引助手改调 `list_lessons` 或 `search_site_apis`；成功响应零冗余说教。
