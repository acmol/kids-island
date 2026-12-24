# 设计与决策记录：修复 image.yml 在 feat 分支误覆写 `:latest` 并消除 frontend-tests.yml PR 双跑（目标 #843）

## 1. 问题根因与引入历史
1. **`.github/workflows/image.yml` 误覆写 `:latest`**
   - 引入提交：`8d60b777106c202816d467580f2a486c6a26e98d`（PR `#1`，2026-12-16 02:15:37Z 合入 `master`）。
   - 根因：`on.push.branches` 同时监听 `master` 与 `"feat/**"`，但 `docker/build-push-action@v6` 的 `with.tags` 静态写死了 `:${{ github.sha }}` 与 `:latest` 两行，导致任何特性分支（哪怕 E2E 失败）每次 push 都会覆盖 GHCR 上的 `ghcr.io/acmol/kids-island-backend:latest`。
2. **`.github/workflows/frontend-tests.yml` PR 同提交双跑 Chromium E2E**
   - 引入提交：`fb07b7ebf7753b2ebfe306d1cc4fa696c7631bb0`（PR `#2`，2026-12-16 10:38:42Z 合入 `master`）。
   - 根因：`on` 同时监听 `push.branches: [master, "feat/**"]` 与 `pull_request:`，而同仓库的 `backend-tests.yml` 仅监听 `push.branches: [master]` 与 `pull_request:`。结果 `feat/**` 分支开 PR 后，每次提交同时触发 `push` 和 `pull_request` 两次完整 Chromium E2E。

## 2. 技术方案与决策记录
1. **`image.yml` 标签解析方案选型**
   - 选定方案：在 `docker/build-push-action@v6` 前增加 `id: meta` 的 `bash` 步骤，直接读取标准环境变量 `${GITHUB_SHA}` 和 `${GITHUB_REF}`；默认仅输出 `ghcr.io/acmol/kids-island-backend:${GITHUB_SHA}`，仅当 `[ "${GITHUB_REF}" = "refs/heads/master" ]` 时追加第二行 `:latest`，写入 `GITHUB_OUTPUT` heredoc 并在日志中明文打印最终 tags 列表。
   - 否决备选：在 `with.tags` 中写复杂单行 `${{ github.ref == 'refs/heads/master' && format(...) || ... }}` 表达式。原因：可读性差、换行转义脆弱、且无法在本地单测里直接真实执行 bash 分支逻辑。
   - 安全考虑：不将 `${{ github.ref }}` 直接插值进 `run:` 脚本文本，全程通过双引号环境变量 `"${GITHUB_REF}"` 与 `printf '%s\n'` 读取，杜绝恶意分支名导致的 GitHub Actions 脚本注入。
2. **`concurrency` 策略**
   - `image.yml`：`group: image-${{ github.ref }}`，`cancel-in-progress: ${{ github.ref != 'refs/heads/master' }}`。特性分支连续 push 时自动取消旧构建省资源，`master` 正式构建永不中断。
   - `frontend-tests.yml`：`group: frontend-tests-${{ github.event.pull_request.number || github.ref }}`，`cancel-in-progress: ${{ github.ref != 'refs/heads/master' }}`。同一 PR 连续更新自动取消旧 E2E，`master` 永不中断。
3. **防回归测试**
   - 新增 `backend/tests/test_goal843_ci_workflows_guard.py`，利用既有 `pyyaml` 依赖解析工作流配置并真实以子进程执行 `image.yml` 的标签解析脚本，覆盖历史故障回放、`master` 正常路径、伪装分支名、恶意注入分支名、`frontend-tests.yml` 与 `backend-tests.yml` 对齐校验。

## 3. 影响边界与回滚
- 仅改动 `.github/workflows/image.yml`、`.github/workflows/frontend-tests.yml`、单测及文档，不涉及线上业务代码、`site.json` 或 `/data/kids.db`，合入 `master` 后无需重新部署线上正式站。
- 如需回滚，直接 `git revert` 本次提交即可恢复原 workflow 文件。
