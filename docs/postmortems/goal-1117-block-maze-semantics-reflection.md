# 目标 #1117 二期深度复盘：为何首期 `#1082`（`BM1~BM8`）落地后仍发生 `#1113` 到达终点未即时判赢故障？

> 复盘对象：项目「小小AI启蒙岛」（`acmol/kids-island`）`repeated_fault_alerts` 告警集群 `domain=topic:block_maze/修复启蒙`（14 天内 4 次真实用户故障：`#930`、`#1034`、`#1066`、`#1113`；其中 `#1113` 发生在首期反思 `#1082` 合入之后）。

## 1. 四次故障的完整演进与引入时间线（Git 实证）

| 阶段 / 日期（CST） | 提交 SHA / PR | 目标 | 核心改动与埋雷/暴露经过 |
|---|---|---|---|
| 2026-12-17 13:21 | `0e5fc2e` (#3) | `#648` 初版模板 | **埋雷 ①（`#930` 源头）**：采用裸 Unicode 箭头 `↰`/`↱`/`⬆` + 浅色低对比渐变，移动端字体缺字退化为纯色块。 |
| 2026-12-19 03:04 | `4bc6c9d` (#6) | `#687` 扩充 24 关 | **埋雷 ②（`#1034` 源头之一）**：为 `.program` 设置狭小 `max-height: clamp(130px, 29vh, 234px); overflow-y: auto`。 |
| 2026-12-19 21:14 | `b6f179c` (#18) | `#721` 嵌套循环 | **埋雷 ③（`#1066` 源头）**：拖拽命中与落点提交围绕单一容器 `rep` 硬编码。 |
| **2026-12-25 04:45** | `49210b9` (#53) | `#852` Level 1B 升级 | **核心裂变点（同时埋下 `#1066` 与 `#1113`）**：一口气扩展至 15 类积木、4 类容器与 24 个 G3–G5 进阶关；除未统一容器拖拽协议外，还在 `executeLevel1B`（前端）与 `execute_level1b_program`（后端）引入 `has_end_checks = bool(lv.pen_target or lv.var_target is not None or lv.list_target is not None)` 并写死 `if not st.halted and not has_end_checks:`，**无意间把 6 个有终点目标（`require_goal=True`）的 `var_target`/`list_target` 关卡一并禁用了到达终点即时判赢**。 |
| **2026-12-26 18:55** | `ed80217` (#68) | **故障 1 `#930`** | 修复手机端左右转积木缺字显色块；但同步新增高特异性 `.app[data-level1b="1"] .blk { height: 38px }`，无意压扁 `.blk.rep`/`.blk.compound`（亲手埋下 `#1034`）。 |
| **2026-12-30 08:33** | `4918b1d` (#104) | **故障 2 `#1034`** | 修复两层及以上嵌套代码区显示不全及窄屏标题提示截断。 |
| **2026-12-31 00:59** | `f2aa79f` (#121) | **故障 3 `#1066`** | 修复 `rep_var`/`if`/`ifelse` 容器无法拖入与全积木拖拽漏绑。 |
| **2026-12-31 12:25** | `6ee4658` (#126) | **首期反思 `#1082`** | 复盘前 3 次故障并落地 `BM1~BM8` 容器/拖拽/CSS/对比度/静态枚举守卫。 |
| **2026-12-31 23:39** | 属主实测反馈 → `93cce67` (#144) | **故障 4 `#1113`** | 属主/小朋友在 `maze-g4-list-01[1]`（5-2 遇墙拐点自动记录列表）使用嵌套循环写法到达终点时背包已恰好等于 `[北角, 南角]`，因引擎未即时判赢反而继续跑剩余循环体在终点格又执行一次「存背包」写入坐标 `0,2`，变成 `[北角, 南角, 0, 2]` 连错 4 次。经全量 80 关基线探测证实：**`maze-g4-var-01[0..2]` 与 `maze-g4-list-01[0..2]` 共 6 个有终点 Level 1B 关卡全部中招**。PR #144（`93cce67`，2027-01-01 00:22 CST 合入）已同步修复前后端 `allow_early_win` / `allowEarlyWin`。 |

---

## 2. 核心拷问：为何首期 `#1082`（`BM1~BM8`）落地后仍漏掉了 `#1113`？

通过对 `#1082` 的 8 条规则（`BM1~BM8`）、既有后端单测与 `#1069` 全关卡 E2E 的逐项复盘，共定位出 **4 个结构性盲区**：

### 盲区 1：首期护栏只守住了“编辑与外观层（UI/CSS/DOM 协议）”，对“执行引擎运行时语义层”近乎零设防
- `#1082` 的 `BM1~BM4`、`BM6~BM8` 全部聚焦于拖拽命中（`findDeepestContainerSlotAt`）、CSS 特异性防压扁、SVG 与 WCAG 对比度、以及 HTML5 `draggable` 兜底；
- 唯一触及执行器的 `BM5` 仅做**源码静态字符串检查**（验证 `ALL_ALLOW`、`SENSOR_LABEL` 枚举集合和 `"step_limit"`/`"depth_limit"`/`"recursion_limit"` 三个字面量存在），**从未检验执行器状态机真正计算出的状态转移与通关判定语义**。

### 盲区 2：“单一标准解（Golden-Path Only）”测试偏见，完全忽略真实儿童的“过量循环 / 冗余尾步”编程习惯
- 无论是 `#852` 的 `validate_level1b_level` 还是 `#1069` 的全关卡 E2E，每个关卡都只运行了**唯一一条恰好在最后一步踩上终点的精确标准解**（`reference_solution` 或 `solve_best_program`）；
- 真实 4–10 岁小朋友极少精确数出刚好的循环次数，非常自然地会写 `重复×4[...]`（哪怕第 3 轮中途就已到达终点且背包/变量达标）或在到达后拖多了一块前进/转向/存背包积木；
- 因为所有测试从未对“合法正解 + 冗余尾步 / 过量循环迭代”做**前缀单调性（到达即停）不变量校验**，这一潜伏 6 天的缺陷在 80 关全绿的 CI 中毫无察觉。

### 盲区 3：前后端“100% 同构”只靠静态词法声明，缺乏跨 Python 与真实 Chromium JS 的行为差分验证
- `block_maze` 存在两套手写解释器：后端 `backend/app/block_maze_level1b.py`（+ `tools/block_maze_solver.py`）与前端 `templates_src/block_maze.src.html`（`simulate` + `executeLevel1B`）；
- 过往没有任何测试把同一批正向/边界/过量循环/负向 AST 程序同时喂给 Python 解释器与真实 Chromium 里的 JS 解释器并逐字段比对 `(reached, reason, stepsUsed, varVal, bag, drawnEdges)`。

### 盲区 4：Classic 与 Level 1B 两套引擎的“终态契约”未形式化，导致 `has_end_checks` 概念混叠
- Classic `simulate()` 从第一天起就是**到达即停状态机**（`s.x === lv.goal.x && s.y === lv.goal.y && s.mask === lv.allItemsMask` 立即 `return reached: true`）；
- Level 1B 引入无终点的纯画笔关（`require_goal=False` + `pen_target`）时，确实需要等程序跑完再检查是否存在多余画线（`pen_extra`）；
- 但实现时把“是否有 `pen_target`/`var_target`/`list_target`”粗暴等同于“禁止中途判赢”，没有区分两类完全不同的数学契约：
  1. **目标抵达型（`require_goal=True`，占全仓 74/80 关）**：一旦某一步之后全部通关谓词同时为真（到达 `G` ∧ 收集齐 `*` ∧ 满足 `var_target`/`list_target`/`pen_target`），状态机立即进入吸收态 `reached=True`，**后续任何多余指令不得执行、不得破坏已达标终态**；
  2. **程序终态型（`require_goal=False` 且含 `pen_target`，占全仓 6/80 关）**：无物理终点旗帜，必须完整执行完程序后精确校验 `drawn_edges == pen_target`，确保忘抬笔多画线段仍被严格拦截为 `pen_extra`。

---

## 3. 二期自动化防复发护栏落地（`BMS1~BMS6`，与 `#1082` `BM1~BM8` 正交互补）

本目标不重复修改 `#1113`（Task #3314）单点修复代码，而是新增专司执行引擎语义不变量的独立守卫 `tools/check_block_maze_semantics_guardrails.py`（严格零债务，接入 `.github/workflows/backend-tests.yml` CI 必跑）：

| 规则 | 守卫目标 | 封堵的盲区 / 故障 | 执行方式 |
|---|---|---|---|
| `BMS1` | **全量 80 关到达终点即停与前缀单调性**：56 Classic 关 + 18 `require_goal=True` Level 1B 关在正解后追加多余 `f`/`r`/`list_push`/`inc_var`/`dec_var`/`set_var`/双倍程序/末位循环 `n+2`，以及 `#1113` `maze-g4-list-01[1]` 过量循环中途达标场景，必须 100% 在首次达标步数即时停步判赢、终态零污染；同步验证 Classic 56 关与 Level 1B 解释器行为一致 | 彻底封死 `#1113` 及盲区 1/2 | 动态加载待检仓库解释器真实执行全量 80 关 |
| `BMS2` | **纯画笔终态严格性 & 前置未达标禁误放行**：全部 6 个 `require_goal=False` 纯画笔关用 BFS 自动寻路到最近未画合法边落笔续画，必判 `pen_extra`、空程序必判 `pen_mismatch`；全部找虫关 `starter_program` 必败；验证缺收集品/变量不符/列表错序到终点必败，以及“先路过未达标终点→补齐条件→折返终点+多余步骤”在二次达标瞬间判赢 | 防止过度放宽提前判赢引发 `pen_extra` 漏判或前置条件漏检 | 全量 6 关 BFS 负向构造 + 状态机反例执行 |
| `BMS3` | **碰撞/越界/危险障碍/机关与三重资源保护**：越界与实心挡板(`#`/`R`/`T`)非致命 `bonk` 续跑；水洼(`W`)/锁门(`D`)/断桥(`X`)立即致命中断且不执行后续步骤；传送门(`A`/`B`)原子传送；`step_limit`/`depth_limit`(`rep`&`rep_var`)/`recursion_limit`/`var` 钳位 `[-99,99]`/`rep_var(var<=0)` 零次安全跳过 | 覆盖边界条件与死循环安全防线 | 确定性状态机边界矩阵执行 |
| `BMS4` | **前后端解释器语义契约同构**：强检前端 `executeLevel1B` 与后端 `execute_level1b_program` 同步具备 `requireGoal` 门控的 `allowEarlyWin`/`allow_early_win`、Classic `simulate` 步进即时判赢、`checkGoals1B` 与 `_check_goals_met` 五项原因码顺序一致及模板产物字节同步 | 封堵盲区 3/4 静态同构漂移 | AST/源码结构解析 + 字节校验 |
| `BMS5` | **全仓关卡自动发现与 100% 可解性**：动态递归扫描 `courses/**/*.json`（禁硬编码单文件），强检总量 `>= 80` 且 100% 通过求解器/`validate_level1b_level` | 防止新增或重构课程包时静默漏检 | 全仓动态遍历 + 求解校验 |
| `BMS6` | **CI 必跑接线、文档完备与 E2E 零固定等待**：强检 `.github/workflows/backend-tests.yml` 已接线、全部必需文档/单测/E2E 文件存在、且 `#1117` 前端差分 E2E 零 `wait_for_timeout`（兼容 `V25`） | 防止护栏退化或 CI 脱钩 | 工作流与源码自检 |

配套落地两层自动化验证：
1. **后端反向变异单测**（`backend/tests/test_goal1117_block_maze_semantics_guardrails.py`）：对 `BMS1~BMS6` 逐条在隔离临时仓库中注入真实破坏变异（回退 `allow_early_win` 为 `not has_end_checks`、将 `allow_early_win` 误放开为 `True` 破坏 `pen_extra`、破坏水洼中断/递归上限、篡改前端 `checkGoals1B` 优先级、删关/封死地图、拆除 CI 接线或注入 `wait_for_timeout`），逐条验证守卫 100% 红灯击杀；
2. **真浏览器前后端行为差分 E2E**（`frontend_tests/test_goal1117_block_maze_semantics_e2e.py`）：在真实 `uvicorn + SQLite + Playwright Chromium` 中加载真实 `templates/block_maze.html`，横跨 Classic 与 Level 1B 全部 6 类模式运行正向/过量循环/冗余尾步/负向/资源保护共 16+ 组程序，逐字段断言 Python 后端与浏览器 JS 前端 100% 行为一致，并在桌面（`1024×768`）与手机（`390×844`）双视口实测真实点击运行与通关反馈。

---

## 4. 面向后续开发的永久架构红线
1. **任何新增通关谓词（如步数预算、收集顺序、能量值等）必须显式声明归属两类契约之一**：
   - 有终点旗帜（`require_goal=True`）一律服从**到达终点且全谓词满足即刻停步进入吸收态**；
   - 无终点旗帜（`require_goal=False`）必须在 `BMS2` 补齐“达标后追加破坏性操作必拦截”的负向不变式。
2. **任何对 `block_maze` 执行引擎（JS 或 Python）的改动必须同时通过静态同构（`BM5` + `BMS4`）与真浏览器差分执行（`test_goal1117_block_maze_semantics_e2e.py`）**，严禁只改一侧或只测单条精确标准解。
3. **测试积木编程引擎时，必须常态化构造“儿童式非最优解法”**（过量循环、冗余尾步、撞实心挡板借力、先路过未达标终点再折返），防止 Golden-Path Bias 再次掩盖运行时语义缺陷。
