# 目标 #1148 设计与根因复盘：修复加法类关卡（2+1=3 等）点击物品无反应与窄屏遮挡问题

## 1. 用户原话与引入时间线
- **用户原话**（属主 Web 语音转写，Task #17，2027-01-01 10:55 UTC）：
  > 「就是有些关卡里面的时候，我发现点那个就是那个加法，2+1等于3这一类的游戏里面，老是点那个东西的时候，它没反应。你看一看，查一下啥原因，修一下。」
- **引入 commit 与时间线对照**：
  1. `0e5fc2ef697d2aa3752b1adbe84bbab772421411`（PR #3，2026-12-17 13:21:00 +0800）：引入 `count_bond` 的 `bond` 凑数题型，左侧「已有 N」盘物品与右侧虚线「再放」盘均无点击事件，且窄屏竖/横屏下 `.basket` 溢出遮挡「凑好啦」按钮。
  2. `40697b8c63af2881e0ea7d67519e9f231fc68cc9`（PR #5，2026-12-19 02:24:45 +0800）：引入四则算术动画（含 `arith-add-01` 的 `2+1=3` 与 `div`），`.item.fly-l` / `.item.fly-r` / `.item.drop-in` 使用 `animation: ... both` 且永不清理，永久覆写 `.item.lit`、`.item:active` 与 `Kit.hop`（`.hopy`）；中间橙色 `+` 徽章为无点击逻辑的 `<div>`；手机横屏下托盘/选项重叠。
  3. `959701bda93fd57728a230b2bfecdd8580ae4cef`（PR #36，2026-12-23 04:42:27 +0800）：引入 `vertical_add` / `vertical_sub` 竖式小棒工坊，小棒捆 `<button class="stick-bundle">` 与单根小棒无点击反馈，手机横屏下选项/键盘与「凑十捆一捆」重叠遮挡。
  4. `b7f257d389f9663135160f074dacce133557b721`（PR #42，2026-12-24 22:32:48 +0800）：引入 `math_lab_g35` 矩形分配律 `split_add`，覆盖在 `<rect data-part="left/right">` 中心的 `<text>点我算左块</text>` / `<text>点我算右块</text>` 缺少 `pointer-events="none"` 导致直接点文字中心无反应。
  - 以上全部引入 commit 均早于线上站点 v123（2027-01-01 06:58 UTC 部署）与用户 2027-01-01 10:48 UTC 游玩 / 10:55 UTC 反馈时间，时间线严格一致。

## 2. 四类根因与修复方案
1. **CSS `animation-fill-mode: both` 永久锁死点击变换与弹跳反馈（`count_bond` `add` / `div` / `vertical`）**：
   - 将 `.item.fly-l` / `.item.fly-r` / `.item.drop-in` / `.stick-single.borrowed` / `.stick-bundle.pop-in` 改为 `backwards`，新增 `attachEntranceAnim` 与 `clearEntranceAnim`，在 `animationend`（含兜底超时）及用户首次点击时立即移除入场动画类，并显式提升 `.item.hopy,.stick-single.hopy,.stick-bundle.hopy` 优先级。
2. **可交互外观元素补齐点击响应 + 移动端轻滑容错 + 自动演示防冲突**：
   - 新增 `bindTap(el, handler)`：监听 `pointerdown` / `pointerup` / `click`，对移动端/触控 ≤36px 且 ≤650ms 的轻滑抖动自动兜底触发点击（防止浏览器取消 `click` 吞掉幼儿轻点），并用 `lastPointerTapTs` 去重避免重复触发；
   - `loadAdd`：将橙色 `+` 徽章改为 `<button data-testid="add-op-badge">` 绑定合并动画；点击已点亮物品时弹跳并重报数字；演示途中用户手动点击立即调用 `cancelAddDemo(true)` 取消残留定时器并接管计数；用户手动点数播报传 `{ userInitiated: true }`；
   - `loadBond`：左侧「已有 N」盘物品绑定点击弹跳+音效+提示；右侧虚线「再放」盘绑定空白处点击快捷放物及拖放支持；
   - `loadVerticalAdd` / `loadVerticalSub`：新增 `bindStickFeedback` 为小棒捆与单根小棒补齐点击点亮/弹跳/音效反馈。
3. **手机竖屏（`390×844`）与手机横屏（`844×390`）零遮挡紧凑布局**：
   - 收紧竖屏 `bond` 的 `.bondrow`（纵向居中排列）、`.plate`、`.basket` 与苹果尺寸，杜绝苹果覆盖「凑好啦」按钮与 `已有 N` 遮挡题干；
   - 为 `@media (max-height:420px)` 增加覆盖 `add` / `bond` / `sub` / `mul` / `div` / `vertical_add` / `vertical_sub` 的紧凑尺寸与间距规则（保持 `kit-read-btn` 44px 触控热区合规），彻底消除横屏按钮遮挡与出屏。
4. **`math_lab_g35` SVG 文字透传**：
   - 为矩形分配律 `split_add` 左右块 `<text>` 标签统一增加 `pointer-events="none"`。

## 3. 回滚与诊断指引
- 改动全部局限于 `templates_src/count_bond.src.html`、`templates_src/math_lab_g35.src.html` 及编译产物 `templates/count_bond.html`、`templates/math_lab_g35.html`，不涉及数据库迁移或后端 API 协议变更；可随时 `git revert` 并重新发布站点版本回滚。
- 若后续再出现疑似点击无响应，可在 DevTools 控制台抽查：
  - `getComputedStyle(el).animationName` / `transform`（确认无残留 `flyInL`/`flyInR`/`dropIn`）；
  - `document.elementFromPoint(cx, cy)`（确认热区中心无兄弟元素遮挡）。
