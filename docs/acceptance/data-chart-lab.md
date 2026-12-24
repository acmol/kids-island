# 统计图、概率转盘与组合博弈工坊验收基准（`data_chart_lab`，目标 #854）

1. **构建与校验零错误**：`python3 tools/build_templates.py --check`、`python3 tools/check_knowledge_coverage.py`、`python3 tools/validate_master_syllabus.py --json`、`python3 tools/verify_site_release.py` 全部通过；数学知识点实关覆盖率达到 **`50/50 (100.0%)`**，全站 `831/831` 关 100% 含合法 Meta，173 KP 零破坏，周号段 `109–112` 与现有及并行关卡无冲突。
2. **确定性验算器与后端单测全绿**：`backend/tests/test_data_chart_lab.py` 及全量 `backend/tests` 全部通过，覆盖 4 种教具 13 个子模式正反向用例、天平三分法 `3^k >= N` 边界（含 `N=3,8,9,10,27,28,81`）、容斥恒等式与负人数拦截、`system_prompt <= 4000` 三处一致守卫、路由无冲突及反向变异测试；另附真实代码级反向变异测试原始 FAILED 与还原 PASS 输出。
3. **Playwright 双视口真实浏览器 E2E**：无头 Chromium 在 `1024×768` 横屏与 `390×844` 竖屏下完整跑通全部 4 大教具交互、解锁答题、通关回调（`#713`）、记星落库（`#714`）、`AudioArbiter` 音频仲裁兼容（`#821`/`#837`/`#847`）、单关按需懒加载（`#737`）、XSS 零执行与原始 JSON 404 防护，0 console error / 0 pageerror / 0 5xx / 零溢出，附多张脱敏真实截图。
4. **PR 门禁与上线**：独立 PR 全部云端 CI 全绿且 `mergeable_state=clean`，**不自行合并未独立验收的 PR、不提前上线正式站**；待独立验收通过后再按授权合入 `master` 并发布至 `https://kids-island.tonglu.ai/`。
