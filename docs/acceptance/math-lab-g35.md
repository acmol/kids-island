# 验收标准：高阶计算与数论实验台（#809 / #790 G-P1-04）

1. **模板构建、Schema、数学确定性验算器与覆盖度全绿**：`python3 tools/build_templates.py --check`、`python3 tools/check_knowledge_coverage.py`、`python3 tools/validate_master_syllabus.py --json` 全部通过；全站 726 关（保留既有 699 关 + 新增 27 关）100% 含合法 Meta，知识图谱 173 KP 零破坏，`G-P1-04` 全部 4 个 `math_logic` 目标模块（G3–G5）100% 覆盖。
2. **5 合 1 绘本互动数学实验室与等式天平多路径求解**：`math_lab_g35` 模板与 Week 87–91（27 关 / 81 轮）完整实现分数切分通分器、小数点滑轨、乘法分配律矩形拼合、埃拉托斯特尼质数筛网（含 GCD/LCM）及等式代数天平；等式天平支持任意合法等式变换步骤实时反馈（如先减后除、先除后减、分步加减、双侧消 `x`）并拦截单边破坏与不可整除操作。
3. **导航路由与 `system_prompt <= 4000` 守卫**：`director.py`、`main.py` 精准路由至 `math_lab_g35` 且不破坏既有 `word_problem_atelier`/`life_math_studio`/`science_lab` 等路由；`tonglu.py` 与 `site.json` 三处 `system_prompt` 严格一致、纳入 `math_lab_g35` 引导且均 `<= 4000` 字符。
4. **单测、正负向校验与真实代码级反向变异**：新增专项单测与全量后端 `pytest` 全部通过；具备 5 种教具确定性验算器正向/负向用例、等式天平多路径合法变换测试与至少 1 项真实代码级反向变异（破坏验算逻辑使单测真实变红，附原始 FAILED 输出，还原后全绿）；验证原始 JSON 404、路径穿越 404、XSS 零执行。
5. **Playwright 双视口真实 E2E 与云端 CI**：在 1024×768（iPad 横屏）与 390×844（手机窄屏）跑通全部 5 种实验室教具真实动手交互（含等式天平多路径变换求解与单边失衡反馈）、通关回调与 SQLite 记星、首页按需懒加载、语音静音门控、0 console error / 0 pageerror / 0 5xx、零错位溢出，产出脱敏截图；PR 全部 4 项云端 CI 全绿且 `mergeable_state=clean`。
