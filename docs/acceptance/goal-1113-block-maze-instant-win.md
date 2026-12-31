# 目标 #1113 验收标准：`block_maze` 到达终点瞬间即时判赢

1. **正例复现（`maze-g4-list-01` 5-2）**：
   - 使用线上真实复现积木 `重复×3[重复×2[前进], 存背包, 右转]`（`R3(R2(F)LPR)`）运行：到达终点 `(0,2)` 第 10 步时背包已为 `["北角", "南角"]`，引擎立即停步判赢，不再执行后续多余的 `list_push`（不混入 `"0,2"`）与 `right`。
   - 循环写多的参考解（如 `重复×9[如果 前方有墙 → [存背包, 右转], 前进]`）同样在到达终点瞬间停步判赢。
2. **正例边界（终点原地补步达标）**：
   - 到达终点时条件尚未满足、但后续在终点格原地执行一步（如 `inc_var` / `dec_var` / `list_push`）后达标，应在补齐条件的那一刻即时停步判赢（不提前误停、也不因再往后的多余步骤判错）。
3. **负例守卫**：
   - 到达终点时背包为空、缺项、错序、缺收集品，仍必须判错（`list_mismatch` / `missing_items`），绝不误判通关。
   - 无终点纯画笔关卡（`require_goal=false`，如 `4-1`/`8-2`）多画线段仍必须判 `pen_extra` 失败，且 `8-2` 找虫 `starter_program` 仍必须失败。
4. **前后端 100% 同构与全量回归**：
   - `templates_src/block_maze.src.html` 编译同步到 `templates/block_maze.html`；
   - `tools/check_block_maze_contract_guardrails.py`（BM1~BM8）全部通过；
   - 后端全部 `pytest` + 前端 `test_block_maze_level1b_e2e.py` + `test_goal1069_all_levels_block_maze.py` 全绿；
   - 反向变异（还原为旧逻辑 `!hasEndChecks`）可稳定击杀新增后端与前端测试。
5. **线上正式站实测与 `#865` 语音无回归**：
   - PR 经云端 CI 全绿合入 `master` 后发布至 `https://kids-island.tonglu.ai/`；
   - 在线上站使用真浏览器（iPad 1024×768 + 手机 390×844）实测 `maze-g4-list-01` 5-2 复现积木通关并截取脱敏截图；
   - 运行 `#865` `scripts/site_voice_e2e_probe.py` 验证全绿无语音回归。
