# 目标 #1043 验收清单：启蒙岛首页（stage=companion）语音打开编程游戏无响应未跳转修复

## 1. 自动化回归测试
- 后端专项单测与安全回归：`backend/tests/test_goal1043_companion_voice_open_coding.py`（4 组用例）
  - `site.json` 中 `navigate_stage` 参数 `description`、三处 `system_prompt` 一致且 <= 3250 零告警、`state_summary_hint` <= 460、`api` <= 17；
  - 首页 `stage=companion` 下 `GET /api/agent/state` 自动暴露今日 3 关 `shell:lesson:*` 与 `stage_context.quick_nav_hint` / `quick_nav_domains`；
  - `POST /api/agent/navigate` 口语（“编程游戏”“帮我打开编程游戏”“写代码”“coding”“积木编程”）稳定命中 `block_maze`；
  - 200s 首页停留经 `/stage/events` 保活不失活、无活跃端显式返回 `warning="no_active_client"` + `correction_hint`，以及安全红线（关麦 409 `target_voice_call_off`、跨账号 404）。
- 前端 Playwright E2E 回归：`frontend_tests/test_goal1043_companion_voice_open_coding_e2e.py`
  - 首页 `stage=companion` 下 `site_agent_get_state`（`getCompactSnapshot`）携带 `btns` 且 <= 200 字符、`/api/agent/state` 暴露今日 3 关与快捷导航提示；
  - 首页 `click_stage_action(label='编程游戏')` 未命中时返回 `navigate_stage` 纠偏提示；
  - SDK 桥接 `navigate_stage(query='帮我打开编程游戏')` 立即返回 `ok=true, applied=true` 并真实跳转到 `block_maze` 沙箱；
  - 切回首页 200s 保活后直调 `POST /api/agent/navigate(query='编程游戏')` 经 SSE 秒跳 `block_maze`；
  - 关麦态下严格拦截返回 `ok=false, blocked=true`（不破坏 #1010 红线）。

## 2. 静态门禁与预算校验
- `tools/build_templates.py --check`
- `tools/build_frontend.py --check`（首屏外壳零告警）
- `tools/build_site_zip.py` + `tools/verify_site_release.py`
- `tools/check_experience_quality_guardrails.py` & `v2` & `v3 --strict-no-debt`
- `tools/check_voice_wakeup_guardrails.py --strict-no-debt` & `v3` & `v4` & `v5` & `v6`
- `tools/e2e_shards.py --verify --total 4`

## 3. 正式站发布与线上核验
- PR 合入 `acmol/kids-island` `master` 且 CI 全绿后，发布至 `https://kids-island.tonglu.ai/`（`site_id=c6a10e8f-ff03-465b-94ca-3adf9a3e682a`）；
- `get_site` 核验线上新版本、4 项 `permissions`、4 项 `platform_scopes`、`agent` 配置与 `navigate_stage` schema 零丢失；
- 核验匿名私有隔离 302、`/healthz` 200、`KIDS_DB=/data/kids.db` 未损，并完成端到端活体实证与脱敏截图。
