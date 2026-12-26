# 目标 #924 验收手册：启蒙岛体验质量防复发护栏

## 1. 验收范围与测试环境口径
- **交付物**：
  1. 深度复盘文档：`docs/postmortems/experience-quality-guardrails.md`（配套 `docs/history/goal-924-experience-quality-guardrails/design.md`）
  2. 静态/结构守卫与基线债表：`tools/check_experience_quality_guardrails.py`、`tools/experience_quality_baseline.json`
  3. 后端单测与全规则反向变异击杀：`backend/tests/test_goal924_experience_quality_guardrails.py`
  4. 手机 `390×844` 运行时防溢出/零裁切 E2E 与 DOM 变异击杀：`frontend_tests/test_goal924_mobile_viewport_guard_e2e.py`
  5. CI 门禁接入：`.github/workflows/backend-tests.yml`
- **【测试环境豁免】**：本目标仅产出复盘文档、静态/结构体验守卫脚本与自动化测试，零业务运行时代码改动、零数据库变更、零正式站发版；本地已通过真实 FastAPI + 临时 SQLite + 无头 Chromium 验证全套单测、反向变异与 390×844 浏览器巡检，适用【测试环境豁免】（且严禁借用同路 `test.simishu.ai` 或调用 `acquire_test_env`）。

## 2. 可重复执行的验收命令
1. **默认基线不扩张模式（预期 exit 0）**：
   ```bash
   python tools/check_experience_quality_guardrails.py
   python tools/check_experience_quality_guardrails.py --json
   ```
2. **严格零债务模式（`#922` 合入前预期 exit 1 并列出全部在途 `#922` 债务；`#922` 合入修复并清零后预期 exit 0）**：
   ```bash
   python tools/check_experience_quality_guardrails.py --strict-no-debt
   ```
3. **后端单测与全规则反向变异击杀（预期全部 PASS）**：
   ```bash
   python -m pytest backend/tests/test_goal924_experience_quality_guardrails.py -v
   ```
4. **手机 `390×844` 视口防溢出/零裁切 E2E 与 DOM 变异击杀（预期全部 PASS）**：
   ```bash
   python -m pytest frontend_tests/test_goal924_mobile_viewport_guard_e2e.py -v
   ```
5. **并发避让校验**：
   ```bash
   git diff --name-only origin/master...HEAD
   ```
   确认与 PR `#63`（`#917`）及 `#922` 业务文件（`courses/*`、`templates_src/*`、`templates/*`、`frontend/*`、`backend/app/*`）零交集。

## 3. `#922` 合入后收口锁死零债务指南
待 `#922` 合入 `master` 后：
1. 运行 `python tools/check_experience_quality_guardrails.py`，确认 `RETIRED DEBT` 列出已清零条目；
2. 将 `tools/experience_quality_baseline.json` 中已清零的条目移除（若全部归零则各规则数组为空 `[]`），并将 `.github/workflows/backend-tests.yml` 中调用改为 `python tools/check_experience_quality_guardrails.py --strict-no-debt`。
