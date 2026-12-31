# 目标 #1113：`block_maze` 到达终点瞬间即时判赢修复设计说明

## 1. 背景与用户原始诉求
- 2026-12-31 15:37–15:40 UTC，属主在启蒙岛正式站游玩《采集背包：有序列表记录》（`maze-g4-list-01` 关卡 5-2 遇墙拐点自动记录列表）时，使用 5 块积木拼出：
  `重复×3 [ 重复×2 [ 前进 ], 存背包, 右转 ]`（`R3(R2(F)LPR)`，符合 `par_blocks=5`）。
- 第 3 轮内循环走完 2 格到达终点 `(0,2)` 的瞬间，背包列表已经等于目标 `["北角", "南角"]`，所有通关条件均已满足；但引擎继续执行外循环剩余的 `存背包` 与 `右转`，在无路标终点格存入坐标 `"0,2"`，导致背包变为 `["北角", "南角", "0,2"]` 并被判 `list_mismatch`（连错 4 次）。
- 用户原话（Task #3194）：
  - "我到终点的时刻是满足条件的呀"
  - "到终点的时候就应该去触发判定了呀。"

## 2. 根因分析与引入提交
- **引入提交**：`49210b9262b2d347ca467ab459f17e63b4e01a75`（PR #53, `2026-12-24T20:45:45Z` 合入）。
- **缺陷代码**：
  - 前端 `templates_src/block_maze.src.html`（L851, L992）与同构后端 `backend/app/block_maze_level1b.py`（L477, L657）定义了：
    `hasEndChecks = !!(lv.penTarget.length || lv.varTarget || lv.listTarget)`
    并在每步执行后仅当 `!hasEndChecks` 时才调用 `checkGoals1B(st)` 触发即时判赢。
  - 传统迷宫解释器（`simulate()`）原本在到达终点且收齐收集品时即立即停步判赢；Level 1B 为了防止无终点纯画笔关（`require_goal=false`）在多画线段前误判通过，一刀切地对所有带 `list_target` / `var_target` / `pen_target` 的关卡禁用了逐步判赢，连带有明确终点目标（`require_goal=true`）的关卡也误禁了。

## 3. 修复方案
- **核心语义调整（前后端 100% 同构）**：
  - 前端 `templates_src/block_maze.src.html`：
    ```js
    var hasEndChecks = !!(lv.penTarget.length || lv.varTarget || lv.listTarget);
    var allowEarlyWin = !hasEndChecks || lv.requireGoal;
    ```
    在 `runList` 每条语句执行完成后：
    ```js
    if (!st.halted && allowEarlyWin) {
      var chk = checkGoals1B(st);
      if (chk.ok) { st.halted = true; st.haltReason = "reached"; return; }
    }
    ```
  - 后端 `backend/app/block_maze_level1b.py`：
    ```python
    has_end_checks = bool(lv.pen_target or lv.var_target is not None or lv.list_target is not None)
    allow_early_win = (not has_end_checks) or lv.require_goal
    ```
    在 `_run_list` 每条语句执行完成后：
    ```python
    if not st.halted and allow_early_win:
        ok_now, _ = _check_goals_met(lv, st)
        if ok_now:
            st.halted = True
            st.halt_reason = "reached"
            return
    ```
- **全场景边界正确性保证**：
  1. **有终点且到达终点瞬间已达标**（如 `maze-g4-list-01` 5-2/5-3 后续有循环尾巴 `list_push` / `r` / `f`）：立即 `halted=true, haltReason="reached"`，trace 截断在达标这一步，动画在终点格立即停步并触发通关动画与落库记星；
  2. **有终点但到达终点那一刻尚未达标**（如背包缺项/顺序不对/缺星星/缺钥匙，或 `3-2`/`3-3` 需要先到终点再原地 `inc_var`/`dec_var`，或未来终点格本身带路标需原地 `list_push`）：`checkGoals1B(st).ok === false`，不会误判通关，继续执行后续指令——若后续在终点原地补齐条件则在补齐那一刻立即判赢，若跑完仍未达标则照常判错；
  3. **无终点纯画笔关卡**（`require_goal=false`，如 `4-1`/`4-2`/`4-3`/`6-3`/`7-2`/`8-2`）：`allowEarlyWin === false`，必须完整执行全部积木后再精确校验画笔边集，防止多画线段（`pen_extra`）或 `8-2` 调试关 `starter_program` 被提前放行。
- **防复发静态门禁加固**：在 `tools/check_block_maze_contract_guardrails.py` 的 BM5 前后端同构校验中新增对 `allowEarlyWin` / `allow_early_win` 同构签名的检查。

## 4. 回滚方案
- 仅改动 `templates_src/block_maze.src.html`（及重新编译的 `templates/block_maze.html`）、`backend/app/block_maze_level1b.py` 与对应测试/门禁；如需回滚，`git revert <commit>` 并重新发布站点版本（或使用 `rollback_site` 回滚至 `v120`）即可 100% 恢复，零数据库结构变更。
