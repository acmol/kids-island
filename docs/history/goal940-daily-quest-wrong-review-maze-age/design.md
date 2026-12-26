# 目标 #940 修复设计记录：#925 错题小怪兽首答误标完成、迷宫题干字符与跨龄热身出题

> **关联目标**：`#940`（源自 2026-12-26 晚间启蒙岛活体巡检 `#934` / Task `#2700` 实测捕获的线上 Bug P1-2、P2-2、P2-5②）  
> **并发避让**：与同批前端修复（`#939`）严格零文件冲突，仅改动 `backend/app/daily_quest.py`、`backend/app/main.py`、`curriculum/age-4-5.yaml`、`courses/age-4-5/course-pack.json` 及新增后端测试与文档。

---

## 1. 三项线上问题根因与修复方案

### 1.1 P1-2：当天未建探险（或槽 0 为 `warmup`）前首次普通答题答错即误标槽 0 已完成
- **引入提交**：`8847387eeb412406f51643904192bb0f42510a8b`（PR `#67`，2026-12-26 17:11:46 +0800）。
- **根因**：`POST /api/profiles/{pid}/lesson-result` 先由 `scoring.record_result()` 将新错题写入 `wrong_items(resolved=0)`，随即调用 `daily_quest.record_quest_completion()`：
  1. `daily_quest.py:704` 调用 `get_or_create_daily_quest()` 将刚产生的错题同步入 `wrong_review_queue` 并排入（或平滑升级进）槽 0 `is_wrong_review=True`；
  2. 原第 755-770 行将这笔普通答错误判为“变式复习失败”，推迟 `next_review_day` 至次日并递增 `variant_seed`；
  3. 原第 775-797 行见 `score >= 40` 且 `slots[0].lesson_id == lesson_id`，当场把新建槽 0 标为 `completed=true`（「✓ 小怪兽已赶跑！」），导致首页同时显示「2 题待变身」与「1/3 关已完成」。
- **修复**：
  1. 定义 `is_plain_wrong_submission = (not is_wrong_review) and (int(wrong_count) > 0)`：普通模式产生新错题时，**跳过** `wrong_review_queue` 的失败推迟分支，保留 `sync_wrong_review_queue()` 写入的 `box_level=1, clean_streak=0, next_review_day=today, status='pending'`；
  2. 为探险槽位点亮增加 `_can_complete_slot()` 守卫：当槽位为 `is_wrong_review=True` 时，仅允许玩家显式完成该变式巩固关（`is_wrong_review=True` 且 `score >= 40`）或普通模式零错高分彻底攻克该历史错题（`wrong_count == 0 and score >= 70`）才允许点亮；任何携带错题的普通答题绝不点亮错题变式槽；
  3. 增加结构化脱敏诊断日志 `kids.daily_quest`（`daily_quest.completion`），记录 `profile`、`lesson`、`score`、`wrong`、`quest_slot`、`is_wrong_review`、`matched_slot`、`newly_completed`、`skip_reason`。

### 1.2 P2-2：`w03-coding-maze` 题干暴露内部地图字符 `R` / `*` / `G`
- **引入提交**：`25628ba64ef8b09004277c7db98cf2579537d5e6`（PR `#7`，2026-12-19 12:49:37 +0800）。
- **修复**：同步更新大纲源 `curriculum/age-4-5.yaml` 与课程包 `courses/age-4-5/course-pack.json` 中 `w03-coding-maze` 第 1 关 `prompt` 为 `"绕开大石头，先摘到小星星，再走到小红旗！"`，并在后端单测新增全仓 `block_maze` 题干静态防回归扫描，拦截任何 `R` / `*` / `G` / `#` 内部符号泄露。

### 1.3 P2-5②：`age-4-5` 新档每日探险跨龄抽到小学二年级两步竖式
- **引入提交**：`8847387eeb412406f51643904192bb0f42510a8b`（PR `#67`，2026-12-26 17:11:46 +0800）。
- **根因**：`_iter_playable_lessons()` 与 `_pick_from_pool()` 未剔除 `sample` 测试包，也未按学段/年龄段分层，把 `island` 包小学 1~5 年级（含 `pv100-chain-01`「两位数连加与连减两步竖式」，`age_range='7-8'`, `stage_codes=['grade2_up']`）与 4~5 岁启蒙课完全混池，导致 30 个新档中 53.3%（16/30）的槽 0 热身关跨龄抽到小学课。
- **修复**：
  1. 全局剔除 `sample` 测试包进入每日探险候选池；
  2. 新增 `_resolve_age_tier()` 与 `_filter_playable_by_age_tier()`：默认新档及 `difficulty='easy'` / `pack_id='age-4-5'` 自动锁定 `age_4_5` 适龄池（要求 `stage_codes` 命中 `preschool_3_4` / `preschool_4_5`、严格排除 `grade1_down` 及 `grade2_*`~`grade5_*` 且 `min_age <= 5`，可用适龄课 79 节）；槽 0 热身关在 `age_4_5` 档位下优先 `L1` 与 `age-4-5` 主启蒙包；
  3. 保持高年级兼容：当档案 `difficulty='hard'`、历史 `results` 包含小学中高年级课程、或家长叮嘱明确提及对应年级时平滑扩展至 `grade_1_2` / `grade_3_5`；
  4. `GET /api/profiles/{pid}/daily-quest` 与 `POST /api/profiles/{pid}/daily-quest/reroll` 支持可选 `pack_id` 参数，并经 `_pack_or_404()` 白名单校验拦截非法/注入式 `pack_id`。

---

## 2. 决策记录（设计取舍）
- **决策 1：不新增数据库迁移列存储年龄段，而是基于课程 `meta.stage_codes`/`age_range` + 档案 `difficulty`/`parent_note`/历史学段 + 可选 `pack_id` 参数做零迁移分层**。理由：零风险兼容线上老库 `/data/kids.db`，与并行前端修复 `#939` 零文件冲突，同时前端即便不传 `pack_id` 也能立即杜绝新档跨龄抽题。
- **决策 2：保留普通模式零错高分（`wrong_count == 0 and score >= 70`）解决既有历史错题并点亮对应槽位的能力**。理由：保持与 `#925` 设计文档决策 1 及既有 `test_scoring.py` 100% 兼容，仅严格封堵带错普通作答或低分普通作答误标错题变式槽完成。
