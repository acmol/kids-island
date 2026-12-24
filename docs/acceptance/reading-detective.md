# 验收标准：阅读策略小侦探（#845 / #790 G-P1-06）

1. **模板构建、Schema、确定性校验器与知识图谱覆盖全绿**：`python3 tools/build_templates.py --check`、`python3 tools/check_knowledge_coverage.py`、`python3 tools/validate_master_syllabus.py --json` 全部通过；全站 750 关（保留既有 726 关 + 新增 24 关）100% 含合法 Meta，知识图谱 173 KP 零破坏，语文学科 `literacy` 达到 42/42（100.0%）实关覆盖。
2. **4 大绘本阅读策略互动模式与 G3–G5 24 关原创包**：`reading_detective` 模板与 Week 101–104（24 关 / 48 篇 100% 原创短文）完整覆盖预测小侦探（G3）、提问批注本（G4）、速读追光灯（G5，含字/分+理解率双指标）与说明方法解剖台（G3–G5，支持拖放/点贴徽章与中心句锁定）。
3. **导航路由与 `system_prompt <= 4000` 守卫**：`director.py`、`main.py` 精准导航至 `reading_detective` 且不破坏既有模板；`tonglu.py` 与 `site.json` 三处 `system_prompt` 严格一致、纳入 `reading_detective` 引导且均 `<= 4000` 字符。
4. **单测、正向/负向确定性校验与真实代码级反向变异**：新增专项单测与全量后端 `pytest` 全部通过；包含 4 模式正向/负向用例与至少 1 项真实代码级反向变异（破坏索引/策略校验使单测真实变红，附原始 FAILED 输出，还原后全绿）；验证原始 JSON 404、路径穿越 404、XSS 零执行。
5. **Playwright 双视口真实 E2E、音频仲裁兼容与云端 CI**：在 1024×768（iPad 横屏）与 390×844（手机窄屏）跑通全部 4 种阅读策略模式真实交互、通关回调（`#713`）、记星（`#714`）、`#821`/`#837` 音频仲裁兼容、首页按需懒加载、0 console error / 0 pageerror / 0 5xx、零错位溢出，产出脱敏截图；PR 全部云端 CI 全绿且 `mergeable_state=clean`。
