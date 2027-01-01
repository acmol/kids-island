# 目标 #1177 验收文档：启蒙岛 CI / E2E 回归稳定性与现网资源错误防复发护栏（`CR1~CR5`）

## 1. 验收范围
1. 完整复盘 `#1039`（PR `#106`/`#107`）与 `#1166`（PR `#160`/`#162`）引入 commit 时间线、漏放根因与全仓残余盲区（见 `docs/postmortems/goal-1177-ci-e2e-stability-and-resource-guardrails-reflection.md`）；
2. 根治全仓排查出的 2 处 `#1039` 同构模板定时器缺陷（`english_reader.src.html:999`、`hanzi_magic.src.html:1145`）并重编 `templates/` 产物；
3. 落地十三期防复发门禁 `tools/check_ci_regression_guardrails.py --strict-no-debt`（`CR1~CR5`）并接入 `.github/workflows/backend-tests.yml` 必跑；
4. 落地单测与 5 组反向变异击杀 `backend/tests/test_goal1177_ci_regression_guardrails.py`，以及真浏览器回归套件 `frontend_tests/test_goal1177_ci_regression_guardrails_e2e.py`（自动纳入 `tools/e2e_shards.py` 8 分片）；
5. 核实 PR `#162` `merged==true` 并清理其遗留远端分支 `fix/goal-1166-err-file-not-found-and-ci-shard4`。

## 2. 验收标准与验证命令
- `python tools/build_templates.py --check` 与 `python tools/build_frontend.py --check` 全部通过；
- `python tools/check_ci_regression_guardrails.py --strict-no-debt` 返回 `PASS: blocking=0`；
- `python -m pytest backend/tests/test_goal1177_ci_regression_guardrails.py -v` 全部通过（含 5 组反向变异精准击杀）；
- `python -m pytest frontend_tests/test_goal1177_ci_regression_guardrails_e2e.py -v` 全部通过（含双视口无手势冷启动 `NotAllowedError` 0 第一方 console/resource error、`english_reader`/`hanzi_magic` 定时重绘防破坏、`SpeakVoiceRouter` 冷却窗 5 场景矩阵）；
- GitHub PR 全量云端 CI（`backend-tests` + `frontend-tests` 8 分片 + `e2e-summary`）全绿且 `mergeable_state=clean`，squash 合入 `master` 并删除本次 PR 远端分支；
- 按属主 2026-12-19 授权，经 `tools/build_site_zip.py` + `tools/verify_site_release.py --strict-proxy` + `publish_site` + `save_site` 更新永久私有站 `https://kids-island.tonglu.ai/`，复核 4 项权限与响应头 `Permissions-Policy: microphone=(self)` 及现网无污染可用。
