# 验收文档：为 kids-island CI 工作流补齐最小权限 permissions 声明与全仓 CI 守卫单测（目标 #886）

## 1. 验收范围
- `.github/workflows/backend-tests.yml`：顶层显式声明 `permissions: { contents: read }`。
- `.github/workflows/frontend-tests.yml`：顶层显式声明 `permissions: { contents: read }`。
- `.github/workflows/image.yml`：保持 `permissions: { contents: read, packages: write }`，推送 GHCR 不受破坏。
- `backend/tests/test_goal843_ci_workflows_guard.py`：动态扫描全仓 `.github/workflows/*.yml|*.yaml`，强校验顶层/job 级最小权限与每 job 的 `timeout-minutes`（1..30 整型），并覆盖负向提权与非法超时边界用例。

## 2. 自动化验收矩阵
| 校验项 | 命令 / 工具 | 通过基准 |
|---|---|---|
| 先红验证（修复前） | `pytest backend/tests/test_goal843_ci_workflows_guard.py -v` | 新增 `test_all_workflows_declare_least_privilege_permissions` 真实 `FAILED`（检出 `backend-tests.yml` 缺失 `permissions`） |
| 后绿验证（修复后） | `pytest backend/tests/test_goal843_ci_workflows_guard.py backend/tests/test_goal849_ci_sharding_and_guardrails.py -v` | 全部用例绿灯，0 failed |
| 后端全量单测回归 | `pytest -v` | 全部后端单测绿灯，0 failed |
| 发布包防丢权守卫 | `python tools/build_site_zip.py ... && python tools/verify_site_release.py ...` | 退出码 0，无丢权告警 |
| 真实代码级反向变异击杀 | 临时分别破坏 `frontend-tests.yml` 删 `permissions`、`backend-tests.yml` 改 `contents: write`、`frontend-tests.yml` 删 `timeout-minutes` | 三项真实变异均被 `pytest backend/tests/test_goal843_ci_workflows_guard.py` 真实击杀（`FAILED`），还原后全绿 |
| 云端三工作流 PR CI | GitHub Actions `backend-tests`、`frontend-tests`（4 分片 + `e2e-summary`）、`image` | 全部 `success`，PR `mergeable_state=clean` |
| 启蒙岛正式站只读健康核查 | `list_sites` + `curl -I https://kids-island.tonglu.ai/` + `call_site_api(get_knowledge_coverage)` | 永久站 v50 `status=active`、私有鉴权 302 正常、只读业务接口 HTTP 200 |

## 3. 安全验证要点
- 工作流默认权限不再依赖仓库可变配置，全仓工作流显式最小权限化；
- 验证任何非白名单 `write` 权限、字符串 `write-all` / `read-all`、以及 job 级静默提权均被守卫单测拦截；
- 验证 `image.yml` 仅保留 `contents: read` + `packages: write`，不破坏 `#843` 非 master 禁止推送 `:latest` 与脚本防注入护栏。

## 4. 测试环境豁免说明
- 【测试环境豁免】本次改动仅涉及 `.github/workflows/*.yml`、后端防回归单测与文档，不修改任何线上业务代码、`site.json` 或容器运行时逻辑，无需发布启蒙岛新版本；严禁使用同路平台 `test.simishu.ai` 或调用 `acquire_test_env`。
- 已对启蒙岛正式永久站 `https://kids-island.tonglu.ai/`（v50）做只读健康核查，确认运行正常且私有访问与权限配置完好。
