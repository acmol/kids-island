# 目标 #986 验收文档：修复启蒙岛冷启动立即触发护眼休眠（sleepy 场景）并优化休息提醒交互

## 1. 用户原话与背景
- **用户原话**（小小AI启蒙岛 助手 Task 2100 转达，2026-12-28）：
  - 「你把这个这个启动的时候这个休眠什么这个东西给改一下吧。 这有点问题啊，这个老是第，刚打开就提示休，休息一下。」
  - 「你直接给主控说吧，让主控去改就行了。」
- **现场证据**（2026-12-28 23:14 `get_stage_state`）：当日分时段累计 `used_seconds=1850`（18:38 为 950s，21:23 后达 1850s），超过 `daily_limit_minutes=30`（1800s）；重新打开站点立刻进入 `stage: {op:'stage.show', kind:'companion', scene:'sleepy'}` 并播报“波波打了个哈欠～…明天再一起玩吧！”。

## 2. 根因结论与引入 Commit
1. `backend/app/stage.py` / `backend/app/ai.py`（`a334596b`，2026-12-16）+ `backend/app/director.py`（`6b02246a` / PR #11，2026-12-19）：`eyecare.reached` 将瞬态 `sleepy` 舞台与字幕覆写进 `StageHub` 持久恢复态 `ch.stage`/`ch.subtitle`，冷启动 `restoreStageState()`（`fb07b7eb`，2026-12-16）无条件重放并弹全屏休息层。
2. `frontend/app.js`：`startPlaytime()`（`fb07b7eb`，2026-12-16）与 `syncPlaytimeAndProfile()`（`8b46a304` / PR #25，2026-12-20）只要当日 `reached===true` 即直接弹全屏 20 秒锁屏遮罩。
3. 休息弹窗按钮硬置 `disabled` 20 秒、屏蔽 `Escape`，关后未恢复主舞台，形成死锁。
4. `playtime` 心跳缺少前台活跃交互检测（idle gating）与同设备多标签页互斥租约，后台/挂机/多 Tab 存在虚增风险。
5. 家长看板缺少护眼开关与今日快捷续时能力。

## 3. 核心改动摘要
- **后端**：
  - `StageHub.publish()` 不再将瞬态 `sleepy` 舞台/字幕覆写到持久化 `ch.stage`/`ch.subtitle`（事件流与实时 SSE 100% 兼容）。
  - `db.py` 幂等迁移：`profiles.eyecare_enabled`（默认 1）与 `daily_usage.extra_limit_seconds`（默认 0）。
  - `scoring.py` / `main.py`：保持 `GET /api/profiles/{pid}/playtime` 5 字段响应完全兼容；新增 `POST /api/profiles/{pid}/playtime/extend`（属主隔离 + 参数校验）；`PATCH /api/parent/profiles/{pid}/settings` 支持 `eyecare_enabled`（家长锁保护）；`POST /playtime` 支持可选 `report_id` 幂等去重；温和化 `eyecare.reached` 播报文案。
- **前端**：
  - `restoreStageState()`、`startPlaytime()`、`syncPlaytimeAndProfile()` 冷启动/回前台绝不弹 `rest-layer`、绝不重放 `sleepy` 舞台或字幕（0 闪屏）。
  - `sendPlaytime()` 仅在当前会话活跃游玩首次跨线或已满额会话连续活跃满周期时触发温和提醒；引入 60 秒无交互挂机暂停 + `localStorage` 多 Tab 互斥租约 + `report_id` 幂等。
  - 温和护眼提醒弹窗取消 20 秒硬锁死，提供立即可用的「继续玩一会儿 (+15分钟)」与「返回首页」双按钮（支持 `Escape`），关后保证舞台可玩。
  - 家长看板「护眼小约定」新增「开启温和护眼提醒」开关与「今日续时 +15 分钟」按钮。

## 4. 验收测试覆盖
- 后端回归：`backend/tests/test_goal986_eyecare_startup.py`（4 项，含 1850/1800s 现场复现、续时与越权 404/422、家长开关与 403/404、`report_id` 幂等）。
- 前端 Playwright E2E：`frontend_tests/test_goal986_eyecare_startup_e2e.py`（4 项，含 1850/1800s 满额冷启动三视口 0 闪屏可玩、温和弹窗双出口续时与回首页、挂机/后台/双 Tab 防虚增、家长看板开关与续时）。
- 既有兼容：全部后端单测、`test_stage2_e2e.py`、`test_stage5_bridge_e2e.py`、`test_stage6_polish_e2e.py`、5 套静态护栏、`build_site_zip` / `verify_site_release` 全部通过。
