# 启蒙岛算术动画小游戏扩展验收标准（目标 #686）

## 1. 验收范围
- 模板源码与产物：`templates_src/count_bond.src.html` → `templates/count_bond.html`（零外链自包含，`python tools/build_templates.py --check` 通过）。
- 参数规范：`templates/schemas/count_bond.json`（Draft 2020-12，`additionalProperties: false`）与 `templates/schemas/examples/count_bond.json`。
- 模块化课程加载与关卡数据：`backend/app/courses.py`、`backend/app/main.py`、`courses/island/weeks/arithmetic.json`（6 阶 28 关）。
- 自动化测试：`backend/tests/`、`frontend_tests/test_stage2_e2e.py`、`frontend_tests/test_stage3_templates.py`、`frontend_tests/test_arithmetic_games.py`。

## 2. 核心验收项
1. **向后兼容**：既有 `count` 与 `bond` 题型、原有样例和 `island-tpl-count-bond` 课程通关、记分、`stage.act` 全部无回归。
2. **四则运算动画完整性**：
   - 加法（`add`）：两组实物飞入、点击逐个亮起报数、合并动画、20 以内凑十法「凑成 10」框演示；
   - 减法（`sub`）：总数展示、拿走/飞走/划掉动画、点击数剩余、20 以内退位十框演示；
   - 乘法（`mul`）：等量盘子分组与阵列排布、点击按组点亮跳数累加、自动按组演示；
   - 除法（`div`）：轮流平均分装进多个篮子动画、点击数篮内实物、重播平分动画；
   - 答错温和引导：四种运算答错均上报 `stage.wrong`，轻晃+柔音+自动触发对应分步演示动画，不弹窗。
3. **28 关数据与主舞台联调**：
   - 28 关全部通过 JSON Schema 严格校验；非法参数被拒绝；
   - `/courses/island/weeks/arithmetic.json` 静态直访返回 404（不泄露答案配置）；
   - 在主舞台选课抽屉中可见全部 6 阶 28 关，无 AI 状态下可依次选关、作答、记分、攒星与记录错题。
4. **iPad 双屏视觉与布局验收（启蒙岛本地真实 uvicorn + SQLite + Playwright）**：
   - iPad 横屏（1024×768）与竖屏（768×1024）下加/减/乘/除代表关卡及选课目录均满足 `100dvh` 零滚动、无元素溢出遮挡、中文字体清晰、触控按钮热区 ≥ 56px；
   - 产出脱敏截图附入交付报告。
5. **反向 / 变异验证**：
   - 改坏关键计算/判定逻辑或传入非法 Schema 参数时，对应测试稳定变红。
6. **发布与边界**：
   - PR 合入 `acmol/kids-island` `master`，CI（`backend-tests`、`frontend-tests`）全绿且 clean；
   - 不借用同路 `test.simishu.ai`，不覆盖或重启线上正式站 `kids-island.tonglu.ai`。

## 3. 未验证项说明
- **真机 iPad Safari 触控手感与系统原生 TTS 语音播报**：受容器无实体 iPad 硬件限制，无法在真机验证，由 Chromium 1024×768 / 768×1024 视口实测 + `SpeechSynthesis` 调用记录替代，真机手感留待属主在正式部署后体验确认。
