# 目标 #971 设计记录：家长控制「学习方向偏好与课程类别屏蔽」全链路生效

## 1. 背景与用户原话
- 用户原话（2026-12-27 主控 Task #17 语音转写）：
  1. 「然后我觉得那个家长控制里面可以去那个设置清楚，嗯，大概的方向。就是哪些类别的东西要给孩子开放，哪些类别的东西要屏蔽掉。」
  2. 「就是推荐，嗯，更希望孩子多去多去那个学哪些，然后以及哪些不完全，哪些类型的课程完全屏蔽掉。」

## 2. 核心设计取舍与决策记录
1. **分类粒度与数据驱动（100% 复用 `knowledge_catalog.json` 9 大类别）**：
   - 经实测全站 479 门课程 + 412 个分年级识字单元 100% 映射到 `knowledge_catalog.json` 的 9 个权威类别（`math` 数学与数感、`literacy` 识字与阅读、`pinyin` 汉语拼音、`language` 语言表达与朗读、`coding` 编程与计算思维、`ai_literacy` AI 认知与数据思维、`science` 自然科学与探索、`habit_safety` 好习惯/情绪与安全、`english` 英语启蒙与分级阅读），0 未映射课程。
   - **否决备选**：只按粗粒度 4~5 大 `domain` 划分（无法把汉语拼音、识字阅读、语言表达区分开，也不如 9 大类别贴近家长心智）；或单独写死一份孤立类别列表（后续扩课会漂移）。
2. **SQLite 持久化与平滑迁移**：
   - 新增独立表 `profile_category_prefs(profile_id, category_id, mode, updated_at)`，外键级联删除，仅持久化非 `normal` 行。
   - 存量 `/data/kids.db` 零破坏、无需数据回填，默认全部 `normal`（正常开放）；未来新增第 10 个类别天然默认开放。
3. **防呆与极端单类兜底**：
   - 前后端双重校验至少保留 1 个非屏蔽类别（后端返回 HTTP 400 `at_least_one_open_category`）。
   - 实验发现 `pinyin` 在 `age_4_5` 适龄池中仅 2 门课（全站 18 门）；因此在 `daily_quest` 先做绝对屏蔽过滤，再按适龄池筛选，若池大小 `< 3` 则平滑补入同为非屏蔽的其他学段课程，保证极端单类开放也能排满 3 关且 0% 泄露屏蔽类别。
4. **首屏预算（154 KB 硬上限）与 48px 触控热区守卫**：
   - 家长三态设置面板 UI 与内联样式 100% 置于按需懒加载模块 `frontend/js/parent-report.js`，首屏静态壳仅增加 0.60 KB（150.73 KB / 154 KB）。
   - 所有三态切换与操作按钮均设 `min-height: 48px; min-width: 48px;`，在手机 `390×844` 与桌面 `1280×800` 双视口 0 水平溢出。
5. **与 #962（通关后 3 选 1 选关）兼容**：
   - `backend/app/learning_prefs.py` 暴露统一共享 API：`filter_lessons_by_prefs`、`filter_and_rank_recommendations`、`preference_weight_multiplier`（`prioritized=3.0 / normal=1.0 / blocked=0.0`），`#962` 合入时可直接调用。
