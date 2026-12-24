# 积木编程 Level 1B 升级验收基准（`block_maze`，目标 #852）

1. **构建、Schema、大纲与发布守卫全绿**：`python3 tools/build_templates.py --check`、`python3 tools/check_knowledge_coverage.py`、`python3 tools/validate_master_syllabus.py --json`、`python3 tools/verify_site_release.py`（含 `build_site_zip.py`）全部通过；编程与计算思维知识点实关覆盖率达到 `15/15 (100.0%)`，全站 `811/811` 课 100% 含合法 Meta，173 KP 零破坏。
2. **确定性解释器、专项单测与反向变异全绿**：`backend/tests/test_block_maze_level1b.py`、`backend/tests/test_block_maze_pack.py` 与全量 `backend/tests` 全部通过，覆盖条件分支/变量画笔/列表遍历/自定义函数/找虫调试/防死循环与防无限递归正负用例、既有 K–G2 37 关零回归、`system_prompt <= 4000` 三处一致守卫及安全检查；提供至少 1 项真实代码级反向变异验证（原始 FAILED 与还原 PASS 输出）。
3. **Playwright 双视口真实浏览器 E2E 与旧版回归**：无头 Chromium 在 `1024×768` 横屏与 `390×844` 手机竖屏下完整跑通 4 大 Level 1B 新能力与既有 K–G2 `block_maze` 回归，验证 `#713` 通关回调、`#714` 记星落库、`#821`/`#837`/`#847` 音频仲裁兼容、`#737` 按需懒加载、XSS/路径穿越/原始 JSON 404 安全验证，0 console error / 0 pageerror / 0 5xx / 零溢出，附多张脱敏真实截图。
4. **PR 门禁**：走独立 PR（`acmol/kids-island`），全部云端 CI（`backend-tests`、`frontend-tests` 4 分片 + `e2e-summary`、`image`）全绿且 `mergeable_state=clean`；严禁自行合并未独立验收的 PR 或提前发布正式站。
