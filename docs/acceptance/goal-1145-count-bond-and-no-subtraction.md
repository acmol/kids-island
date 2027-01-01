# 目标 #1145 验收基准：`count_bond` / `w05-math-bond` 缺陷修复与“不再主动出减法题”策略

1. **改前先红 & 改后全绿**：
   - `backend/tests/test_goal1145_count_bond_and_no_subtraction.py`（7 项全绿）
   - `frontend_tests/test_goal1145_count_bond_e2e.py`（1 项全绿，覆盖 `w05-math-bond` 3 题横竖屏真点击通关、超量算式 `1 + 4 = 5` 与进度提示、左盘禁用、篮子标签及通关 3 选 1 无减法）
   - 与 `#1144`（`test_goal1144_voice_no_auto_put.py`）及既有 `count_bond` / `daily_quest` / `post_clear` / `place_value_100` 测试 100% 兼容。
2. **用户原话逐条落实**：
   - 每日三关（新生成、换一换、错题复习、未完成旧槽自动替换）、通关 3 选 1 推荐、AI 默认查课与泛关键词导航均不再主动推出任何减法或反向求差凑数关；
   - `site.json` 与 `backend/app/tonglu.py` 三处系统提示词一致且 ≤3400 字，明令禁止主动出减法/反向凑数题；
   - 显式按 `lesson_id` 或明确点名减法仍可访问且遵循家长类别屏蔽 403 边界。
3. **CI 与线上直发验证**：
   - GitHub Actions `backend-tests`、`frontend-tests`（8 分片）与 `image` 全绿后合入 `master`；
   - 发布至 `https://kids-island.tonglu.ai/`（保持 `tier=private` 与 `KIDS_DB=/data/kids.db`），完成隔离会话线上 Playwright 实测与权限/响应头复核。
