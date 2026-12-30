# 目标 #1065：`science_lab` 与同类两步式实验模板「问题—答案紧邻同框」布局重构

## 背景与用户原话
> 来源：2026-12-30 16:10 UTC（Task #2100 转达，属主实时语音通话反馈）
> 「而且我觉得这个嗯你当前的这个嗯这个展示形式我觉得是有点问题的。它最上面是问题。 然后呢，中间是那个点亮圆盘，下面是答案。 我觉得这个问题和答案离那么远就很奇怪。看半天我才能看明白那个答案是，原来是跟上面问题相关的。」

## 根因分析
1. `science_lab`（覆盖全部 8 大 G3-G5 实验台共 48 关，含 `body-g3-life-02`《蝗虫、青蛙与鸟兽：多元生命周期》）此前将 `.phys-prompt` 放在最顶部 `.phys-top`，中间放置 `.phys-stage`（点亮圆盘/实验图）与 `.phys-ctrl-box`，最底端才是 `.phys-quiz`（且横屏 `.phys-panel` 使用 `justify-content: space-between` 拉出 225px 空白），导致问题与答案在三视口被拉远 **255~476 px**。
2. 全仓 23 个模板审计发现，另有 4 个同类两步式实验模板（`data_chart_lab`、`geometry_sandbox`、`math_lab_g35`、`word_problem_atelier`）也存在完全相同的“顶栏 `prompt` — 中间大白板 `arena` — 底栏 `answer-box`”结构，问答间距达 **222~504 px**。

## 改动方案
- **`science_lab.src.html`**：
  - 将 `.phys-prompt` 与 `.phys-quiz` 合并进统一的暖色圆角问答卡片 `.phys-qa-card`（`data-testid="phys-qa-card"`），解锁后整卡切换翠绿高亮边框；
  - `.phys-top` 瘦身为精简实验进度与状态芯片条；`.phys-panel` 取消 `space-between` 巨幅留白改为紧凑顺序排布；
  - 横屏（`1024×768`）左列独占高大实验舞台（满足 `#960` SVG ≥ 380px），右列为「动手操作卡 + 紧邻问答同框卡」；竖屏（`390×844` / `352×626`）上方为紧凑实验舞台（满足 `#960` SVG ≥ 180px 与 `#1037` 窄矮屏零纵裁），紧接下方为「动手操作卡 + 紧邻问答同框卡」，问题底边到答题区顶边距离从 255~476px 压缩至 **≤ 12px**。
- **`data_chart_lab` / `geometry_sandbox` / `math_lab_g35` / `word_problem_atelier`**：
  - 将 `prompt` 移入 `answer-box` 顶部紧邻选项；横屏（`≥ 760px`）左右分区（左教具右问答卡），竖屏紧凑上下成对，问答间距从 222~504px 压缩至 **≤ 40px**。
- 全部 100% 保留既有 `data-testid`、`#1061` 触控与字幕基线、`#960` 主体可读基线、`#1037` 窄屏滚动契约及纯文本 XSS 防护。
