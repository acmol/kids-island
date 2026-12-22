# 设计文档：目标 #793 启蒙岛知识图谱扩展至 K–G5 全学段与英语学科（G-P0-01）

## 1. 背景与目标
源自 `#790`（PR #31，`b990bce7`）产出的 K–G5 综合教学大纲（`data/curriculum/master_syllabus.json`）及补齐游戏路线图首项 `G-P0-01`，需要将 `#735` 建立的知识图谱底座（`backend/data/knowledge_catalog.json` 及后端 Meta/覆盖度校验逻辑）从“K–G2 下册、8 学科、81 个 KP”正式升级至 **“幼儿园小/中/大班至小学五年级下册（8 学段 / 13 学期代码）、含英语共 9 学科类别、全量 51 模块映射、DAG 无环前置依赖”**，同时确保既有 81 个 KP 与 135 节关卡 100% 向后兼容、零改动并行 `#791`/`#792` 课程包与 `/data/kids.db`。

## 2. 核心设计决策

### 2.1 向后兼容与零破坏边界
- **既有 90 个 `master` KP（81 `#735` + 9 `#791`）100% 冻结保留**：既有全部知识点的 `id`、`category`、`domain`、`skill_tag`、`name`、`stage`、`age_range`、`difficulty`、`source`、`description` 原封不动，仅向后兼容地补充 `prerequisites` 与 `module_id` 字段。
- **不改动现有课程包 `courses/*`、#791 分年级识字字库与前端页面 `frontend/*`**：`CourseStore.domain_ids()` 保持返回当前课程包声明的 4 个领域，避免影响家长看板既有 4 领域统计图与并行 `#792` 分支；动态关卡创建与临时进度上报扩展允许 `cs.domain_ids() | {c.domain for c in catalog.categories}`，使 `english` 领域立即可用于动态关卡及后续课程包。

### 2.2 K–G5 全学段与英语学科图谱结构（`knowledge_catalog.json` v2.0.0）
- **学段扩展（7 → 13 学期代码，覆盖全部 8 学段）**：保留 `preschool_3_4` ～ `grade2_down`（order 1..7），新增 `grade3_up`、`grade3_down`、`grade4_up`、`grade4_down`、`grade5_up`、`grade5_down`（order 8..13），全部补充 `stage_group`（`preschool_3_4`..`grade5`）便于按年级组聚合查询。
- **学科扩展（8 → 9 类别）**：新增 `english`（`name="英语启蒙与分级阅读"`，`domain="english"`），与 `#714` 星星技能键（`skill:english:<skill_tag>:<difficulty>`）及 `learning_memory.py`（已原生含 `"english"`）无缝互通。
- **难度扩展（`L1`–`L3` → `L1`–`L5`）**：`KnowledgePoint.difficulty` 与 `LessonMeta.difficulty` 兼容扩展至 `L1`–`L5` 以表达 4–5 年级拓展建模与拔高思辨层级。
- **全量 51 模块双向闭环（81 `#735` + 9 `#791` → 173 KP）**：保留既有 90 个 KP 并新增 83 个 K–G5 与英语知识点（英语 22、语文古诗文/阅读策略/语法/字源 18、数学算术几何思维数论方程 24、CSTA 1B 编程 7、科学实验与工程 12），使 173 个 KP 与 `master_syllabus.json` 51 个模块形成严格 100% 双向映射（无悬空、无重复、无空模块），并建立跨学段 Kahn 无环先修 DAG。

### 2.3 弱网轻量与“图谱已建待补关 vs 已有实体关覆盖”区分
- 在 `backend/app/knowledge.py` 新增 `validate_catalog_integrity()`（校验学段序、类别/领域一致、KP 格式、零悬空前置及 Kahn DAG 无环）。
- 在 `compute_coverage()` 中明确区分 `lesson_covered_count`（已有实体关/字库关覆盖 = 79）与 `planned_only_count`（图谱已建待补关 = 94），在 `by_category`/`by_stage` 增加 `planned_only` 与 `missing_points_total`，在 `gaps.uncovered` 标注待补缺口。
- 为守住 1 Mbps 弱网红线（`GET /api/knowledge/coverage` 默认响应 `< 40KB`），默认模式（`include_all_gaps=False`）下对 `by_category`/`by_stage` 的重复 `missing_points` 采样保留前 3 项，并省略 `gaps.uncovered` 中重复的冗长 `source` 字段（前端家长看板仍获全量 `gaps.uncovered` 列表，且总响应控制在 ~33KB < 40KB）；需要完整明细时支持 `?include_all_gaps=true` 按需拉取。

## 3. 备选方案取舍
- **备选方案 A**：在 `master_syllabus.json` 新增独立字段 `catalog_kp_ids` 并保留空的 `existing_catalog_kp_ids`。**否决原因**：导致双字段语义分裂，且现有工具和下游脚本已读取 `existing_catalog_kp_ids`；将 51 模块全量真实 KP 直接落入 `existing_catalog_kp_ids` 并将 `meta_alignment` 升级至 `2.0.0` 更简洁一致，且完全兼容 `test_master_syllabus.py` 现有契约。
- **备选方案 B**：放宽 `test_knowledge_meta.py` 的 40KB 响应上限至 80KB。**否决原因**：违背启蒙岛 1 Mbps 弱网轻量原则；去重冗余 `missing_points` 采样后默认仅 ~28KB，既不牺牲家长看板功能又守住弱网性能底线。
