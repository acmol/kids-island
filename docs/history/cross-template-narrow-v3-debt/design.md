# 全仓跨模板 352×626 窄屏存量隐患治理设计文档（目标 #1037）

## 1. 背景与根因
目标 #1036 对「小小AI启蒙岛」全仓 26 个模板在 `352×626`（真实手机/App 内嵌 WebView，扣除壳页后 iframe 约 `330×478`）与 `390×844` 双窄屏下执行系统体检，识别出除 `#1034`（`block_maze`，已由 PR #104 修复合入）之外的 5 组跨模板共 11 条三期棘轮存量债务：

1. **高危 `templates_src/english_reader.src.html`（3 条）**：
   - `.er-body{overflow:hidden}` + 窄屏 `.er-head` 折行与 `.er-svg-stage`（132px）挤压，导致 `er-g4-05` 阅读区 `.er-sentences` 仅剩 `clientH=29px`（vs `scrollH=120px`），英文句子与朗读按钮被腰斩；
   - `.er-book-title` 基础样式写死 `max-width:34vw;white-space:nowrap;overflow:hidden;text-overflow:ellipsis`，且 `@media (max-width:719px)` 对其设 `display:none` 隐藏书名。
2. **高危 `templates_src/speak_quest.src.html`（1 条）**：
   - `.magic-card{overflow:hidden}` 叠加子装饰 `.magic-halo{inset:-20%}`，在 `352×626` 下将 `speak-word-03` 魔法卡的 `scrollWidth`/`scrollHeight` 撑大至 `185px`（vs `154px`），触发 `31px` 静默纵裁且不可滚动容错。
3. **全局波及 `templates_src/kit.css`（2 条）**：
   - `.badge`（L24）与 `.hint`（L62）写死单行 `white-space:nowrap;overflow:hidden;text-overflow:ellipsis`，在 `352×626` 下波及 15/25 场景 `#hint` 静默截断 `14~220px`（如 `word_problem_atelier` 220px、`ai_theater` 187px、`science_lab` 67px、`idiom_vocab_arena` 61px）以及长公式 `.badge`（`phys-g5-lever-01` 截断 `20px`）。
4. **中危 `templates_src/science_lab.src.html`（1 条）**：
   - `.phys-body{overflow:hidden}` 叠加 `@media (max-width:440px)` 固定行高配比 `minmax(188px,1.08fr)`，在 `352×626` 下将 `phys-g5-lever-01` 的 `.phys-panel` 压至 `clientH=112px`（vs `scrollH=316px`）。
5. **中危窄屏 `@media` 隐藏文字标签与截断（4 条）**：
   - `templates_src/hanzi_magic.src.html`：`.hm-guide-text` 设 `overflow:hidden;text-overflow:ellipsis`，`@media (max-width:480px)` 隐藏 `.wd-dock .hm-bag-lbl`；
   - `templates_src/english_phonics_lab.src.html`：`@media (max-width:480px)` 隐藏 `.ep-head` 与 `.tr-clue-sub`。

## 2. 核心修复方案
1. **`templates_src/kit.css`**：
   - `.badge` 与 `.hint` 统一改为 `white-space:normal;overflow-wrap:anywhere;word-break:break-word` 并移除 `overflow:hidden;text-overflow:ellipsis;white-space:nowrap`；
   - 窄屏 `@media (max-width:520px)` 紧凑调整 `.badge`/`.dock`/`.bobo`/`.hint` 尺寸与 `max-width:calc(100% - 28px)`，兼顾多行完整展示与全仓模板零 `.dock` 压盖。
2. **`templates_src/english_reader.src.html`**：
   - `.er-body` 改为 `overflow-y:auto;overflow-x:hidden`；`.er-book-title` 移除单行截断及 `max-width:34vw`；
   - `@media (max-width:719px)` 移除 `.er-book-title{display:none}`，改为紧凑顶部排布并调整 `.er-read-grid` 为 `grid-template-rows:auto auto`、`.er-svg-stage` 紧凑高度 `76~102px`、`.er-sentences` `min-height:112px;overflow-y:visible`，消除嵌套双滚动陷阱，使首句英文、朗读按钮与中文译文 100% 完整可见。
3. **`templates_src/speak_quest.src.html`**：
   - `.magic-card` 改为 `overflow-y:auto;overflow-x:hidden`；
   - `.magic-halo` 由 `inset:-20%` 收敛为 `inset:0;border-radius:inherit`（配合 `filter:brightness(1.12)` 替代 `scale(1.25)`），消除伪滚动盒膨胀，使 `speak-word-03` 达到 `clipX=0` / `clipY=0`。
4. **`templates_src/science_lab.src.html`**：
   - `.phys-body` 改为 `overflow-y:auto;overflow-x:hidden`；
   - 保留 `390×844` 原有高度占比（严格兼容 `#960` `.phys-svg >= 180px` 契约），新增 `@media (max-width:440px) and (max-height:560px)` 面向 `352×626` 矮窄屏改为单容器自然纵向排布（`.phys-body{grid-template-rows:auto auto}`、`.phys-svg{height:108px}`、`.phys-panel{overflow:visible}`），使杠杆图、提示条与 `L2`/`F2` 控制区同屏清晰完整且顺畅滚达结论题。
5. **`templates_src/hanzi_magic.src.html` 与 `templates_src/english_phonics_lab.src.html`**：
   - `.hm-guide-text` 移除 `overflow:hidden;text-overflow:ellipsis`，改为安全换行；
   - 移除窄屏 `@media (max-width:480px)` 中 `.wd-dock .hm-bag-lbl`、`.ep-head`、`.tr-clue-sub` 的 `display:none`，改为紧凑字号与换行排布，使操作标签、关卡标题与拼读线索在 `352×626` 与 `390×844` 下 100% 可见。
6. **编译同步与三期零债务锁死**：
   - 执行 `python tools/build_templates.py` 同步全仓 23 个 `templates/*.html` 编译产物；
   - 新增后端静态契约测试 `backend/tests/test_goal1037_cross_template_narrow_v3_contract.py` 与双窄屏回归 E2E `frontend_tests/test_goal1037_cross_template_narrow_352_e2e.py`；
   - 已对齐合入 `#1036`（PR #103）后的最新 `master`，清零 `tools/experience_quality_v3_baseline.json` 中全部 20 条存量债务（`#1037` 11 条 + `#1034` 9 条），并将 `.github/workflows/backend-tests.yml` 切换为 `python tools/check_experience_quality_v3_guardrails.py --strict-no-debt` 锁死 E11~E14 零债务。
