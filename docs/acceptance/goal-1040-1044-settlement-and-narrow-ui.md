# 验收标准：目标 #1040 + #1044（通关字幕修正、窄屏关麦防遮挡与结算保分升级）

## 自动化验证矩阵
1. **后端单测与安全边界**：`backend/tests/test_goal1040_1044_settlement_and_pure_style.py` + 全量 `pytest` 通过（覆盖示范局/未保分局/被拒局字幕不误报、纯样式白名单与 12 类绕过拦截、二次非纯样式撤销、6 类保分被拒结构化原因、跨账号 404 隔离）。
2. **Playwright 多视口真浏览器 E2E**：
   - `frontend_tests/test_goal1040_1044_settlement_and_speak_quest_e2e.py`（`352×626`、`390×844`、`1024×768`，含脱敏截图、XSS 验证）；
   - `frontend_tests/test_goal1037_cross_template_narrow_352_e2e.py`（新增非按钮块级元素 `dockOverlapBlocks` 重叠守卫与反向变异击杀）；
   - `frontend_tests/test_goal1035_taint_keep_score_e2e.py`（对齐新童语与保分链路）。
3. **静态与构建门禁**：`build_templates.py --check`、`build_frontend.py --check`、`verify_site_release.py` 及 8 套 guardrail（含 `v3 --strict-no-debt`、`v5` 零告警、`v6` AST 覆盖与 V25 等待治理）100% 通过。
4. **正式站上线与隔离活体复核**：PR 合入 `master` 且 CI 全绿后更新永久私有站 `https://kids-island.tonglu.ai/`，通过 `tools/probe_session_guard.py` 隔离临时档完成线上活体复核并清理，确保 `/data/kids.db` 零污染。
