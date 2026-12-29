# 目标 #1018 验收文档：启蒙岛语音与舞台控制六期深度反思与防复发护栏（V23~V26）

## 1. 验收范围与基线
- **关联目标**：#1018（小小AI启蒙岛 `voice_site_wakeup` 重复故障六期深度反思与防复发护栏）
- **代码基线**：`acmol/kids-island` `master@b21e84ba`（已含 #1010 三轮闭环 PR #94/#97/#98/#99）
- **测试与运行环境**：启蒙岛永久私有站 `https://kids-island.tonglu.ai/`（`site_id: c6a10e8f-ff03-465b-94ca-3adf9a3e682a`，保持私有访问与 `/data/kids.db` 完好；严禁借用 `test.simishu.ai`）

## 2. 逐项验收矩阵

| 项 | 验收要求 | 对应产物与代码 | 验证手段 |
|---|---|---|---|
| A1 | 六期深度反思文档完整复盘 `#878→#999→#1010` 连续引入链与 3 轮修不全原因 | `docs/history/goal-1018-voice-stage-guardrails-v6/design.md`、`docs/voice-wakeup-cross-repo-guide.md` 第十二章 | 文档核对 + `V26` 自动化门禁 |
| A2 | **护栏 A（`V23`）**：后端 AST 全仓舞台路由覆盖 + 前端舞台消费入口静态门禁，并封堵 AST 实测检出的 `POST /api/profiles/{pid}/bridge/remix` 关语音漏网旁路 | `backend/app/main.py`、`tools/check_voice_wakeup_v6_guardrails.py`、`backend/tests/test_goal1018_voice_stage_guardrails_v6.py` | 先红后绿（修复前返回 200 → 修复后 409）+ 4 类反向变异击杀 + 全量 `pytest` |
| A3 | **护栏 B（`V24`）**：活体巡检与测试会话物理隔离工具、静态门禁、live 脚本补齐与硬规范文档 | `tools/probe_session_guard.py`、`frontend_tests/test_stage5_live.py`、`docs/deploy-testenv.md`、`tools/check_voice_wakeup_v6_guardrails.py` | 真实后端双用户并发隔离单测（开麦/关麦均 0 串台）+ 反向变异击杀 |
| A4 | **护栏 C（`V25`）**：全仓 E2E 脆弱短等待治理（升级 7 个高危 E2E 文件为确定性条件轮询 / 显式 `# negative-window:`）+ `tools/e2e_wait_guard_baseline.json` 防新增门禁 | `frontend_tests/conftest.py`、7 个核心 `frontend_tests/test_*.py`、`tools/e2e_wait_guard_baseline.json`、`tools/check_voice_wakeup_v6_guardrails.py` | 本地 Playwright 无头浏览器实跑全部 7 个受改 E2E + 反向变异击杀 + 云端 4 分片 E2E CI 全绿 |
| A5 | **CI 与零削弱（`V26`）**：不削弱 #1010 与 V1~V22 任何护栏，预算零膨胀，云端 CI 7/7 全绿且无损对齐正式站 `https://kids-island.tonglu.ai/` | `.github/workflows/backend-tests.yml`、GitHub PR 与 `master` HEAD push CI、线上站只读/隔离复验 | V1~V26 全绿 + 全套 CI 7/7 `success` + 线上站 302 私有/版本/`kids.db`/隔离复验截图 |

## 3. 回滚方案
- 若需回滚代码：在 `acmol/kids-island` 执行 `git revert <merge_commit_sha>` 并推送 `master`（本 PR 零数据库结构变更，回滚零数据影响，且不影响 #1010 已落地护栏）；
- 若需回滚线上容器：通过平台 `rollback_site` 一键切回上线前版本（v82，`master@b21e84ba`），`/data/kids.db` 持久卷零变更。
