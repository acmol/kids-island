# `block_maze` 手机端与桌面端积木可见性验收文档（目标 #930）

## 1. 验收范围
- **核心场景**：`w03-coding-maze`（「绕开石头拿星星」，`theme="night"`）在手机竖屏 `390×844` 与桌面 `1280×800` 视口。
- **扩展巡检**：含 `repeat` 关卡（`maze-stage-6`）及 Level 1B 全部 6 类进阶关卡（`maze-g3-cond-01`/`02`、`maze-g4-var-01`、`maze-g4-pen-02`、`maze-g4-list-01`、`maze-g5-list-02`、`maze-g5-fn-01`）。

## 2. 自动化验收条目
1. **静态契约测试**（`backend/tests/test_goal930_block_maze_visibility_contract.py`）：
   - 源码 `templates_src/block_maze.src.html` 与产物 `templates/block_maze.html` 不再包含脆弱字符常量 `↰`/`↱`/`⬆`，且已同步构建一致；
   - 全部 15 类积木背景渐变浅端与深端对 `#ffffff` 的 WCAG 对比度均 ≥ 4.5:1。
2. **Playwright E2E 回归测试**（`frontend_tests/test_goal930_block_maze_turn_visibility_e2e.py`）：
   - `w03-coding-maze` 手机 `390×844` 与桌面 `1280×800` 双视口：托盘/程序区/编辑条均含可见非零内联 `<svg>` + 清晰中文标签（前进/左转/右转、前/左/右）、零脆字符、对比度 ≥ 4.5:1、真实按钮截图像素前景占比 ≥ 8%、K-G2 按钮热区 ≥ 48px、零重叠零溢出，并完成第 1 关交互通关；
   - 全 8 类扩展关卡手机 `390×844` 巡检：高对比、零脆字符、托盘按钮高度整齐（差值 ≤ 4px）、零溢出；
   - 安全与反向变异：XSS 载荷零执行、SVG 零 `on*` 属性；在线破坏 `pal-left`/`pal-right` 退回旧版低对比或纯色块时断言必红拦截。

## 3. 线上真实站点复核步骤（`https://kids-island.tonglu.ai/`）
1. 确认基于最新 `origin/master`（含 `#922` 与 `#925`）的镜像构建完成，使用 `tools/build_site_zip.py` + `tools/verify_site_release.py` 校验站点包；
2. 发布并验证 `site_permissions_view`（4 项权限均 `approved=true`）、`Permissions-Policy: microphone=(self)`、`tier=private` 及 `/data/kids.db` 零污染；
3. 使用 Playwright 以真实登录态打开 `https://kids-island.tonglu.ai/`，分别在 `390×844` 与 `1280×800` 进入 `w03-coding-maze` 截图并执行可见性、SVG、对比度、热区断言。
