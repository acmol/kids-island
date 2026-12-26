# 目标 #922 验收文档：启蒙岛 #918 深审 6 项现网真实体验 Bug 修复

## 1. 验收范围与测试环境
- **项目测试环境**：小小AI启蒙岛自有本地真实 FastAPI + SQLite + 无头 Chromium/Playwright 双视口（iPad 横屏 `1024×768` + 手机竖屏 `390×844`）实测环境（严禁借用同路 `test.simishu.ai` 或调用 `acquire_test_env`）。待独立验收通过并合入 `master` 后，按属主 2026-12-19 授权发布至启蒙岛永久站 `https://kids-island.tonglu.ai/`。
- **前置门禁**：
  - `python tools/build_templates.py --check` 通过；
  - `python tools/e2e_shards.py --verify --total 4` 通过；
  - `python tools/build_site_zip.py` + `python tools/verify_site_release.py` 通过；
  - 云端 CI 6/6 全绿（`pytest` + `e2e (shard 1..4/4)` + `e2e-summary`）；
  - 与并行 PR #63（目标 #917）保持 `mergeable_state=clean` 零冲突。

## 2. 逐项验收用例（先红后绿）
1. **BUG-01**：打开 `island-count`（数一数恐龙蛋），底部字幕与题干均不含答案数字 `"5"`；5 颗恐龙蛋正常展示且点选 `5` 正常通关；4 个 C 级模板均完好保留。
2. **BUG-02**：打开 `age-4-5` 包 `w01-coding-maze` 第 1 关（仅允许 `forward` 积木），底部提示栏与父窗口字幕不含“重复”二字；含 `repeat` 的高阶关卡仍保留重复积木三星提示。
3. **BUG-03**：手机竖屏 `390×844` 打开分年级识字大纲幼儿园第 1 关（8 字 `日 月 山 水 火 木 石 土`），8 个字槽全部在字袋和视口内 100% 完整可见，无横向溢出、无重叠。
4. **BUG-04**：打开英语包 `en-k34-rhyme-animals`（K 小班），整页无国际音标 IPA（`/[^/\s]{2,}/`），按钮文案为「慢速跟读」「欢快儿歌节奏」，无“字母精灵”错位文案；K 中班 `en-k45-alpha-ag` 同样不展示国际音标。
5. **BUG-05**：打开 `lm-shapes3d-01`（立体图形工坊），点击 `shape-card-cube` 仅在木斜坡与堆叠台执行实验，卡片不带 `.picked` 选中态；通过独立按钮 `shape-pick-toggle` 勾选圆柱与球体并提交可顺利进入第 2 回合；双视口（iPad + 手机 `390×844`）零溢出。
6. **BUG-06**：iPad 与手机竖屏首页加载后，波波欢迎语引导推荐冒险卡与选课；打开选课抽屉后 `.pack-switcher` 中激活标签完整可见且无左边界半截裁切标签。

## 3. 自动化测试入口
- 后端静态守卫：`python -m pytest backend/tests/test_goal922_six_playability_bugs.py -v`
- 双视口 E2E 回归：`python -m pytest frontend_tests/test_goal922_six_playability_bugs_e2e.py -v`
- 关联回归：`python -m pytest frontend_tests/test_life_math_studio_e2e.py frontend_tests/test_english_phonics_e2e.py frontend_tests/test_hanzi_grades_e2e.py frontend_tests/test_goal864_playability_audit_e2e.py -v`
