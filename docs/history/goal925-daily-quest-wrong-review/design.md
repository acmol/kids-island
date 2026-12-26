# 目标 #925 设计文档：小小AI启蒙岛 V2 P0 每日 5 分钟探险主线与错题智能变式闭环

> **关联目标**：`#925`（落地 `#918` 蓝图 `docs/product/v2-evolution-roadmap.md` 中 V2-02 与 V2-03 零费用 P0 主线）  
> **并发避让**：与并行 PR #65（`#922` 6 项模板/课程体验修复）严格零文件冲突，不修改任何具体游戏模板、不修改 `courses/island/course-pack.json`、`frontend/js/lesson-drawer.js`、`frontend/styles.css` 及 `frontend/app.js` 第 1753 行欢迎语；不擅自下线或删减任何需要属主拍板的 C 级模板。

---

## 1. 目标与核心体验变革

1. **首页直达「今日 3 关小探险」**：把原来写死 3 张静态课卡升级为绘本风 3 关探险小径（第 1 关：错题变身小怪兽 / 热身出发；第 2 关：今日新发现 S/A 王牌课；第 3 关：惊喜彩蛋关），一键开玩、单槽换一换、0/3→3/3 实时点亮、通关连关浮条与 3/3 开启「每日小岛宝箱」（视觉印章/装饰奖励，不通胀星星）。原有右上角「选课」与「全部课程 →」抽屉入口 100% 保留。
2. **盘活 43 条历史 `wrong_items` 的零费用错题变式巩固闭环**：纯增量幂等建表，把老库 43 条未解决错题与新产生错题自动接入 Leitner 1→3→7 天间隔复习箱，基于 6 大高频模板确定性变式引擎换数字/换道具/换主角/洗牌顺序（0 大模型依赖、0 额外费用、无剧透、无低龄音标），连续 2 次独立零错通关自动晋级 `mastered` 并同步置 `wrong_items.resolved = 1`；有错则温和回落箱 1 并递增新变式种子，零挫败感。
3. **严守平台既有护栏**：
   - `#737` 弱网 1Mbps 首屏传输 `< 160 KB`：通过按需懒加载 `daily-quest-overlay.js`、`secondary-panels.js`、`stage-media.js`、`rewards.js` 并移除 `app.js` 冗余 `icons.js` 导入，首屏稳控在 `< 160 KB` 以内；
   - `#917` 三层 Push/Pull 上下文：`/api/agent/state`（Pull）附带 <300 字节精简 `daily_quest` 摘要，`site.json` 严守 `state_summary_hint` 419/500 字符上限并通过 `build_site_zip.py` + `verify_site_release.py`；
   - `#924` 体验质量防线：手机 390×844 与桌面 1440×900 均 0 水平溢出、0 裁切、全站按钮热区 ≥ 48×48px、0 新增守卫债务。

---

## 2. 数据库增量迁移（幂等向后兼容）

在 `backend/app/db.py` `SCHEMA` 中增量新增两张表（`CREATE TABLE IF NOT EXISTS`，外键级联删除，严禁删改任何既有表与既有 43 条 `wrong_items` 数据）：

- **`daily_quests`**：`(profile_id, day)` 复合主键，持久化当日 3 关 `slots_json`、`completed_slots`、`chest_opened`、`chest_reward_json`，确保刷新页面不乱跳、宝箱幂等不重发。
- **`wrong_review_queue`**：按 `(profile_id, lesson_id)` 唯一归并待复习错题课，记录 `wrong_item_id`、`pack_id`、`domain`、`template`、`box_level`（1~3）、`clean_streak`、`next_review_day`（Leitner 1→3→7 天）、`variant_seed`、`status`（`pending`/`mastered`）。

---

## 3. 核心模块与 API 契约

| 模块 / 接口 | 职责 |
|---|---|
| `backend/app/variant_gen.py` | 确定性错题变式引擎：覆盖 `count_bond`（含点数/加减/分合真换数字与道具）、`pattern_strip`（换图案组合与顺序）、`hanzi_magic`（变种子与洗牌）、`pinyin_magic`（变种子与轮次/选项洗牌）、`life_math_studio`（钟表变时刻/换主题/选项洗牌）、`word_problem_atelier`（排队换主角与人数重算答案/公式/解释）及安全兜底。 |
| `backend/app/daily_quest.py` | 同步 `wrong_items(resolved=0)`、确定性生成今日 3 关（严禁推荐 C 级老模板 `stage_count/story_theater/sample_tap/flash_card` 与已下线课）、单槽 `reroll_slot`、3/3 `open_chest`、`resolve_slot_command` 变式注入、`record_quest_completion` Leitner 进阶与 `compact_agent_summary`（<300B）。 |
| `GET /api/profiles/{pid}/daily-quest` | 获取/生成今日 3 关探险、待攻克错题数、进度与宝箱状态（严格 `own_profile` 鉴权）。 |
| `POST /api/profiles/{pid}/daily-quest/reroll` | 单槽换一关（`slot_index ∈ {0,1,2}`；已完成槽位返回 409）。 |
| `POST /api/profiles/{pid}/daily-quest/chest` | 3/3 完成后开启每日小岛宝箱（未满 3 关 409；已开幂等返回原奖励；不突破每日星星上限）。 |
| `POST /api/stage/navigate`（可选 `quest_slot`） | 从探险槽位打开变式舞台，按需下发变式 `args` 与 `quest` 元数据。 |
| `POST /api/profiles/{pid}/lesson-result`（可选 `quest_slot`, `is_wrong_review`） | 正常独立过关后推进探险进度与 Leitner 复习箱，返回 `daily_quest` 更新状态（AI 演示/注入/污点局屏蔽不推进）。 |
| `frontend/js/daily-quest.js` + `daily-quest-overlay.js` | 独立模块化首页 3 关小径、换一换、按需连关浮条与宝箱弹层，完整保留 `data-testid="quick-play-card"` / `"quick-open-lessons"`，桌面 1440×900 与手机 390×844 零溢出零裁切且全按钮热区 ≥48×48px。 |
| `frontend/js/secondary-panels.js` + `stage-media.js` | 按需懒加载换装间、家长锁/看板与图片/视频舞台，抵消首页新增资源，保障 1Mbps 首屏 `< 160 KB`。 |

---

## 4. 关键决策记录

- **决策 1：错题变式关采用独立 Leitner 2 次连续零错才置 `wrong_items.resolved=1`，普通选课保持既有 1 次干净通关即解决**。理由：既落实 V2 蓝图科学间隔复习（避免偶然蒙对即消失），又 100% 向后兼容既有 `test_scoring.py` 单测。
- **决策 2：宝箱采用视觉印章/岛屿宝物奖励而非额外发星**。理由：严守 `#714` 防刷星双池每日上限，不造成星星通胀。
- **决策 3：首页接口只返回轻量槽位摘要（<1KB），变式 `args` 在点击开玩走 `/api/stage/navigate` 时按需生成下发**。理由：守住 `#737` 弱网 1Mbps 首屏 `<160KB` 预算，同时防止在首页网络响应中提前暴露题干/答案。
