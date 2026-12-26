# 目标 #940 验收文档：#925 错题小怪兽首答误标修复、迷宫自然语言题干与 4~5 岁适龄探险

## 1. 验收范围
1. **P1-2**：当天未建探险（或已有未完成 `warmup` 槽 0）前普通答题产生错题（`score=50 >= 40, wrong_count=2, is_wrong_review=False`），首页槽 0「错题小怪兽」不得当场标为 `completed=true`，`wrong_review_queue.next_review_day` 保持当日且 `variant_seed=1`；仅在玩家真正进入并完成变式巩固关（`is_wrong_review=True`）或普通模式零错高分攻克历史错题后才标完成。
2. **P2-2**：`w03-coding-maze` 题干在 `curriculum/age-4-5.yaml`、`courses/age-4-5/course-pack.json` 与浏览器渲染中均显示 4~5 岁幼儿友好的自然语言/图标描述（`绕开大石头，先摘到小星星，再走到小红旗！`），不再暴露 `R` / `*` / `G` 内部字符，且全仓所有 `block_maze` 关卡无内部符号泄露。
3. **P2-5②**：`age-4-5` 新档（含默认新档、`difficulty=easy/normal`、显式 `pack_id=age-4-5`）每日探险初始生成及多次单槽换一换严格匹配 4~5 岁适龄池，0 次跨龄抽到小学二年级两步竖式或 `sample` 测试包；高年级/进阶档案仍可平滑获得对应学段推荐。

## 2. 自动化与实测校验项
- 后端专项测试：`pytest backend/tests/test_goal940_daily_quest_and_maze_fixes.py backend/tests/test_goal925_daily_quest_wrong_review.py backend/tests/test_goal930_block_maze_visibility_contract.py backend/tests/test_curriculum_pipeline.py -v` 全绿。
- 变异验证：分别临时回退 P1-2、P2-2、P2-5② 修复逻辑，验证对应回归测试均确实变红。
- 本地真实后端 + Playwright 双视口（桌面 `1280×800` 与手机 `390×844`）：
  - 验证首答错回到首页显示「2 题待变身」且槽 0 为未完成「错题小怪兽」（0/3 关），随后真实点进槽 0 变式关通关后才变为 `1/3 关`；
  - 验证 `w03-coding-maze` 题干清晰显示自然语言与图标，无 `R`/`*`/`G`，且左右转/前进积木可读可通关；
  - 验证新档首页槽 0 热身关为 4~5 岁启蒙课，无二年级竖式。
- 安全验证：跨 owner 越权访问（403/404）、非法/注入 `pack_id`（404/422 无堆栈）、AI `demo` 与伪造 `quest_slot/is_wrong_review` 不得误标完成。
- 线上零污染红线：PR 经独立验收通过前不合入、不部署；上线后核验 `https://kids-island.tonglu.ai/` 私有门禁与属主正式档案 `id=1` 完好。
