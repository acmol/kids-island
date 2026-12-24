# 验收文档：修复 image.yml 误覆写 `:latest` 与消除 frontend-tests.yml PR 双跑（目标 #843）

## 1. 验收范围
- `.github/workflows/image.yml`：仅 `refs/heads/master` 推送 `:latest`，非 `master`（如 `feat/**`）仅推送不可变 `:${GITHUB_SHA}`；新增 `concurrency`（非 `master` 可取消、`master` 不中断）；全流程无 `${{ github.ref }}` 表达式注入。
- `.github/workflows/frontend-tests.yml`：对齐 `backend-tests.yml`，`on.push.branches` 收敛为 `[master]`，保留 `pull_request:`，新增 `concurrency`（PR 可取消、`master` 不中断）。
- `backend/tests/test_goal843_ci_workflows_guard.py`：结构化 YAML + 子进程真实脚本执行防回归单测。

## 2. 自动化验收矩阵
| 校验项 | 命令 / 工具 | 通过基准 |
|---|---|---|
| 新增 workflow 防回归单测 | `pytest backend/tests/test_goal843_ci_workflows_guard.py -v` | 3/3 通过（真实故障回放、master 保留、伪装/注入分支拦截、frontend/backend 对齐与 concurrency） |
| 后端全量单测回归 | `pytest -v` | 全部用例绿灯，0 failed |
| 真实代码级反向变异 | 分别临时改坏 `image.yml`（恢复静态 `:latest` / 放宽 `if`）与 `frontend-tests.yml`（加回 `feat/**`） | 变异后新增单测真实 `FAILED`，还原后全绿 |
| 当场实证 1（PR 不再双跑 E2E） | GitHub Actions API 查询本 `feat/843-...` PR 同提交 runs | 同提交仅触发 1 次 `frontend-tests`（`event=pull_request`），无 `push` 双跑 |
| 当场实证 2（`feat/**` 不推 `:latest`） | GitHub Actions `image` workflow 完整构建日志 | `docker buildx build` 仅含 `--tag ghcr.io/acmol/kids-island-backend:<sha>`，无 `:latest` 推送 |
| 云端全量 CI 检查 | `backend-tests`、`frontend-tests`、`image` | 全部 `success`，PR `mergeable_state=clean` |

## 3. 安全验证要点
- 恶意分支名（如 `refs/heads/feat/$(touch ...);echo_bad`）传入 `image.yml` 标签解析脚本后，不触发任何 shell 命令执行且不输出 `:latest`；
- 校验 `image.yml` 所有 `run` 脚本不含 `${{ github.ref / head_ref / event.* }}` 文本直接插值；
- 伪装分支名（`refs/heads/feat/master`、`refs/heads/master-hotfix`、`refs/tags/master`、`refs/pull/46/merge`）均无法获得 `:latest` 标签。

## 4. 测试环境豁免与上线说明
- 本次变更仅涉及 GitHub Actions CI 工作流与后端单测，不修改任何运行时业务代码或发布包结构，适用【测试环境豁免】；严禁借用同路平台 `test.simishu.ai`。
- PR 合入 `master` 后无需重新部署正式站 `https://kids-island.tonglu.ai/`。
