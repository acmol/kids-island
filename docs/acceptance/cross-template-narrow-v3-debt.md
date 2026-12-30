# 全仓跨模板 352×626 窄屏存量隐患治理验收文档（目标 #1037）

## 1. 验收范围（5 组模板 / 11 条三期棘轮债务）
1. `templates_src/english_reader.src.html`（3 条）：`.er-body` 可纵向滚动、`.er-book-title` 不单行截断且窄屏不隐藏、`352×626` 下 `er-g4-05` `.er-sentences` 高度充裕完整可读；
2. `templates_src/speak_quest.src.html`（1 条）：`.magic-card` 可纵向滚动容错且 `speak-word-03` 消除 `31px` 静默纵裁；
3. `templates_src/kit.css`（2 条）：全局 `.badge` 与 `.hint` 解除单行 `nowrap+overflow:hidden+ellipsis` 截断，长提示安全换行且不导致全仓模板按钮与 `.dock` 压盖；
4. `templates_src/science_lab.src.html`（1 条）：`.phys-body` 可纵向滚动且 `352×626` 下 `phys-g5-lever-01` `.phys-panel` 可视区显著扩大，同时不回归 `#960` 在 `390×844`/`768×1024`/`1280×800` 的 `.phys-svg` 高度下限；
5. `templates_src/hanzi_magic.src.html` & `templates_src/english_phonics_lab.src.html`（4 条）：`.hm-guide-text` 不截断，窄屏下 `.wd-dock .hm-bag-lbl`、`.ep-head`、`.tr-clue-sub` 均保持可见。

## 2. 自动化验收条目
1. **静态/契约测试**：
   - `backend/tests/test_goal1037_cross_template_narrow_v3_contract.py` 全部通过；
   - `python tools/build_templates.py --check` 确认 23 个编译产物与源码 100% 一致；
   - `python tools/check_experience_quality_v3_guardrails.py --strict-no-debt` 全仓 26 模板 `blocking=0, tracked_debt=0, retired_debt=0`（`tools/experience_quality_v3_baseline.json` 全部 4 条规则均已清零为空数组，`.github/workflows/backend-tests.yml` 已锁死 `--strict-no-debt`）；
   - 全仓既有 7 项静态守卫（`experience_quality` v1/v2、`voice_wakeup` v1/v3/v4/v5/v6）全部通过。
2. **双窄屏真浏览器回归 E2E（`352×626` & `390×844`）**：
   - `frontend_tests/test_goal1037_cross_template_narrow_352_e2e.py` 全绿（含 5 组模板几何断言、在线 DOM 反向变异击杀、XSS 纯文本安全校验）；
   - 既有关键回归套 `test_goal864`、`test_goal924`、`test_goal960`、`test_english_reader_e2e`、`test_hanzi_magic_e2e`、`test_english_phonics_e2e`、`test_goal1034` 全绿；
   - 352×626 改前/改后脱敏对比截图齐全。
3. **云端 CI 与正式站发布复核**：
   - GitHub Actions 全量 CI（`backend-tests`、`frontend-tests` 4 分片 + `e2e-summary`、`image`）全绿且 `mergeable_state=clean`；
   - 独立验收通过合并 `master` 后，按属主 2026-12-19 授权发布更新至正式永久站 `https://kids-island.tonglu.ai/`（`site_id: c6a10e8f-ff03-465b-94ca-3adf9a3e682a`，保持私有访问与 `KIDS_DB=/data/kids.db` 持久化不变），并核验线上 `/healthz` 与私有门禁完好。
