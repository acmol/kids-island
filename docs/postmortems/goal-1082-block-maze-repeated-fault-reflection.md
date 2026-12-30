# 目标 #1082 深度复盘：为何 `block_maze` 在 14 天内连续发生 3 次回归（`#930` / `#1034` / `#1066`）？

> 复盘对象：项目「小小AI启蒙岛」（`acmol/kids-island`）`repeated_fault_alerts` 告警集群 `topic:block_maze/修复启蒙`（14 天内 3 次真实用户故障：`#930`、`#1034`、`#1066`）。

## 1. 三次故障的完整演化时间线（引入 → 修复 → 次生回归）

| 阶段 / 日期（CST） | 提交 SHA / PR | 目标 | 核心改动与埋雷/暴露经过 |
|---|---|---|---|
| 2026-12-17 13:21 | `0e5fc2e` (#3) | `#648` 初版模板 | **埋雷 ①（`#930` 源头）**：用裸 Unicode `ARROW = { f: "⬆", l: "↰", r: "↱" }` 渲染按钮 + 浅色低对比渐变（WCAG 仅 `1.50~2.20:1`），移动端字体缺失 `↰`/`↱` 变纯色块。 |
| 2026-12-19 03:04 | `4bc6c9d` (#6) | `#687` 扩充 24 关 | **埋雷 ②（`#1034` 源头之一）**：给 `.program` 设紧绷 `max-height: clamp(130px, 29vh, 234px); overflow-y: auto`，在窄矮屏下空间极度局促。 |
| 2026-12-19 21:14 | `b6f179c` (#18) | `#721` 嵌套循环 | **埋雷 ③（`#1066` 架构源头）**：当时只有 1 种容器 `rep` 与 4 种基础积木，拖拽命中（`findDeepestRepAt`）、落点提交（`commitDrop`）、调色板 `pointerdown` 全部硬编码写死只认 `rep` 和旧 4 类积木。 |
| 2026-12-25 04:45 | `49210b9` (#53) | `#852` Level 1B 升级 | **核心裂变点**：一口气把 `block_maze` 扩展到 **15 类积木、4 类容器（`rep`/`rep_var`/`if`/`ifelse`）+ `#fn-body` 函数抽屉**（24 个 G3–G5 进阶关），但未抽取统一容器协议，新 3 类容器与新 11 类积木**全未接入拖拽命中/提交/调色板与程序区 `pointerdown`**。 |
| **2026-12-26 18:55** | `ed80217` (#68) | **故障 1 `#930`** | 属主手机端实测 `w03-coding-maze` 发现左/右转只显色块。修复升级了内联 SVG + 高对比色，但**同时在 `@media (max-width:520px) and (orientation:portrait)` 新增 `.app[data-level1b="1"] .blk { height: 38px }`（特异性 `0,3,0`），无意压扁了特异性仅 `0,2,0` 的 `.blk.rep`/`.blk.compound`（`height: auto`）——亲手埋下故障 2**！ |
| **2026-12-30 08:33** | `4918b1d` (#104) | **故障 2 `#1034`** | 属主在 `maze-g3-cond-01` 搭两层重复嵌套后代码区显示不全（`#930` 引入的特异性压扁 + `4bc6c9d` 紧 `max-height` + `.main` 不可滚 + 标题提示截断）。随后 `#1036`/`#1037` 补齐 `E11~E14` 窄屏视觉防线，但**仍无容器/积木交互契约守卫**。 |
| **2026-12-31 00:59** | `f2aa79f` (#121) | **故障 3 `#1066`** | 属主在 `maze-g4-var-01` 实测把「前进」拖进「重复(steps)次」（`rep_var`）完全拖不进去。修复才补上 `isCompound`/`containerSlotsOf`/`childListsOf` 与全积木拖拽绑定。 |
| **2026-12-31（本次）** | 本 PR | **`#1082` 系统复盘与 BM1~BM8 护栏** | 进一步源码与 Playwright 探测又挖出 3 处残余「`rep` 特权、其他容器遗漏」不对称（`rep_var` 缺 `data-depth`/`depth-2..4` 层级配色、`rep_var`/`if`/`ifelse` 缺 `.slot-tail` 尾插 `＋`、`loadLevel` 提示漏判 `rep_var`），彻底根治并落地 `BM1~BM8` 永久 CI 门禁。 |

---

## 2. 深层根因剖析：为何同类交互连续 3 次踩坑？

### 2.1 架构层面：从“单容器 4 积木”膨胀到“4 容器 15 积木”却缺乏单源契约
1. **容器定义散落多处、出现“特权 `rep` 分裂”**：
   - `rep` 最早存在，所有特性（嵌套拖拽、层级色 `depth-2/3/4`、尾插 `＋` 按钮、提示语 `hasRepeat`）都围绕 `b.t === "rep"` 编写；
   - 后续 Level 1B 扩展 `rep_var`/`if`/`ifelse` 时，每次只改“眼前用得到的那几处”，导致拖拽命中漏掉 `rep_var`/`if`/`ifelse`（`#1066`）、尾插按钮漏掉 `rep_var`/`if`/`ifelse`、嵌套层级配色漏掉 `rep_var`、`loadLevel` 提示漏掉 `rep_var`。
2. **CSS 特异性与复合容器自适应高度缺乏守护**：
   - 修复 `#930` 时为了压缩手机窄屏 Level 1B 积木行高，写了高特异性 `.app[data-level1b="1"] .blk { height: 38px }`，直接覆盖了低特异性 `.blk.rep`/`.blk.compound { height: auto }`，造成“修 A 坏 B”的次生回归（`#1034`）。
3. **跨模板交互范式不统一**：
   - 审计全仓 26 个模板发现，`block_maze` 用 `PointerEvent` 实现统一鼠触拖拽，另有 6 个模板（`count_bond`/`english_phonics_lab`/`english_reader`/`idiom_vocab_arena`/`reading_detective`/`sentence_builder`）使用移动端兼容性脆弱的 HTML5 `draggable="true"`，必须长期强制保留 `click` 点击兜底以防移动端卡死。

### 2.2 测试与护栏层面：三次漏网暴露出的四大盲区
1. **“点击测试”掩盖了“拖拽协议缺失”**：
   - `#852` Level 1B 上线时的 `test_block_maze_level1b_e2e.py` 全部采用「点击调色板积木」搭建程序通关，从未对 `rep_var`/`if`/`ifelse` 执行真实 `mouse/pointer` 拖拽，导致拖拽彻底失效长达 6 天直到属主真机手拖暴露。
2. **既有体验护栏偏重静态几何，缺交互协议门禁**：
   - `#924`/`#979`/`#1036`/`#1046` 构建了完善的视口几何与语音防线（`E1~E17`、`V1~V30`），但针对全仓交互最复杂的积木编程引擎 `block_maze`，缺少专门锁定“容器协议单源、调色板/程序区全积木拖拽绑定、容器 CSS 特异性不压扁、前后端枚举同构”的静态门禁。
3. **缺少全容器×全积木组合矩阵回归**：
   - 过往测试按“单次 bug 的单个关卡”补单点用例，缺乏“把所有容器类型（4 类 5 槽 + 函数区）× 所有积木类型在 3 个视口下放一起压测”的组合矩阵守卫。

---

## 3. 本期落地治理：根治 3 处残余不对称 + 永久 CI 护栏 `BM1~BM8`

### 3.1 消除最后 3 处 `rep` 特权分裂 + 顺手根治 `bridge/sync` 8KB 快照超限 422 隐患
1. **统一尾插按钮 `appendSlotTail`**：Level 1B 非空时，`rep`、`rep_var`、`if`、`ifelse`（`then` & `else`）5 个槽位全部渲染一致的 `＋` 按钮（`rep-tail`/`rep-var-tail`/`if-tail`/`ifelse-then-tail`/`ifelse-else-tail`），且 `pointerdown` 统一豁免 `.slot-tail`。
2. **统一循环容器层级标识**：`rep_var` 与 `rep` 一样输出 `data-depth` 与 `depth-1..4` 样式类，新增 `.blk.rep_var.depth-2/3/4` 高对比渐变（全部两端 WCAG AA ≥ 4.5:1），并纳入窄屏 `@media` `height:auto` 保护列表。
3. **统一 `hasRepeat` 判定**：`loadLevel()` 中同步识别 `repeat` 与 `rep_var`（同步升级 `backend/tests/test_goal922_six_playability_bugs.py` 兼容两类循环）。
4. **验证并对齐前端状态同步 8KB 快照预算保护（`frontend/js/bridge.js`）**：在全量回归 `test_goal1066_block_maze_drag_all_blocks_e2e.py` 时独立捕获复杂积木关多次拖拽后 `bridge/sync` 突破 8192B 上限返回 HTTP 422 的线上隐患；rebase 吸收并行提交 `9cbf981`（PR #124）同位置落地的 `byteLen(snap) > 7600` 分级裁剪逻辑后，全量拖拽回归保持零 422 全绿且 `frontend/` 零越界冲突。

### 3.2 工程级防复发护栏矩阵（`BM1~BM8`）

| 规则 | 守卫目标 | 封闭历史故障 / 盲区 | 落地位置 |
|---|---|---|---|
| `BM1` | 容器单源真源协议（禁回退 `findDeepestRepAt` / 禁拖拽主链路裸写 `=== "rep"`） | `#1066` 拖拽漏判容器 | `tools/check_block_maze_contract_guardrails.py` |
| `BM2` | 调色板全 15 积木 + 程序区全 5 分支统一 `pointerdown` + 全容器 `.slot-tail` 与 `rep_var` 层级 | `#1066` + 本次挖出的容器不对称 | `tools/check_block_maze_contract_guardrails.py` |
| `BM3` | 容器 CSS 特异性防压扁（`.blk{height:Npx}` 后必有同级 `.blk.rep/.blk.compound{height:auto}`）+ 禁狭小 `max-height` + 外层滚动/换行 | `#1034`（含 `#930` 次生回归根因） | `tools/check_block_maze_contract_guardrails.py` |
| `BM4` | 禁脆弱 Unicode 箭头 + 内联 SVG/中文标签 + 全 15 积木与 `rep`/`rep_var` 全深度变体 WCAG ≥ 4.5:1 | `#930` 缺字隐身与低对比 | `tools/check_block_maze_contract_guardrails.py` |
| `BM5` | 前端 `ALL_ALLOW`/`SENSOR_LABEL`/`executeLevel1B` 与后端 `block_maze_level1b.py` 100% 枚举与三重死循环防护同构 | 新增积木/传感器漂移风险 | `tools/check_block_maze_contract_guardrails.py` |
| `BM6` | `templates/block_maze.html` 字节同步 + 全仓 80 关 `allow`/`sensors`/嵌套深度合法性 | 改源忘构建 / 关卡配置漂移 | `tools/check_block_maze_contract_guardrails.py` |
| `BM7` | 跨模板举一反三：凡使用 HTML5 `draggable="true"` 的模板必须有 `click` 点击兜底 | 其他 6 个模板触屏卡死隐患 | `tools/check_block_maze_contract_guardrails.py` |
| `BM8` | 护栏自完备、CI 接线、矩阵 E2E 零 `wait_for_timeout`（兼容 `V25`） | 防护栏退化 / CI 脱钩 | `tools/check_block_maze_contract_guardrails.py` + `.github/workflows/backend-tests.yml` |

### 3.3 与并行目标 `#1069` 的清晰分工
- **`#1069`**：横跨全仓全部非语音/非打字模板的“真实用户点点点/拖拽逐关通关 E2E 覆盖率防线”。
- **`#1082`（本目标）**：`block_maze` 及容器交互引擎的**纵深契约与组合矩阵防线**（静态 AST/CSS/Schema 门禁 `BM1~BM8` + 8 项反向变异单测 + 4 容器 5 槽位 × 15 积木 × 3 视口组合交互矩阵与成环/超深度/XSS/在线变异击杀 E2E），与 PR #130（`#1069`）源码零重叠（仅构建产物 `manifest.json`/`sw.js` 随 rebase 重建同步）、纵横互补。

---

## 4. 面向后续开发的架构防坑红线（永久约定）
1. **新增第 5 类容器积木（如 `while`/`until`）的必经清单**：必须同步更新 `isCompoundType`、`childListsOf`、`containerSlotsOf`、`cloneAst`、`codeOf`、`executeLevel1B`、`blkEl`（含 `pointerdown` + `appendSlotTail` + `b._*El`）、`backend/app/block_maze_level1b.py` 与矩阵 E2E；漏掉任意一环 `BM1/BM2/BM5` 将在 CI 立即红灯阻断。
2. **严禁为任何高优先级媒体查询 `.blk` 设定固定像素 `height` 而不配同级 `.blk.rep, .blk.compound { height: auto }`**：`BM3` 静态解析每个 `@media` 作用域自动阻断。
3. **凡具备拖拽交互的模板，交互验收必须同时跑真实鼠标/触屏指针拖拽与点击路径**，绝不以纯点击通关替代拖拽验收。
