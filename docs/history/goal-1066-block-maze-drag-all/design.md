# 目标 #1066 设计说明：`block_maze` 全容器与全积木统一拖拽引擎

## 1. 问题根因与引入时间线
- **引入 commit**：`49210b9262b2d347ca467ab459f17e63b4e01a75`（PR #53，合入 `2026-12-24 20:45:45 UTC`）。
- **根因**：PR #18（`b6f179c`）实现 `block_maze` 指针拖拽时仅存在 4 类基础积木（`f`/`l`/`r`/`rep`）；PR #53 升级 Level 1B 新增 11 类积木（`rep_var`、`if`、`ifelse`、`set_var`、`inc_var`、`dec_var`、`pen_down`、`pen_up`、`list_push`、`list_step`、`fn_call`）与函数抽屉 `#fn-body` 时仅接了点击插入，漏改拖拽链路，导致三类缺陷：
  1. **拖不进去**：`findDeepestRepAt` 仅认 `b.t === "rep"`、漏判 `rep_var`/`if`/`ifelse`（含 `then`/`else` 双槽）与 `#fn-body`；`commitDrop`、`clearDropVisuals`、`repPathOf` 同样硬编码 `"rep"`；`.blk.compound .rep-ph` 缺少 `pointer-events: none` 与容器 `.drop-hover`/`.drop-invalid` 视觉样式。
  2. **拖不走**：`blkEl` 仅对 `rep` 和 `f/l/r` 绑定 `pointerdown`，所有 Level 1B 已放积木无法拖动重排或拖出撤销。
  3. **调色板拖不动**：调色板仅对 `f/l/r/rep` 绑定 `pointerdown`，其余 11 类积木无法从调色板直接拖入。

## 2. 统一修复方案（`templates_src/block_maze.src.html`）
1. **统一容器/循环/槽位判定抽象**：抽取 `isLoopType(t)`、`isLoopBlock(b)`、`isCompoundType(t)`、`isCompound(b)`、`defaultSlotName(t)`、`containerSlotsOf(b)` 与 `findDeepestContainerSlotAt(list, x, y)`，消除所有散落的 `=== "rep"` 硬编码。
2. **全容器槽位命中与视觉反馈**：
   - `ifelse` 同时记录 `_thenEl` 与 `_elseEl`，`findDeepestContainerSlotAt` 递归命中任意深度 `rep`/`rep_var`/`if`/`ifelse` 的精确子槽；
   - `computeDropTarget` 与 `commitDrop` 同步兼容 `#program` 与 `#fn-body`，`maxBlocks` 统一使用 `totalUsedBlocks()`（跨主程序 + 函数区）；
   - CSS 补齐 `.blk.compound.active/.drop-hover/.drop-invalid/.run-parent`、`.body/.else-body.drop-hover/.drop-invalid`、`.fn-body.drop-hover/.drag-leaving` 及 `.blk.compound .rep-ph{pointer-events:none}`。
3. **程序区 + 调色板全积木统一拖拽**：
   - 调色板全部积木按钮与程序区全部已放积木（含容器与叶子块）统一绑定 `pointerdown -> beginPointerDrag`；
   - `beginPointerDrag` 统一排除内部按钮 `.cnt,.cond-btn,.val-btn,.slot-tail`，全部点击监听补齐 `suppressClickUntil` 防拖拽误触；
   - `canNestInto` 完善跨容器子树循环深度与防自嵌套成环拦截（`containsBlock(blkOrKind, parentBlk)`）；`buildGhost`/`summarizeBlockPreview` 补全全部 1B 积木鬼影预览。
