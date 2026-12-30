# 目标 #1065 验收说明：`science_lab` 与同类两步式模板问答紧邻布局

## 验收要点
1. **三视口问答紧邻同框**：在 `1024×768`、`390×844`、`352×626` 三视口下打开 `science_lab`（`body-g3-life-02`、`phys-g4-circuit-01`、`astro-g3-moon-01`）及 4 个同类两步式模板（`data_chart_lab`、`geometry_sandbox`、`math_lab_g35`、`word_problem_atelier`）：
   - 问题元素与答案选项位于同一视觉问答卡片容器内（`phys-qa-card` / `*-answer-box`）；
   - 中间不再被实验圆盘/大白板舞台隔断（`stageBetweenPromptAndQuiz == false` / `arenaBetween == false`）；
   - 问题底边到答题区顶边距离显著缩短（`science_lab` ≤ 28px，同类模板到选项 ≤ 72px）。
2. **既有体验与安全基线零回归**：
   - `tools/build_templates.py --check` 通过；
   - `#960`（SVG 清晰高度、题干 ≥ 14px、选项 ≥ 13px）、`#1037`（`.phys-body` 可滚、`.phys-panel` ≥ 150px、`.phys-stage` 零纵裁）、`#1061`（核心按钮 ≥ 44px、零溢出、零遮挡底栏字幕轨）全绿；
   - 问答卡内注入 XSS 载荷按纯文本安全转义，零脚本执行、零注入标签。
3. **正式站上线核验**：
   - 合并至 `acmol/kids-island` `master` 且 CI 全绿后发布至 `https://kids-island.tonglu.ai/`；
   - 通过 `tools/verify_site_release.py`（私有 302、4 项权限、麦克风策略）、`/data/kids.db` 17 表零污染对比、`#865` 语音探针与三视口线上改前/改后实拍对比。
