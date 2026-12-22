# 目标 #793 验收对照文档：启蒙岛知识图谱扩展至 K–G5 全学段与英语学科（G-P0-01）

## 1. 验收标准逐项核对

| 验收项 | 验收要求 | 落盘产物与验证命令 |
|---|---|---|
| 1. 向后兼容既有知识图谱与关卡 | 100% 保留既有 81 个 `#735` KP 与 9 个 `#791` KP（共 90 个 `master` KP）ID 与核心属性，既有 135 节内置正式关 + 412 节 `#791` 识字关（共 547 关）零破坏，并行 `#792` 与 `/data/kids.db` 零改动 | `python3 tools/check_knowledge_coverage.py`、`python3 -m pytest backend/tests/test_knowledge_meta.py backend/tests/test_hanzi_grade_bank.py` |
| 2. K–G5 全学段与英语学科图谱扩展 | `knowledge_catalog.json`（v2.0.0）覆盖 8 学段 / 13 学期代码（`preschool_3_4`～`grade5_down`）、新增 `english` 学科共 9 类、173 个 KP 全覆盖 4 学科 51 模块且前置依赖 DAG 无环；支持 `L1`–`L5` 与 `english` 动态关卡 | `backend/data/knowledge_catalog.json`、`backend/app/knowledge.py`、`backend/app/main.py`、`tools/check_knowledge_coverage.py` |
| 3. `master_syllabus.json` 双向对齐 | 51/51 模块 100% 映射至真实存在的 KP ID（173/173 零悬空、零成环），覆盖度统计区分“已有实体关/字库关覆盖（79）”与“图谱已建待补关（94）” | `data/curriculum/master_syllabus.json`、`data/curriculum/master_syllabus.schema.json`、`tools/validate_master_syllabus.py --json`、`backend/tests/test_master_syllabus.py` |
| 4. 弱网与安全边界 | `/api/knowledge/coverage` 默认响应 `< 40KB`；`/api/knowledge/catalog` 支持按 `category`/`stage`/`stage_group` 过滤并对非法路径/注入参数返回 404/422 | `backend/tests/test_knowledge_meta.py` + 本地 uvicorn 实测 |
| 5. 反向变异验证 | 至少 1 项真实文件反向变异（非法学段、英语分类错配、KP 前置环或悬空引用）使 CLI 与单测真实变红，留存原始 FAILED 输出，还原后全 PASS | 临时篡改 `knowledge_catalog.json` → 运行校验与 `pytest` → 留存 FAILED 输出 → `git checkout` 还原 → 复跑全 PASS |
| 6. PR 门禁与上线边界 | 走独立 PR，CI（`backend-tests` / `frontend-tests` / `image`）全绿且 `mergeable_state=clean`；不自行合入未独立验收的 PR | GitHub PR & Check Runs |

## 2. 【测试环境豁免】与本地真实运行说明
本项目（小小AI启蒙岛）绝不使用同路平台测试环境 `test.simishu.ai` 或调用 `acquire_test_env`（独立测试站点由 `#648` 确定）。本次改动聚焦知识图谱数据、大纲校验工具与后端目录/覆盖度 API，**零修改前端 UI 页面与课程包**；除全量后端 `pytest` 与校验 CLI 外，已在本地拉起真实 `uvicorn` 服务实测全部 `/api/knowledge/*`、`/api/courses/dynamic/lessons` 与安全拦截接口，并由 GitHub Actions `frontend-tests` 在真实 Chromium 浏览器中执行全量 Playwright E2E（含 `test_knowledge_meta_e2e.py` 家长看板覆盖度与弱网懒加载验证）。线上 `https://kids-island.tonglu.ai/` 需待平台级独立验收通过后由主控合入并发布更新。
