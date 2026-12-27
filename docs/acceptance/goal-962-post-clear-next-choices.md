# 目标 #962 验收文档：通关后通用「3 选 1 选关」面板（本游戏下一更高难度关 + 2 个推荐游戏）

## 1. 验收范围与用户原话对齐
- **用户原话（最高权威）**：
  1. 「这个我其实有点奇怪，这个通关之后为什么没有选择下一个游戏的这个按钮呢？理论上通完关之后，它至少能让我选，在几个游戏里面选一个游戏吧。」
  2. 「首先是首先是应该是当前游戏的下一个下一个关，更高难度的关卡。然后以及其他的另外两个，如果我不想玩了，我可以选择另外两个。你推荐的。」
  3. 「你把这个逻辑给，讲给主控吧，让他去修改一下。」
- **覆盖范围**：任意进入路径（选课目录、今日三关、语音导航、直链）与任意课程模板通过后，稳定展示统一「3 选 1」选关面板（选项 1 = 本游戏下一更高难度关 / 顶关优雅兜底同领域进阶关；选项 2 & 3 = 另 2 个不同游戏推荐，优先联动未完成今日三关槽位并严格去重）。

## 2. 自动化与实测校验命令
1. **后端单测与安全校验**：
   ```bash
   python -m pytest backend/tests/test_goal962_post_clear_next_choices.py backend/tests/test_goal925_daily_quest_wrong_review.py backend/tests/test_goal940_daily_quest_and_maze_fixes.py -v
   ```
2. **Playwright 双视口真实浏览器闭环实测（桌面 1280×800 & 手机 390×844）**：
   ```bash
   python -m pytest frontend_tests/test_goal962_post_clear_next_choices_e2e.py -v
   ```
3. **既有回归与质量防线（#924 / #925 / #944 / #949 / #950 / #953 / 首屏 160 KB）**：
   ```bash
   python tools/check_experience_quality_guardrails.py
   python tools/check_voice_wakeup_guardrails.py --strict-no-debt
   python tools/check_voice_wakeup_v3_guardrails.py
   python tools/check_voice_wakeup_v4_guardrails.py
   python tools/e2e_shards.py --verify --total 4
   python tools/build_templates.py --check
   python -m pytest frontend_tests/test_lazy_loading_1mbps_e2e.py frontend_tests/test_goal924_mobile_viewport_guard_e2e.py frontend_tests/test_goal925_daily_quest_e2e.py frontend_tests/test_goal950_agent_say_only_subtitle_e2e.py -v
   ```
4. **发布节奏红线**：PR 经独立验收通过前保持 `open`，不提前合并或部署正式站；严禁借用同路 `test.simishu.ai` 或 `acquire_test_env`。
