# `block_maze` 两层及以上重复嵌套代码区自适应展开与窄屏排版修复设计文档（目标 #1034）

## 1. 背景与根因
2026-12-29T23:48Z（2026-12-30）属主实测 `maze-g3-cond-01`（G3 坐标导航 / Level 1B）时反馈：放两层「重复」嵌套再输入少量积木，代码区框内即显示不全。经修改前真实多视口复现（`352×626`、`390×844`、`1024×768`）与 `git blame` 定位，存在 4 项联动根因：
1. **CSS 选择器优先级压扁复合积木（`ed80217e`，PR #68，2026-12-26）**：`@media (max-width:520px) and (orientation:portrait)` 中 `.app[data-level1b="1"] .blk { height: 38px }` 优先级 `(0,3,0)` 覆盖了 `.blk.rep` / `.blk.if` / `.blk.ifelse` / `.blk.rep_var` 的 `height: auto` `(0,2,0)`，导致所有复合块被锁死 38px 高度，子块溢流、`#program` 坍缩至 `clientHeight=58px`；
2. **全视口 `.program` 与 `.fn-body` 过小 `max-height` 截断（`4bc6c9d1` PR #6 → `b6f179c8` PR #18 → `49210b92` PR #53 → `ed80217e` PR #68）**：竖屏 Level 1B `max-height: 106px`（`.fn-body: 58px`）、通用竖屏 `clamp(108px,17vh,158px)`、iPad 横屏 `clamp(112px,24vh,200px)` / `146px`，两层嵌套立即出现 `scrollHeight > clientHeight` 裁切；
3. **`.main` 不可滚 + `.play` 居中双向溢出**：窄屏下 `.play { height: 100%; justify-content: center }` 超出 `.main` 高度时向上盖住顶栏 `.top`（阻断 `level-dot` 点击）、向下挤出 `.palette`/`.ctrl`；
4. **窄屏 `#badge-text` 与 `#hint` 硬截断**：`.badge` 限 `max-width: 56%` 且 `#badge-text`、`.hint` 均设 `white-space: nowrap; overflow: hidden; text-overflow: ellipsis`。

## 2. 核心修改方案（仅修改 `templates_src/block_maze.src.html` 并重新构建 `templates/block_maze.html`）
1. **恢复复合积木自适应高度**：在 `@media (max-width:520px) and (orientation:portrait)` 中于 `.app[data-level1b="1"] .blk` 之后显式声明 `.app[data-level1b="1"] .blk.rep, .app[data-level1b="1"] .blk.compound { height: auto; min-height: 40px; max-width: 100% }` 及深度块/内体紧凑排版，杜绝优先级压扁与横向溢出；
2. **放开 `.program` 与 `.fn-body` 高度截断**：将全视口 `.program` 与 `.fn-body` 设为 `max-height: none; overflow-y: visible; flex: 0 0 auto`，使两层及以上嵌套积木 100% 完整展开可见（`scrollHeight === clientHeight`）；
3. **`.main` 承接纵向平滑滚动 + 防顶底碰撞**：`.main { overflow-y: auto; overflow-x: hidden; justify-content: flex-start; align-items: center }`，`.play { height: auto; margin: auto 0 }`，`.side` 移除 `max-height: 100%`；内容未超出时保持居中贴屏，内容超出时从顶部向下自然延伸并平滑滚动至 `.palette` 与 `.ctrl`，同时根文档维持 `overflowX = 0`、`overflowY = 0` 兼容全屏无溢出护栏；同步监听 `main` 的 `scroll` 事件联动刷新悬浮编辑条 `.blk-editor` 位置，并在极矮竖屏（`ih < 540`）将地图最小格尺寸下限适度调至 `18px`；
4. **解除窄屏 `#badge-text` 与 `#hint` 硬截断**：移除 `.badge` 的 `max-width: 56%` 限制并允许 `.top` 合理换行与紧凑排版，使 `G3 · 坐标导航 · 1-3 逆时针坐标寻宝` 在 `352×626` / `390×844` 下完整可见；在 `block_maze` 内将 `.hint` 设为 `white-space: normal; overflow: visible; overflow-wrap: anywhere`，完整展示底部引导语而不影响其他模板 `#960` 单行布局。
