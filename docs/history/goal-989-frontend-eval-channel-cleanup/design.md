# 目标 #989 设计与根因分析：摘除重叠后端队列通道 `frontend_eval` 并加固活跃 Tab 路由与沙箱执行链路

## 1. 问题背景与真实生产实证
- **关联目标**：`#989`（任务 Task 2898）
- **线上复现记录**（2026-12-28 23:19–23:20 +08:00，站点助手 Task 2100，`https://kids-island.tonglu.ai/`）：
  - `eval-4408767586b0`（`w08-coding-classify`, `finished`, `event_id: 27`）：`created_at=1798471159.044`，2 秒后超时返回 `ack:false, timed_out:true, status:"pending"`；实际在 `completed_at=1798471171.709`（**12.665 秒后**）执行成功（`ok:true, ack:true`）。
  - `eval-c4546ea1bfae`（`w12-coding-eco`, `active`, `event_id: 31`）：`created_at=1798471221.468`，2 秒后超时返回 `ack:false, timed_out:true, status:"pending"`；实际在 `completed_at=1798471227.713`（**6.245 秒后**）执行成功（`ok:true, ack:true`）。
  - **对照实验**：24 秒后同一页面调用平台原生 `site_agent_inject_js`，1.33 秒即返回 `status:"done"`，证明页面未卡死也未休眠。

## 2. 根因结论与引入 Commit 时间线
- **直接引入 commit**：`0dc5f34c1a3769df185bc064bdcdde7c0079b9b4`（PR #76，#961，合入时间 `2026-12-28 00:55:04 +0800`）。该提交在 `site.json` 与 `SITE_AGENT_SYSTEM_PROMPT` 中暴露了后端队列式 `frontend_eval`（默认 `wait_ms=2000`）与 `get_frontend_eval` 并作为“看舞台 DOM”首选示例，与同一提交落地的前端 SDK 直连动作 `site_agent_control(kind='action', action='stage_eval')` 以及平台 `site_agent_inject_js` 形成高度重叠。
- **叠加历史根因**：
  1. `1dcefa89`（#712 N-08，2026-12-19 20:53 +0800）：为消除轮询风暴，前端 SSE 阻断/缓冲后的降级轮询退避至 3–5 秒，与 `frontend_eval` 的 2 秒同步等待窗口天然冲突（线上实测 6.245s / 12.665s）。
  2. `00d68ff`（#698）：`FrontendBridgeHub` `CLIENT_STALE_SEC=1800`（30 分钟），`_pick_active` 按 `(call_active, visibility, updated_at)` 排序未优先校验活跃度，导致失活旧 tab 劫持路由且无离线快速失败。
  3. 排查确认与 `#986`（护眼休眠 `sleepy`）及通关结算动画无关：`w08` 结算后 iframe 始终在线并最终成功执行。

## 3. 架构决策：做减法收敛通道 + 底层全链路加固
1. **移除重叠通道（彻底消除选错根因）**：
   - 核查确认平台原生 `site_agent_get_state` / `site_agent_inject_js`（宿主同源 DOM）+ 平台 SDK 直连动作 `site_agent_control(kind='action', action='stage_eval')`（`sandbox="allow-scripts"` iframe 沙箱 DOM/SVG/JS，经 `frontend/js/stage-eval-action.js` 毫秒级直连）已 100% 覆盖 `site_api_frontend_eval` / `get_frontend_eval` 的全部能力，无不可替代职责。
   - 从 `site.json` `api[]` 移除 `frontend_eval` 与 `get_frontend_eval`，同步更新三处 `system_prompt` 与 `state_summary_hint` 清晰划分分工；在 `tools/build_site_zip.py` 的 `validate_release_manifest()` 中新增防回流守卫，禁止重新暴露。
2. **后端兼容端点与共享路由加固**：
   - `/api/agent/frontend/eval`（POST/GET）标为 `deprecated=True` 保持内部兼容；
   - `FrontendBridgeHub` 增加 `CLIENT_ALIVE_SEC=180` 活跃优先仲裁与事件驱动 `asyncio.Event` 唤醒；
   - `_resolve_eval_target` 融合 `FrontendBridgeHub` + `StateBridge` + `StageHub.subscribers`，显式传入离线旧 `client_id` 时自动回退到当前活跃 tab（`fallback_used=True`），无活跃端时 0ms 快速失败（`status="failed", failure_reason="no_active_client"/"target_client_stale"/"target_client_offline"`），附完整诊断字段与 `log.warning`。
3. **前端一致性与切关挂载缓冲**：
   - `app.js` 与 `StateBridgeClient` 统一共享唯一 `clientId`；
   - `StageManager.evalInSandbox` 在模板 iframe 挂载中缓冲待执行指令并在 `iframe.onload` / `stage.ready` 立刻刷出，避免切关瞬间丢 `postMessage`；
   - `stage-eval-action.js` 补充 `elapsed_ms`、`stage_kind`、`template`、`lesson_id`、`client_id` 结构化诊断字段，零增加首屏预算（懒加载模块）。
