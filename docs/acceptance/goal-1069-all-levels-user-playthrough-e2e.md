# 目标 #1069 验收文档：全关卡纯用户点击/拖拽自动化通关 E2E 回归体系

## 1. 用户原始诉求（最高权威）

> 「这样吧，你跟主控说一声，所有的关卡都要能够用 JS 来玩通，而且这个 JS 不能直接改页面元素，只能是按照普通用户这种点点点点。这种去通关。…… 所有的不需要一些其他输入的，能用点击玩完的这些关都需要有这样的测试。」
> （来源：2026-12-30 16:29 UTC，启蒙岛站点助手 Task #2100 转达属主实时通话验收要求）

## 2. 全量关卡覆盖矩阵（891 项 = 875 必测 + 16 豁免）

- **全量必测集合**：**875 课（932 子关）**，覆盖全部 5 个静态课程包 + 分年级识字大纲虚拟包（`hanzi-curriculum` 12 学段 412 单元），覆盖全部 **23 个非语音可玩模板**，零抽样：
  1. `test_goal1069_all_levels_block_maze.py`：23 课（80 子关，含基础迷宫 56 子关 + G3~G5 Level 1B 条件/变量/画笔/列表/函数/找虫 24 子关）
  2. `test_goal1069_all_levels_math_core.py`：72 课（`sample_tap`, `stage_count`, `pattern_strip`, `count_bond`, `life_math_studio`）
  3. `test_goal1069_all_levels_math_g35.py`：107 课（`geometry_sandbox`, `data_chart_lab`, `math_lab_g35`, `word_problem_atelier`）
  4. `test_goal1069_all_levels_science_ai.py`：79 课（`science_lab` 全 66 课含 15 启蒙+51 物理/生科/地学/工程，`ai_theater` 8 课，`classify_lab` 5 课）
  5. `test_goal1069_all_levels_chinese_lang.py`：133 课（`flash_card`, `hanzi_magic`, `pinyin_magic`, `poetry_garden`, `sentence_builder`, `idiom_vocab_arena`, `reading_detective`）
  6. `test_goal1069_all_levels_english.py`：49 课（`english_phonics_lab` 24 课，`english_reader` 25 课）
  7. `test_goal1069_all_levels_hanzi_grade_1.py`：116 单元（幼儿园 4~5 岁 / 5~6 岁 / 一上 / 一下）
  8. `test_goal1069_all_levels_hanzi_grade_2.py`：118 单元（二上 / 二下）
  9. `test_goal1069_all_levels_hanzi_grade_3.py`：96 单元（三上 / 三下 / 四上）
  10. `test_goal1069_all_levels_hanzi_grade_4.py`：82 单元（四下 / 五上 / 五下）
- **显式豁免白名单（16 项）**：
  - `speak_quest`（7 课）：真实麦克风语音开口跟读/自由口语评测，需要音频外部输入
  - `image`（3 项）、`video`（5 项）、`companion`（1 项）：纯展示/播放内容页，无交互通关机制

## 3. 零作弊与防漏测双守卫

- **防漏测守卫**：`backend/tests/test_goal1069_all_levels_coverage_guard.py::test_all_repository_lessons_100_percent_classified_and_covered` + 反向单测 `test_guard_fails_immediately_when_new_uncovered_template_or_stage_added`（新增任何非豁免模板/学段立即拦截 CI）。
- **零作弊静态守卫**：`test_zero_cheat_static_guard_on_all_levels_playthrough_code` 扫描全部 `all_levels_player*.py` 与 `test_goal1069_all_levels_*.py`，禁止 `run.finish(`、`StageBridge.emit(`、`postMessage(`、`dispatchEvent(`、`.value =`、`.innerHTML =`、`.textContent =`、`.setAttribute(`、`.classList.add/remove/toggle(`、`/lesson-result`。
- **三重通关实证**：每关同时验证活跃 iframe `lesson.result` 信号（`sourceMatch === true`）、页面完成态 UI、本地 SQLite `results` 表新增落库，以及 `0 console error / 0 pageerror / 0 crash / 0 意外 HTTP 4xx/5xx`。

## 4. 全量实跑发现的真实生产 Bug 与修复

1. **#1066 `block_maze` `rep_var` 拖拽失效**：在本套件 rebase 前（`ab1aa9f`）真实复现并红灯拦下，rebase `f2aa79f`（PR #121）后转绿；并通过临时破坏 `b._bodyEl = rvBody;` 完成先红后绿变异验证。
2. **UTF-16 孤立代理码点导致 `/bridge/sync` 与 `/frontend/state` 报 HTTP 422**：修复 `backend/app/bridge.py` 与 `backend/app/agent_bridge.py` 新增 `strip_lone_surrogates()`，补齐 HTTP 200 回归测试。
3. **复杂关卡状态快照超过 8192 字节导致 `/bridge/sync` 持续报 HTTP 422**：修复 `frontend/js/bridge.js` 新增 `trimSnapshotToBudget(snap, 7600)` 精确 UTF-8 字节预算逐级裁剪，保留核心上下文并永不越界。

## 5. CI 集成与验收标准

- `.github/workflows/frontend-tests.yml` 扩容至 8 分片并行（`shard: [1..8]`，`timeout-minutes: 25`），`tools/e2e_shards.py` 填入全部 10 个全关卡文件实测权重，8 分片负载均衡极差 < 2s，`e2e-summary` 门禁提高至 `--expected-shards 8 --min-tests 124`。
- 云端 `backend-tests`、`frontend-tests`（全 8 分片 + `e2e-summary`）与 V25 固定等待护栏全部绿灯。
