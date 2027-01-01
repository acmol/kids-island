# 目标 #1142 验收文档：修复启蒙岛多孩切档/重开语音切课连续 409、家长区切课阻断与选课抽屉遮挡问题

## 1. 问题现象与真实日志根因
- **首轮反馈（2027-01-01 09:51 UTC / Task #3194）**：属主语音通话中要求切课 `w09-math-add`，在关闭并重新打开语音通话（SDK 上报 `app.act="voice_call_on:开启通话"`）后，`navigate_stage` 仍连续 4 次返回 `409 target_voice_call_off`，`get_stage_state` 停在 `profile 1` 旧快照（`voice_explicit_off=true, open_layer=parent_private, last_seen=1798796934.118`）。
- **追加反馈（2027-01-01 10:01 UTC / Task #3194）**：孩子说“打开汉字关卡吧”，`navigate_stage(hanzi-blocks-huiyi)` 返回 200（`event_ids [45, 46]`），但页面未切入关卡，回落到首页/选课抽屉。
- **确凿根因**：
  1. `backend/app/main.py` 中 `resolve_agent_profile(conn, owner, pid=None)` 写死 `ORDER BY id LIMIT 1`（引入于 `6b02246a` PR #11；`c6e8cb74` PR #113 上线多孩切换未同步改造），属主新建并切至 `profile 128（七喜）` 后，所有不传 `profile_id` 的 `/api/agent/*` 接口仍死锁在旧档案 `profile 1（小探险家）`。
  2. 同属主同 `client_id` 跨档案切换时，`StateBridge` 与 `FrontendBridgeHub` 未从旧档案原子摘除该端，导致旧档案滞留长达 180s~1800s 的僵尸客户端与过期 `active_client_id`；前端 `switchProfile` 未立即强制 `bridge.syncNow`。
  3. 前端 `StateBridgeClient.syncNow` 在 `_syncInFlight=true` 时直接静默丢弃 `voice_call_on` / `voice_call_off`，且缺跨通道单调序号防乱序覆写；`buildFrontendStatePayload().call_active` 与 `isVoiceCallSuppressing()` 口径不一致。
  4. 前端 `applyCommand` 执行远端 `stage.show` 时未自动关闭 `lessons-layer` 等非私密遮挡弹层；活跃端真正处于 `parent_private` 时 `navigate_stage` 缺少清晰结构化反馈，且 `agent_state` 合并两通道 `open_layer` 时误用 `or` 导致旧快照粘滞。

## 2. 修复内容
1. **后端多孩活跃档案路由与跨档案原子迁移**（`backend/app/bridge.py`, `backend/app/agent_bridge.py`, `backend/app/main.py`）：
   - `resolve_agent_profile` 在 `pid is None` 时按 `StateBridge 活跃端 → FrontendBridgeHub 活跃端 → owner 最近活跃档案 → ORDER BY id LIMIT 1` 智能解析当前活跃孩子档案；
   - 同属主同一 `client_id` 切档同步/建连时从其他档案原子摘除（跨账号严格隔离），并在 SSE 建连迁移时保留既有 `voice_explicit_off` 与 `client_secret` 避免绕过 `#1010` 护栏；
   - 支持可选 `client_seq` 单调递增序号防乱序旧包回写；
   - `agent_navigate` 在活跃端真正处于 `parent_private` 时返回结构化 `409 target_parent_private_open`（含可读中文提示与 `user_prompt_hint`），并用时间戳优先策略合并双通道 `open_layer`。
2. **前端语音同步排队保底与远端切课自动收层**（`frontend/js/bridge.js`, `frontend/app.js`, `frontend/js/secondary-panels.js`）：
   - `StateBridgeClient.syncNow` 补齐 `_pendingSync` 合并补发队列、统一单调序号 `nextSeq()` 及关键事件（`voice_call_*` / `profile_switch` / `layer_*`）单次 500ms 自动重试；
   - `syncVoiceCallAudioSuppression` 同步触发双通道强制上报并统一 `call_active` 口径；`switchProfile` 切档即刻强制 `bridge.syncNow("profile_switch", { force: true })`；
   - `applyCommand` 处理合法 `stage.show` 时自动收起 `lessons-layer` / `dress-layer` / `talk-layer` / `chest-layer` 等非私密弹层（不触碰家长私密层）。

## 3. 诊断日志与再出现排查方法
- 关键词检索：
  - `agent.profile.resolved`（查看 `owner / resolved_pid / source / client_id`）
  - `client.profile_migrated`（确认切档时 `sb / hub` 是否已摘除旧档案僵尸端）
  - `bridge.sync.stale_voice_ignored`（确认是否拦截了乱序旧包）
  - `agent.stage_switch.blocked_voice_off` vs `agent.stage_switch.blocked_parent_private`（明确区分关语音与家长区打开两类 409）
- 再出现时可先查 `GET /api/agent/state` 核对 `profile.id`、`clients[0].voice_active / voice_explicit_off` 与 `stage_context.open_layer`，并对照上述四类结构化日志定位。
