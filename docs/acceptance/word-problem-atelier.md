# 验收标准：数学逻辑思维游乐场（#802 / #790 G-P1-03）

1. **模板构建、Schema、数学确定性验算器与覆盖度全绿**：`python3 tools/build_templates.py --check`、`python3 tools/check_knowledge_coverage.py`、`python3 tools/validate_master_syllabus.py --json` 全部通过；全站 699 关（保留既有 675 关 + 新增 24 关）100% 含合法 Meta，知识图谱 173 KP 零破坏。
2. **6 种绘本物理建模教具与 K 大班–G5 关卡包**：`word_problem_atelier` 模板与 Week 81–86（24 关 / 72 轮）完整覆盖排队小队列、天平等量代换、动态线段图、鸡兔抬脚动画、双车相遇追及时间轴、植树间隔模型，每题先动手物理操作再解锁答题，覆盖 `G-P1-03` 全部 6 个 `math_logic` 目标模块。
3. **导航路由与 `system_prompt <= 4000` 守卫**：`director.py`、`main.py` 精准导航至 `word_problem_atelier` 且不破坏既有模板；`tonglu.py` 与 `site.json` 三处 `system_prompt` 严格一致、纳入 `word_problem_atelier` 引导且均 `<= 4000` 字符。
4. **单测、确定性验算器正/负向与真实代码级反向变异**：新增专项单测与全量后端 `pytest` 全部通过；具备 6 种建模验算器正向/负向用例与至少 1 项真实代码级反向变异（破坏验算逻辑使单测真实变红，附原始 FAILED 输出，还原后全绿）；验证原始 JSON 404、路径穿越 404、XSS 零执行。
5. **Playwright 双视口真实 E2E 与云端 CI**：在 1024×768（iPad 横屏）与 390×844（手机窄屏）跑通全部 6 种物理建模教具真实动手交互、通关回调与记星、首页按需懒加载、语音静音门控、0 console error / 0 pageerror / 0 5xx、零错位溢出，产出脱敏截图；PR 全部 4 项云端 CI 全绿且 `mergeable_state=clean`。
