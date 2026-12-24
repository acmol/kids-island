# 启蒙岛生命、地球宇宙与工程迭代实验室验收清单（目标 #857 / #790 G-P2-03）

1. **模板构建、Schema、科学确定性验算器、覆盖率与全量后端单测**：
   - `python3 tools/build_templates.py --check` 零差异；
   - `python3 tools/check_knowledge_coverage.py` 自然科学 23/23 (100.0%)、全站权威 KP 173/173 (100.0%)；
   - `python3 tools/validate_master_syllabus.py --json`、`python3 tools/build_site_zip.py` + `python3 tools/verify_site_release.py`、`python3 tools/e2e_shards.py --verify --total 4` 全部通过；
   - `backend/tests/test_life_earth_eng_lab.py`、既有 `backend/tests/test_physics_circuit_lab.py`、`backend/tests/test_goal700_science_and_ai_theater.py` 与全量后端 `pytest` 全部通过；
   - 真实代码级反向变异验证（改坏确定性验算器核心公式/规则使专项单测真实变红，附原始 FAILED 输出，还原后全绿）。
2. **Playwright 无头 Chromium 双视口 E2E 实测与脱敏截图**：
   - iPad 横屏（1024×768）与手机竖屏（390×844）完整跑通全部 4 大新实验台（植物生长与食物网、人体系统与生命周期、月相三球仪与岩石水循环、桁架桥/净水塔/保温杯工程原型迭代）及既有 K–G2 & `#853` 物理电路回归；
   - 验证 `#713` 通关回调、`#714` 记星、`#737` 按需懒加载、`#821`/`#837`/`#847` 单一音频仲裁兼容、0 console error / 0 pageerror / 0 5xx、双视口零溢出；
   - 安全验证：XSS 载荷转义渲染无脚本执行、`/courses/island/weeks/life_earth_eng_lab.json` 与路径穿越返回 HTTP 404、`site.json` 4 项权限与 4 项 `platform_scopes` 零删改。
3. **PR 门禁与上线**：
   - 独立 PR（`acmol/kids-island`）全部云端 CI 全绿且 `mergeable_state=clean`，**不自行合并未验收 PR、不提前发布正式站**；发布自足中文交付报告并推进至「验收」。
