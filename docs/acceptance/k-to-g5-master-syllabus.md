# 目标 #790 验收对照文档：启蒙岛 K–G5 综合教学大纲与补齐游戏路线图

## 1. 验收标准逐项核对

| 验收项 | 要求说明 | 落盘产物与验证方式 |
|---|---|---|
| 1. 权威与高端教培真实调研来源 | 覆盖《3–6岁指南》、教育部 2022 语/数/英/科课标、统编 1–5 年级、学而思、火花思维、高思、洪恩、斑马、RAZ/新东方/剑桥、CSTA 等真实公开资料，不编造 | `data/curriculum/master_syllabus.json` `sources`（14 条真实来源）与 `docs/curriculum/k-to-g5-master-syllabus.md` 第一章；单测校验来源字段与关键词完整性 |
| 2. K–G5 综合教学大纲文档 + 机器可读 JSON + 自动化校验 | 覆盖幼儿园小/中/大班 + 小学 1–5 年级、4 大综合学科、模块知识点/目标量/玩法/前置依赖，与 `#735` 对齐；通过自动化 schema 校验及至少 1 项反向变异验证 | `docs/curriculum/k-to-g5-master-syllabus.md`、`data/curriculum/master_syllabus.json`、`data/curriculum/master_syllabus.schema.json`、`tools/validate_master_syllabus.py`、`backend/tests/test_master_syllabus.py`（含 4 项负向变异单测 + 真实破坏文件反向变异验证） |
| 3. 启蒙岛现状盘点、全量缺口矩阵与 P0/P1/P2 立项清单 | 基于仓库 135 节正式关卡、12 模板、81 个既有 KP 实测盘点，输出 8×4=32 格缺口矩阵与可独立建目标的 P0/P1/P2 补齐游戏清单，明确标注 #791/#792 并行边界 | `master_syllabus.json`（`current_inventory` / `gap_matrix` / `game_roadmap`）及 `k-to-g5-master-syllabus.md` 第三、四章 |
| 4. 独立 PR、CI 全绿与测试环境豁免说明 | 改动限定在文档、大纲数据与校验测试，不触碰前端业务与站点发布；PR CI 全绿且 `mergeable_state=clean`，不自行合并未验收 PR | GitHub Actions `backend-tests` & `frontend-tests` 全绿；【测试环境豁免】本目标纯大纲文档与静态数据校验落库、零线上运行时改动 |

## 2. 【测试环境豁免】说明
本项目（小小AI启蒙岛）绝不使用同路平台 `test.simishu.ai` 或调用 `acquire_test_env`。本目标仅新增 `docs/curriculum/`、`data/curriculum/`、校验脚本 `tools/validate_master_syllabus.py`、单测 `backend/tests/test_master_syllabus.py` 及设计/验收文档，**不改动任何后端运行路由、数据库结构、前端页面或线上课程包**，无新增运行时行为，适用纯文档/数据校验类【测试环境豁免】；已通过本地全量 `pytest`、独立校验 CLI、真实文件反向变异验证以及 GitHub Actions 全量 CI（含后端冒烟与 Playwright 前端回归）验证零破坏。
