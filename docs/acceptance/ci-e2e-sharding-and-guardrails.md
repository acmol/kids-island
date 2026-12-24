# 验收文档：提速并加固 kids-island CI（目标 #849）

## 1. 验收范围
- `.github/workflows/frontend-tests.yml`：4 分片均衡 matrix 并行（`fail-fast: false`）、`e2e-summary` 汇总门禁、`timeout-minutes`（20/5）、PR 级 `concurrency`（不取消 `master`）、`retention-days: 7`，保留 `#843` 去双跑改动。
- `.github/workflows/backend-tests.yml`：`timeout-minutes: 15`、PR 级 `concurrency`（不取消 `master`）。
- `.github/workflows/image.yml`：`timeout-minutes: 20`、`docker/setup-buildx-action@v3` + `cache-from: type=gha` + `cache-to: type=gha,mode=max`，完整保留 `#843` 仅 `master` 推 `:latest` 保护与 `concurrency`。
- `tools/e2e_shards.py` & `frontend_tests/conftest.py`：动态扫描 E2E 文件、LPT 负载均衡分片、100% 覆盖校验与 JUnit 汇总门禁。
- `backend/tests/test_goal849_ci_sharding_and_guardrails.py`：防回归单测套件。

## 2. 自动化验收矩阵
| 校验项 | 命令 / 工具 | 通过基准 |
|---|---|---|
| 分片与护栏防回归单测 | `python -m pytest backend/tests/test_goal849_ci_sharding_and_guardrails.py -v` | 全部通过，含 40 文件全覆盖、新增文件自动纳入、JUnit 门禁、三工作流护栏与防注入校验 |
| `#843` 防回归单测（零回退） | `python -m pytest backend/tests/test_goal843_ci_workflows_guard.py -v` | 3/3 通过 |
| 后端全量单测回归 | `python -m pytest -v` | 全绿，0 failed |
| 真实反向变异验证 | 临时修改 `tools/e2e_shards.py` 人为漏掉 1 个 E2E 文件 → 运行 `pytest` 与 `--verify` | 真实变红（报 `漏跑文件`），还原后全绿 |
| 云端 PR 全量 CI | `backend-tests`、`frontend-tests`（4 shard + `e2e-summary`）、`image` | 全部 `success`、`mergeable_state=clean`，墙钟耗时 ≤10m，4 shard 用例总和与改前 178（167 passed + 11 skipped）一致 |

## 3. 安全验证要点
- 全仓库三工作流所有 `run` 步骤均不含 `${{ github.ref / ref_name / head_ref / event.* }}` 直接插值，阻断分支名命令注入；
- `image.yml` 继续通过 `#843` 恶意分支名注入测试与伪装分支拦截测试，本 PR `feat/849-...` 云端 `image` 日志仅推送 `:<sha>`、绝不推送 `:latest`。

## 4. 测试环境豁免与上线说明
- 本次变更仅涉及 CI 工作流、E2E 分片辅助工具、测试与文档，零改动应用业务代码、`site.json` 与线上数据库，适用【测试环境豁免】（且严禁使用同路测试环境 `test.simishu.ai`）。
- 独立验收通过并合入 `master` 后，无需发布或重启正式站 `https://kids-island.tonglu.ai/`。
