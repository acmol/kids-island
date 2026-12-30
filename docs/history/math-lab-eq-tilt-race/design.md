# 等式代数天平 420ms 复平定时回调竞态修复设计（目标 #1039）

## 1. 背景与原始 CI 证据
2026-12-30 12:00 CST 例行四仓巡检（Task #3065）发现 `acmol/kids-island` `master@8f6cef82`（PR #106 合入后）触发的 `frontend-tests` Run `#52662305674` 中 `e2e (shard 1/4)`（Job `162973385392`）失败：
- 用例：`frontend_tests/test_math_lab_g35_e2e.py::test_math_lab_g35_five_tools_ipad_landscape_multipath_equation_notify_stars_and_voice_gate`（L175 `_click(fr1, "mlg-eq-num-3")`）
- 报错：`playwright._impl._errors.Error: Locator.scroll_into_view_if_needed: Element is not attached to the DOM`

经查 GitHub Actions 历史记录与 `git blame`：
- **引入提交**：`b7f257d389f9663135160f074dacce133557b721`（PR #42，合入时间 `2026-12-24T14:32:48Z`），首次引入 `templates_src/math_lab_g35.src.html` 与 `frontend_tests/test_math_lab_g35_e2e.py`。
- **历史同类失败时间线**：在 PR #106 合并前已多次在 `master` CI 间歇性出现，包括 `2026-12-29T06:04:18Z`（Run `#52460001500` `master@b18ea0c7`）、`2026-12-29T07:54:32Z`（Run `#52475088465` `master@d22276ba`）及本次 `2026-12-30T02:34:35Z`（Run `#52662305674` `master@8f6cef82`）。

## 2. 根因分析（真实业务竞态缺陷）
在 `templates_src/math_lab_g35.src.html` 的 `renderEquationBalance()` 中：
1. 非法操作分支（如点击「只减左边会怎样？」`mlg-eq-bad-one-side`）在执行 `redrawEq(-9)` 使天平左倾后，第 1458 行调用 `Kit.later(function () { redrawEq(0); }, 420);`，但既未保存 timer 句柄，也未在后续交互时取消该定时器。
2. `redrawEq(0)` 每次执行都会清空并重建全部数字芯片 DOM（`numBar.innerHTML = "";`）与历史芯片（`histRow.innerHTML = "";`）并重复 `reportProgress(...)`。
3. 当真实用户或 E2E 测试在 420ms 内继续点击数字芯片或执行合法等式变换后，旧的 420ms 回调仍会在后台触发 `redrawEq(0)`，将当前 DOM 里的所有 `mlg-eq-num-*` 按钮连根销毁并重建：
   - 对真实用户：若手指/鼠标一次正常 100~140ms 点击跨越 420ms 边界，`mousedown` 落在旧按钮上、`mouseup` 落在重建的新按钮上，点击事件被浏览器完全吞掉；
   - 对 Playwright E2E：当 420ms 到点恰落在 `_click(fr1, "mlg-eq-num-3")` 的 `scroll_into_view_if_needed()` 两帧稳定校验窗口内，立刻抛出 `Element is not attached to the DOM`。

## 3. 核心修复方案
1. **管理并及时取消复平定时器**：在 `renderEquationBalance` 内维护 `tiltTimer` 与 `clearTiltTimer()`，每次进入 `redrawEq()`（涵盖选数、增减、合法操作、撤销、新错误）先取消未触发的旧 `tiltTimer`；同时在 `renderRound()` 开头调用 `Kit.clearTimers()` 并重置 `advancing = false`，杜绝点击「重置实验」或切回合后残留旧定时器串台。
2. **原地轻量化复平天平横梁**：在 `buildBalanceSvg` 为旋转横梁 `<g>` 增加 `data-eq-beam="1"`，420ms 复平回调仅调用 `updateBalanceTilt(0)` 原地设置 `transform="rotate(0 280 82)"`（并在 `!svgWrap.isConnected` 时安全短路），绝不销毁重建 `numBar`/`histRow` 或重复触发 `reportProgress`。
3. **产物与双层回归守卫**：
   - 运行 `python tools/build_templates.py` 重新编译 `templates/math_lab_g35.html`；
   - 在 `frontend_tests/test_math_lab_g35_e2e.py` 新增确定性 E2E 回归测试 `test_math_lab_g35_equation_tilt_reset_preserves_dom_and_clicks`，验证自动复平不销毁 DOM、跨 420ms 边界真实按压点击不被吞、合法操作后 520ms 负向窗口无残留重绘；
   - 在 `backend/tests/test_math_lab_g35.py` 新增契约单测 `test_math_lab_g35_equation_tilt_reset_no_full_redraw_race` 防止代码回退。
