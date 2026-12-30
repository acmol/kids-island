# 目标 #1082 验收文档：`block_maze` 全容器/全积木契约防复发护栏（BM1~BM8）

## 1. 测试与运行环境约束
- **本项目专属环境**：本地真实 `uvicorn + SQLite + Chromium`（Playwright）与小小AI启蒙岛正式永久站 `https://kids-island.tonglu.ai/`（`site_id: c6a10e8f-ff03-465b-94ca-3adf9a3e682a`，`tier=private`，`KIDS_DB=/data/kids.db`）。
- **严禁事项**：严禁借用同路平台测试环境 `test.simishu.ai`，严禁调用 `acquire_test_env`，严禁重启同路主平台。

## 2. 自动化门禁与验证命令
```bash
# 1. 模板构建一致性校验
python tools/build_templates.py --check

# 2. 本期核心静态契约门禁（BM1~BM8 严格零债务）
python tools/check_block_maze_contract_guardrails.py

# 3. 本期后端单测 + BM1~BM8 逐条反向变异击杀 + 80 关/Level 1B 解释器边界验证
python -m pytest backend/tests/test_goal1082_block_maze_contract_guardrails.py -v

# 4. 本期前端全容器×全积木组合矩阵 + 三视口 + 安全/在线变异击杀 E2E
python -m pytest frontend_tests/test_goal1082_block_maze_container_matrix_e2e.py -v

# 5. 既有 block_maze 全套回归 + 经验/语音全仓静态门禁（含 V25 零等待）
python -m pytest \
  backend/tests/test_goal930_block_maze_visibility_contract.py \
  backend/tests/test_goal1034_block_maze_nested_layout_contract.py \
  backend/tests/test_block_maze_level1b.py \
  backend/tests/test_block_maze_pack.py \
  frontend_tests/test_goal930_block_maze_turn_visibility_e2e.py \
  frontend_tests/test_goal1034_block_maze_nested_display_e2e.py \
  frontend_tests/test_goal1066_block_maze_drag_all_blocks_e2e.py -v
python tools/check_experience_quality_v3_guardrails.py --strict-no-debt
python tools/check_experience_quality_v4_guardrails.py --strict-no-debt
python tools/check_voice_wakeup_v6_guardrails.py
python tools/check_voice_wakeup_v7_guardrails.py --strict-no-debt
```

## 3. 验收核对项
1. `tools/check_block_maze_contract_guardrails.py` 严格 0 blocking 通过并接入 `.github/workflows/backend-tests.yml`；
2. `BM1~BM8` 全部 8 条规则均有真实临时副本反向变异测试，改坏即红灯拦截；
3. 前端矩阵 E2E 在 `352×626`、`390×844`、`1024×768` 三视口下全通过且附脱敏截图，遵守 `V25` 零 `wait_for_timeout`；
4. `templates_src/block_maze.src.html` 3 处残余容器不对称（`rep_var` 嵌套 `data-depth` & `depth-2..4` 配色、全容器统一 `.slot-tail` 尾插 `＋`、`loadLevel` `hasRepeat` 识别 `rep_var`）已修复并与 `templates/block_maze.html` 构建一致；
5. 与 PR #130（`#1069`）源码零重叠（仅构建产物 `manifest.json`/`sw.js` 随 rebase 重建同步）；云端 GitHub Actions（`backend-tests` / `frontend-tests` 4 shard + `e2e-summary` / `image`）全绿。
