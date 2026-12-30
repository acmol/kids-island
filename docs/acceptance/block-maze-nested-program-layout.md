# `block_maze` 多层重复嵌套代码区完整展示与窄屏排版验收文档（目标 #1034）

## 1. 验收范围
- **用户原话核心场景**：`maze-g3-cond-01`（含 `1-3 逆时针坐标寻宝`）及旧版嵌套关 `maze-stage-6`（含 `6-4 双循环大回廊`）在窄屏 `352×626`、手机 `390×844`、iPad 横屏 `1024×768` 下搭建两层重复嵌套 + 多块动作/条件积木。
- **扩展嵌套场景**：`maze-g5-fn-01`（函数抽屉 `.fn-body` 两层重复嵌套）、`maze-g4-var-01`（变量重复 `rep_var` 嵌套）。

## 2. 自动化验收条目
1. **静态/契约测试（`backend/tests/test_goal1034_block_maze_nested_layout_contract.py`）**：
   - `.program` 与 `.fn-body` 不得设狭小固定/vh `max-height` 或 `overflow-y:auto`；
   - `@media (max-width:520px) and (orientation:portrait)` 中复合积木 `.blk.rep`/`.blk.compound` 在 `.app[data-level1b="1"] .blk` 之后显式保持 `height:auto`；
   - `.main` 配置 `overflow-y:auto; overflow-x:hidden`，`.play` 配置 `height:auto`，`#badge-text` 与 `.hint` 允许完整展示不硬截断；
   - `templates/block_maze.html` 与 `templates_src/block_maze.src.html` 构建一致。
2. **Playwright 多视口回归 E2E（`frontend_tests/test_goal1034_block_maze_nested_display_e2e.py`）**：
   - `352×626`、`390×844`、`1024×768` 三视口下：`#program` 满足 `scrollHeight <= clientHeight + 2`、全部嵌套积木 `clippedBottom == 0` 且 `clippedRight == 0`、外层复合块不被压扁、`docOverflowX == 0`、`docOverflowY == 0`、`#badge-text` 与 `#hint` 零截断；
   - 下方积木盘、撤回、清空、出发按钮均可真实点击并正常执行；
   - 安全与反向变异：XSS 载荷零执行；向真实 iframe 注入旧版 `max-height:106px` + `.blk{height:38px}` 或旧版 `#badge-text`/`#hint` 截断样式后，审计函数必定红灯击杀。
3. **既有回归守卫全绿**：
   - `test_block_maze_level1b_e2e.py`、`test_block_maze_nested_and_edit.py`、`test_goal930_block_maze_turn_visibility_e2e.py`、`test_goal924_mobile_viewport_guard_e2e.py` 及全仓 7 项静态护栏全部通过。

## 3. 正式永久站隔离活体复核（`https://kids-island.tonglu.ai/`）
1. 合入 `acmol/kids-island` `master` 且 GitHub Actions 全部 CI（含镜像构建）全绿后，经 `tools/build_site_zip.py` 与 `tools/verify_site_release.py` 打包校验，使用 `publish_site` + `save_site` 上线正式站；
2. 复核 `site_permissions_view`（4 项权限全部 `approved=true`）、响应头 `Permissions-Policy: microphone=(self)`、匿名访问 302 私有门禁与 `/data/kids.db` 完好；
3. 以隔离会话登录正式站，在 `352×626`、`390×844`、`1024×768` 真浏览器实测 `maze-g3-cond-01 L3` 两层嵌套并截脱敏图留证，验证 0 console/pageerror、0 4xx/5xx、0 overflowX。
