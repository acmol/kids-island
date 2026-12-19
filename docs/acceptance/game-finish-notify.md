# 游戏结束主动通知常驻助手验收清单（#713）

## 1. 功能验收项
1. **内置游戏结束通知且防重**：
   - 玩完内置小游戏（如 `island-count`、`count_bond` 等），游戏过程中单步点击/答错不触发 `notifyAgent: true`；
   - 通关结算时，宿主通过 `SupaiSdkBridge.pushState({ notifyAgent: true, summary })` 发出**唯一一条**极简结构化摘要（含游戏名、内置类型、通关状态、得分、星星、答对题数、耗时），`state.last_game_finish` 同步更新且快照 `< 8KB`；
   - 同局重复触发 `lesson.result` 时幂等拦截，不产生第 2 条通知。
2. **AI 现场生成 HTML 小游戏（`stage_kind=html`）`postMessage` 协议**：
   - 通过 `stage_command`（`stage.show`, `kind="html"`）加载「小熊森林数数」沙箱小游戏（`sandbox="allow-scripts"` 无 `allow-same-origin`）；
   - 发送 `kids-island:game_progress` 进度消息仅限流静默更新本地状态，**绝不触发 `notifyAgent: true`**；
   - 通关时发送 `kids-island:game_finished`（原生 `postMessage` 或 `window.KidsGame.finish`），宿主转发为唯一一条 `notifyAgent: true` 通知并同步更新前端状态和后端 `/api/agent/state`。
3. **安全与防御验收项**：
   - 主窗口伪造 `window.postMessage` 被拦截（`source_mismatch`）；
   - 非活跃/第三方 iframe 伪造 `postMessage` 被拦截（`source_mismatch`）；
   - 超大 payload（> 4096 字节）被拦截（`payload_too_large`）；
   - 非法 `protocol` / `version` / 错误 `nonce` 被拦截；
   - 同局重复 `game_finished` 被幂等拦截（`duplicate_run`）；
   - 短时间换 `run_id` 高频刷屏被限流拦截（`rate_limited`）；
   - 敏感词（`Bearer ...`、`cookie`、`parent_token`）自动脱敏剥离。
4. **角色设定、文档与线上部署验收项**：
   - `site.json`、`backend/app/tonglu.py` 与 `docs/architecture.md` 均包含协议规范、克制推送纪律及可直接复用的示例代码片段；
   - 后端单测 + Playwright E2E + GitHub Actions CI 全绿；
   - `full` 模式发布更新 `https://kids-island.tonglu.ai/`，完整保留 `#699` 权限声明与 `/data/kids.db` 数据，核对 `/healthz` 及前端新代码生效。
