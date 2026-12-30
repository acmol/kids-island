# 目标 #1035 验收清单：修正「魔法改题未获得星星」提示不全与纯样式修改保分引导

## 1. 自动化回归测试
- 后端专项单测与安全校验：`backend/tests/test_goal1035_taint_keep_score_guidance.py`（4 组用例）
  - `stage_eval` / `/game-sessions/taint` 结构化 `score_tainted` + `keep_score_hint` + 只读/demo 区分；
  - 通关前预开启保分（`keep_score_armed`）→ 独立通关自动结星 + 家长看板标红 + 幂等保护 + 二次注入自动撤销预授权；
  - 切关后 `400 session_not_js_injected` 清晰文案与 `recent_js_injected_session` 指针 + 显式传 `game_session_id` 补保 + 跨账号 404 / 错 ack 400 / 短 reason 400 安全验证；
  - `site.json` 与 `tonglu.py` 三处提示词一致且 ≤ 3250 零告警、`keep_score_after_js_inject` 工具描述与 `input_schema` 完整。
- 前端 Playwright E2E 回归：`frontend_tests/test_goal1035_taint_keep_score_e2e.py`
  - 场景一：`maze-g3-cond-01` 纯 CSS `stage_eval` 返回值验证 → 未保分通关完整角标/Toast/结算卡提示 → 切关前 `keep_score_after_js_inject` 即时翻转正向得星；
  - 场景二：`maze-g3-cond-02` 通关前预开启保分 → 孩子独立通关自动获得 2 颗星且无残留误导文案；
  - 场景三：切关后误调 `400 session_not_js_injected` 清晰报错验证。

## 2. 静态门禁与预算检查
- `tools/build_templates.py --check`
- `tools/build_frontend.py --check`
- `tools/build_site_zip.py` + `tools/verify_site_release.py`
- `tools/check_experience_quality_guardrails.py` & `v2`
- `tools/check_voice_wakeup_guardrails.py --strict-no-debt` & `v3` & `v4` & `v5` & `v6`
- `tools/e2e_shards.py --verify --total 4`

## 3. 正式站发布与隔离活体复核
- PR 合入 `acmol/kids-island` `master` 且云端 CI 全绿后，发布至 `https://kids-island.tonglu.ai/`（`site_id=c6a10e8f-ff03-465b-94ca-3adf9a3e682a`）；
- 核验 `get_site` 线上 `agent.system_prompt`、`api[keep_score_after_js_inject]`、4 项权限与 4 项 `platform_scopes` 完整生效；
- 核验匿名访问 302 私有隔离、`Permissions-Policy: microphone=(self)`、`/data/kids.db` 未损、隔离浏览器活体无 4xx/5xx 与 0 console/pageerror。
