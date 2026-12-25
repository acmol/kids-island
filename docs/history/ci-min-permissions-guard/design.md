# 设计与决策记录：为 kids-island CI 工作流补齐最小权限 permissions 声明与全仓 CI 守卫单测（目标 #886）

## 1. 背景与现状
- 来源：目标 `#185`（Task #2527，2026-12-25 12:00 CST）巡检核实的高确定性零禁区改进候选。
- 仓库 `.github/workflows/` 共 3 个工作流：
  - `backend-tests.yml`（L1–L34）：未显式声明顶层 `permissions`；
  - `frontend-tests.yml`（L1–L78）：未显式声明顶层 `permissions`；
  - `image.yml`（L1–L49）：已声明顶层 `permissions: { contents: read, packages: write }`。
- 风险分析：虽当前仓库层 `default_workflow_permissions` 为 `read`，但工作流文件未显式声明顶层 `permissions` 时仍受仓库/组织层可变配置影响（迁移、fork 或设置变更即会静默继承写权限）。显式声明最小权限属于纵深防御（Defense in Depth）标准实践。
- 既有守卫缺口：`backend/tests/test_goal843_ci_workflows_guard.py` 此前未对全仓 `.github/workflows/*.yml|*.yaml` 的顶层/job 级 `permissions` 与 `timeout-minutes` 建立动态防回归守卫。

## 2. 技术方案与决策记录
1. **工作流最小权限收敛**
   - `.github/workflows/backend-tests.yml`：补齐顶层 `permissions: { contents: read }`（采用与 `image.yml` 一致的块映射风格）。
   - `.github/workflows/frontend-tests.yml`：补齐顶层 `permissions: { contents: read }`。
   - `.github/workflows/image.yml`：保持既有 `permissions: { contents: read, packages: write }` 不变，确保推送 GHCR 镜像不受影响。
2. **全仓动态 CI 守卫单测（`backend/tests/test_goal843_ci_workflows_guard.py`）**
   - 选定方案：采用 `_discover_all_workflows()` 动态扫描 `.github/workflows/*.yml` 与 `*.yaml`，不写死文件清单，确保未来新增的任何工作流自动纳入最小权限与超时护栏。
   - 权限白名单策略：仅 `image.yml` 允许 `packages: write`，其余全部工作流顶层与 job 级均禁止任何 `write` 权限、禁止缺失 `permissions`、禁止 `write-all` / `read-all` 放宽；同时精确断言 `backend-tests.yml` 与 `frontend-tests.yml` 为 `{"contents": "read"}`、`image.yml` 为 `{"contents": "read", "packages": "write"}`。
   - 超时护栏策略：全仓所有工作流的每一个 job 均必须显式声明 `timeout-minutes`（严格整型且排除 `bool`，范围 `1..30`）。
   - 否决备选：把工作流文件名硬编码为三元组列表。原因：未来新增第 4 个工作流时会静默绕过安全与超时校验。
   - 复用原文件而非另起零散文件：沿用目标描述推荐的 `backend/tests/test_goal843_ci_workflows_guard.py`，集中维护工作流级安全与契约守卫，同时保持既有 3 个 `#843` 用例及 `test_goal849_ci_sharding_and_guardrails.py` 零回退。

## 3. 影响边界与回滚
- 仅改动 `.github/workflows/backend-tests.yml`、`.github/workflows/frontend-tests.yml`、后端单测及文档，不修改站点运行时前后端业务代码、`site.json` 或 `/data/kids.db`。
- 无需重新构建或发布启蒙岛永久站新版本（当前正式站 `https://kids-island.tonglu.ai/` v50 保持不变）。
- 回滚方式：直接 `git revert` 本次 PR 提交即可无副作用恢复。
