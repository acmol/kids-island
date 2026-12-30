# 目标 #1054 验收文档：选课抽屉窄屏可读性与课标修复（F6）+ 家长端多孩档案管理（F2）

## 1. 变更范围
- **F6（选课抽屉窄屏可读性与课标修复）**：
  - `backend/app/courses.py`：`catalog()` 与 `catalog_summary()` 按 `week` 升序为每个课程包统一生成连续 1-based `display_week`（`1..N`），保持固定框架与教学大纲解耦及既有模块化周号断言兼容。
  - `backend/app/main.py`：`/api/agent/lessons` 支持 `difficulty=L4|L5` 查询。
  - `frontend/js/lesson-drawer.js`：紧凑窄屏（`innerWidth <= 375 || innerHeight <= 700`）默认折叠次级筛选区并提供一键展开/收起按钮与条件摘要，所有视口均支持一键折叠；窄屏抽屉扩宽至 `96vw` 并采用 CSS Grid 课卡布局将 `.lesson-title` 宽度由 `107px` 提升至 `230px+`（支持 2 行清晰展示）；补全 `L4 高阶`、`L5 大师` 中文名与色系样式；周次筛选胶囊按连续 `display_week` 展示 `第1周..第N周`。
- **F2（多孩档案切换与安全清理）**：
  - `backend/app/main.py`：新增 `DELETE /api/profiles/{pid}`，事务内执行 `own_profile` 校验（跨账号/不存在 404）、唯一档保护（仅剩 1 档返回 409）、全量 14 张子表级联清理、`profiles` 主记录删除、磁盘学习记忆文件 `profile_<pid>.md` 与内存舞台态清理。
  - `frontend/app.js`、`frontend/js/secondary-panels.js`、`frontend/js/parent-report.js`：打破 `profiles[0]` 硬编码，使用 `localStorage` 持久化活跃 `profile_id`；将多孩切换/新建/删除逻辑置于按需懒加载模块（守住首屏 `147.99 KB < 148.0 KB` 零告警）；家长看板新增「孩子档案管理」卡片，提供多孩切换、新建档案及带明确内联二次确认的安全删除（唯一档禁删）。

## 2. 自动化测试与门禁
- 后端单测：`backend/tests/test_goal1054_profiles_and_drawer.py`、`backend/tests/test_profiles.py`、`backend/tests/test_goal1002_site_json_budget_governance.py`
- 前端 E2E：`frontend_tests/test_goal1054_drawer_and_profiles_e2e.py`（覆盖 `352×626`、`390×844`、`1024×768` 三视口选课抽屉与多孩档案完整闭环）
- 静态门禁：`tools/build_frontend.py --check`、`tools/e2e_shards.py --verify --total 4`、体验质量 1–4 期与语音唤醒防复发 1–7 期全部通过且零预算告警。

## 3. 安全红线与上线核验
- 严禁删除或修改线上 `/data/kids.db` 既有存量档案（含 `id=1` 与 `id=39–43`）；线上测试仅用隔离临时档完成创建→切换→删除闭环并附 `/data/kids.db` 前后对比。
- 正式站 `https://kids-island.tonglu.ai/` 保持 `tier=private` 与 `KIDS_DB=/data/kids.db`，上线后核验匿名 302、容器 `/healthz` 200、`tools/verify_site_release.py` 及 `acmol/supai` `scripts/site_voice_e2e_probe.py` 8/8 PASS。
