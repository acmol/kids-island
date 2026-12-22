# 目标 #790 设计与决策记录：K–G5 权威与高端教培综合教学大纲、缺口盘点与游戏路线图

## 1. 目标与范围
响应用户关于「幼儿园至小学五年级全量识字大纲、拼音学习体系、调研真正权威/高端辅导机构教学大纲、综合出教育大纲并按缺口补游戏」的完整需求，在 `acmol/kids-island` 仓库中落盘：
- 结构化机器可读总纲：`data/curriculum/master_syllabus.json`
- 严格 JSON Schema 校验契约：`data/curriculum/master_syllabus.schema.json`
- 完整人类可读综合大纲与补齐路线图：`docs/curriculum/k-to-g5-master-syllabus.md`
- 自动化校验 CLI 与单元测试：`tools/validate_master_syllabus.py`、`backend/tests/test_master_syllabus.py`

## 2. 核心设计取舍（Decision Log）

### 决策 1：与并行任务 #791 / #792 的零冲突隔离
- **背景**：主控同步派发了 #791（全量分年级识字大纲实装）与 #792（完整汉语拼音体系上线）。
- **采用方案**：本 PR 严格限定新增 `data/curriculum/*`、`docs/curriculum/*`、`tools/validate_master_syllabus.py`、`backend/tests/test_master_syllabus.py` 及本目标历史/验收文档，**不修改 `backend/data/knowledge_catalog.json`、`backend/data/hanzi_curriculum.json`、`courses/`、`templates/`、`frontend/`**。
- **被否决方案**：直接在本 PR 中同时扩展 `backend/data/knowledge_catalog.json` 并改动后端代码。否决理由：与 #791/#792 极易产生合并冲突，且扩展 Meta 底座单独立项 `G-P0-01` 更清晰可控。

### 决策 2：向后兼容 `#735` Meta 规范的 K–G5 扩展设计
- **采用方案**：
  - 精确保留并 100% 映射既有 `knowledge_catalog.json` 全部 **81 个知识点**、7 个学段代码（`preschool_3_4`–`grade2_down`）和 8 个类别；
  - 在 `meta_alignment` 中显式声明面向 3–5 年级的 6 个扩展学期代码（`grade3_up`–`grade5_down`）、`english` 学科类别及 `L4/L5` 高阶难度刻度，保持 `#714` `skill:<domain>:<skill_tag>:<difficulty>` 命名协议一致；
  - 通过自动化单测强制校验 81/81 既有 KP 零遗漏、零重复、零悬空引用。

### 决策 3：8 学段 × 4 综合学科 × 51 模块 + 16 项可执行立项路线图
- **采用方案**：覆盖幼儿园小/中/大班与小学 1–5 年级共 8 个主学段（小学含上下册代码）、4 大综合学科（语文、数学与逻辑编程、英语、科学探究与成长素养）下 21 个细分子领域、51 个带可量化目标/玩法/前置依赖 DAG 的模块，以及 32 格全量缺口矩阵与 16 项 P0/P1/P2 立项清单。
- **被否决方案**：只做纯 Markdown 文档不做 JSON Schema 校验。否决理由：无法机器校验分年级完整性与 `#735` 对齐关系，后续扩充易出现悬空引用或漏年级。

## 3. 核心约束核对
- 不改动线上前端 UI（不触及手机端主内容区常驻条约束）；
- 不改动任何后端权限、鉴权、数据库或用户会话交互逻辑；
- 严格遵守版权合规红线（14 份来源均为公开课标与机构公开体系介绍，路线图明确要求禁止搬运商业教材/RAZ 原版扫描素材）；
- 严格遵守测试环境红线（绝不使用同路 `test.simishu.ai` 或 `acquire_test_env`）。
