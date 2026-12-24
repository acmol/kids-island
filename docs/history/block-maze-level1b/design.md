# 启蒙岛积木编程 Level 1B 升级设计文档（`block_maze`，目标 #852 / #790 G-P2-01）

## 1. 目标与定位
作为 `#790` K–G5 补齐游戏路线图 P2 阶段首项（`G-P2-01`），在 100% 向后兼容既有 K–G2 全部 `block_maze` 关卡与交互的基础上，升级 `templates_src/block_maze.src.html` → `templates/block_maze.html` 与确定性解释器，补齐小学 3–5 年级（`grade3`、`grade4`、`grade5`）对标 CSTA Level 1B 的四大图形化积木编程能力。全站编程学科知识点覆盖率由 `8/15 (53.3%)` 提升至 **`15/15 (100.0%)`**，全站实体课由 `803` 课增至 `811` 课（新增 4 周 8 课 24 关），173 KP 图谱零破坏。

## 2. 100% 向后兼容与四大 Level 1B 能力
1. **既有 K–G2 零回归机制**：通过 `isLevel1BRaw` / `is_level1b_level` 精确判定关卡类型；传统 K–G2 关卡维持原有 DOM 结构、`data-testid`、`data-code`、自由拖拽/编辑条与 `flattenProgram` + `simulate` 路径，零侵入。
2. **事件与条件分支（`if` / `ifelse` + 传感器积木）**：支持 `wall_ahead`、`water_ahead`、`wall_or_water`（逻辑或 OR）、`path_ahead`（逻辑非 NOT）、`item_ahead`、`has_key`、`switch_on`、`key_and_door`（逻辑与 AND）、`var_gt_0`、`var_lt_target`、`var_even`、`list_has_more` 传感器条件；配套舞台二维坐标标注（`show_coords`）与执行/单步期间实时条件命中高亮（`✓是` / `✗否`）。
3. **变量与画笔几何（Variable + Pen/Counter）**：支持可视化变量监控面板（`set_var` 设值、`inc_var` 递增、`dec_var` 递减）、按变量值动态循环（`rep_var`）、以及 SVG 画笔轨迹层（`pen_down`/`pen_up` + 紫色虚线目标几何预览 + 翡翠/红错笔迹实时绘制与规范化无向线段集合精确比对）。
4. **列表与批量处理（List / 采集背包）**：支持 `list_push` 将沿途路标徽章（`cell_tokens`）或二维坐标按序写入采集背包并严格校验 `list_target`；支持 `list_step` 按索引顺序读取预设指令或数值列表（`input_list`），驱动机器人批量动作或将长度写入变量结合 `rep_var` 绘图。
5. **自定义函数块与找虫调试（Procedure `F1` & Debug Mode）**：支持「我的积木」自定义函数定义区（`fn-def-box`）与 `fn_call` 复用调用、递归栈深度守卫（`max_call_depth` 防无限递归）；支持 `mode: "debug"` 预置带 Bug 程序（`starter_program` / `starter_fn`）与「单步▶」逐帧调试器。

## 3. 确定性解释器、周号防冲突与安全合规
- 新增 `backend/app/block_maze_level1b.py`（与前端 JS 解释器 100% 同构执行语义），集成至 `generator/validator.py` 与 `tools/block_maze_solver.py`：静态校验白名单与块数上限，沙盒执行校验 `reference_solution` 100% 通关、防死循环步数上限（`max_steps`）、防循环嵌套超深（`max_repeat_depth`）、防无限递归（`max_call_depth`）、以及调试关 `starter_program` 原样执行必失败。
- **周号防冲突**：核实主干 `courses/island/weeks/reading_detective.json` 已占 `101–104`（主干最大周号 104），且并行推进的 `#853` 预留 `105–108`、`#854` 预留 `109–112`，因此本关卡包 `courses/island/weeks/block_maze_g35.json` 选用独立无冲突的 **`113–116`** 段。
- 全模板零外部资源、全部关卡文本使用 `textContent` 防 XSS；所有播报走 `Kit.speak` 委托父窗口 `AudioArbiter`（兼容 `#821`/`#837`/`#847`）；`backend/app/tonglu.py` 与 `site.json` 三处 `system_prompt` 严格字节级一致且 `<= 4000` 字符，`site.json` 4 项 `permissions` + 4 项 `platform_scopes` 零删改。
