# 目标 #864 验收对照文档：全站可玩性双视口巡检与 P0/P1 修复

## 1. 验收对照表

| 验收条目 | 目标要求 | 实现与证据 | 状态 |
|---|---|---|---|
| 1. 首页 + 25 类游戏模板双视口真玩实测 | 覆盖 iPad 1024×768 与手机 390×844，非仅 HTTP 200，附真实操作与脱敏截图 | 完成 25/25 模板 + 首页双视口巡检（50+ 截图）与《启蒙岛全站可玩性体检清单》（`docs/history/goal-864-playability-audit/playability-audit-checklist.md`） | 已完成 |
| 2. P0/P1 真交互缺陷修复与先红后绿回归 | 修复顶栏遮挡、首屏无开玩入口、SDK 阻塞启动、选课 359 课难找、8 类模板手机排版缺陷 | `frontend/styles.css`、`frontend/js/stage.js`、`frontend/app.js`、`frontend/js/supai-sdk-bridge.js`、`templates/stage_count.html` 及 7 个 `templates_src/*.src.html` 已修并重新构建；`frontend_tests/test_goal864_playability_audit_e2e.py` 先红（4/4 FAILED）后绿（4/4 PASSED），2 项真实代码级反向变异均真实打红后恢复全绿 | 已完成 |
| 3. 构建、发布校验与全量回归 | `build_templates.py --check`、`verify_site_release.py`、全量 `pytest` 全绿 | 均已本地实跑全绿，待独立 PR 云端 CI 全绿且 `mergeable_state=clean` | 进行中 |
| 4. 严禁未验收合并与擅自上线 | 独立验收通过前不合并 PR、不发布正式站、不使用 `test.simishu.ai` | 严格遵守：仅推独立 PR 与发布交付报告推进「验收」 | 已遵守 |

## 2. 并行目标边界说明
- 与 `#863`（语音状态条去“协调中”黑话、诊断条与文字兜底）职责清晰隔离：本 PR 不修改 `frontend/js/audio.js` 语音状态文案，对 `frontend/app.js` 改动高度聚焦于首屏推荐入口、选课快筛搜索与 `boot()` 非阻塞预热，方便无缝 rebase。
