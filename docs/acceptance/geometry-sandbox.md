# 几何空间沙盒验收基准（`geometry_sandbox`，目标 #846）

1. **构建与校验零错误**：`python3 tools/build_templates.py --check`、`python3 tools/check_knowledge_coverage.py`、`python3 tools/validate_master_syllabus.py --json`、`python3 tools/verify_site_release.py` 全部通过；数学知识点实关覆盖率达到 `49/50 (98.0%)`，全站 `754/754` 关 100% 含合法 Meta，173 KP 零破坏。
2. **确定性验算器与后端单测全绿**：`backend/tests/test_geometry_sandbox.py` 及全量 `backend/tests` 全部通过，覆盖 4 种教具正反向用例、35 六连块穷举识别 11 种合法展开图、`system_prompt <= 4000` 守卫、路由无冲突及 8 种反向变异拦截；另附真实代码级反向变异测试原始 FAILED 与还原 PASS 输出。
3. **Playwright 双视口真实浏览器 E2E**：无头 Chromium 在 `1024×768` 横屏与 `390×844` 竖屏下跑通 4 大几何教具完整动手交互、解锁答题、通关回调（`#713`）、记星落库（`#714`）、`AudioArbiter` 音频仲裁兼容（`#821`/`#837`）、单关按需懒加载（`#737`）、XSS 零执行，0 console error / 0 pageerror / 0 5xx / 零溢出，附多张脱敏真实截图。
4. **PR 门禁与正式站上线守卫**：独立 PR CI 全绿且 `mergeable_state=clean`，独立验收通过后按授权合并、删源分支 404 核验、发布 `https://kids-island.tonglu.ai/`，上线前后均通过 `tools/verify_site_release.py`（zip + 线上 4 项权限 & `Permissions-Policy: microphone=(self)`）与正式站只读冒烟，不破坏 `/data/kids.db`。
