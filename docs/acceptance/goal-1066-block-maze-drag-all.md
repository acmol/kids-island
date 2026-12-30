# 目标 #1066 验收清单：`block_maze` 全容器与全积木统一拖拽修复

## 1. 测试与运行环境
- **唯一正式/测试环境**：小小AI启蒙岛正式永久站 `https://kids-island.tonglu.ai/`（`site_id: c6a10e8f-ff03-465b-94ca-3adf9a3e682a`，`tier=private`，`KIDS_DB=/data/kids.db`；严禁借用 `test.simishu.ai` 或调用 `acquire_test_env`）。

## 2. 自动化验证命令
```bash
# 1. 模板构建一致性校验
python3 tools/build_templates.py --check

# 2. 目标 #1066 全量拖拽 E2E 回归（拖得进 / 拖得走 / 调色板全可拖 / 触屏 / 安全）
python -m pytest frontend_tests/test_goal1066_block_maze_drag_all_blocks_e2e.py -v

# 3. 既有 block_maze 回归（Level 1B + 嵌套编辑 + 多视口排版）
python -m pytest frontend_tests/test_block_maze_level1b_e2e.py frontend_tests/test_block_maze_nested_and_edit.py frontend_tests/test_goal1034_block_maze_nested_display_e2e.py -v

# 4. 后端全量单测与全部静态门禁（含 V25 E2E 零固定等待）
python -m pytest -v
python3 tools/check_voice_wakeup_v6_guardrails.py
```

## 3. 线上发布与零污染验收项
1. 合入 `master` 前 rebase 最新 `origin/master`，重跑 `tools/build_templates.py --check` 与云端全量 CI（`backend-tests` / `frontend-tests` 4 shard + `e2e-summary` / `image`）全绿后 squash 合入并删源分支；
2. 打包 `full` 模式站点包并执行 `tools/verify_site_release.py`（发布前 zip 校验 + 发布后 `site_permissions_view` 4 项 `approved=true` + `Permissions-Policy: microphone=(self)` + 匿名 `/` 与 `/healthz` 返回 302）；
3. 正式站三视口（`352×626`、`390×844`、`1024×768`）改前/改后真实拖拽 `maze-g4-var-01` 并运行通关实拍截图；
4. 隔离临时档案测完删除后，`/data/kids.db` 17 表前后行数与内容 SHA-256 `exact_match` 零污染。
