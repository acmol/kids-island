# 目标 #922 设计与根因记录：修复 #918 游戏深审发现的 6 项现网真实体验 Bug

- **关联目标**：`#922` 修复启蒙岛 #918 游戏深审发现的 6 项现网真实体验 Bug 并上线
- **问题来源**：`acmol/kids-island` `master@8859a13` 中 `docs/product/v2-evolution-roadmap.md` §1.3（由目标 `#918` / Task `#2652` 双视口实跑 54 次逐帧审图实证）
- **范围红线**：
  1. 严格仅修此 6 项明确体验 Bug，**不擅自删除或下线 4 个 C 级模板**（`stage_count`、`flash_card`、`story_theater`、`sample_tap` 去留待属主拍板）；
  2. 严格并发避让并行中的 PR #63（目标 `#917` 站点上下文 Push/Pull 与状态推送重构），不触及 `backend/app/*`、`site.json`、`frontend/js/{sdk-context,supai-sdk-bridge,game-finish-bridge}.js`、`frontend/sw.js`；`frontend/app.js` 仅改动 L1753 欢迎语单行，距 PR #63 最近改动区 >110 行，保持 `mergeable_state=clean` 零冲突。

## 1. 6 项 Bug 根因、引入提交与修复方案

| 编号 | 引入提交（SHA / 日期 / 来源） | 根因定位 | 修复方案 |
|---|---|---|---|
| **BUG-01** | `fb07b7eb`（2026-12-16，#647 阶段 2） | `courses/island/course-pack.json:74` 硬编码 `subtitle` 为「小恐龙藏了 5 颗蛋，数一数，点出正确的数字吧！」，开局直接剧透答案 5 | 改为「草窝里藏着几颗恐龙蛋？数一数，点出正确的数字吧！」（与 `island-count-2` 口径一致），保留 `stage_count` 模板可正常游玩；新增静态单测守卫全仓 `stage_count` 无答案剧透 |
| **BUG-02** | `4bc6c9d1`（2026-12-19，#687 / PR #6） | `templates_src/block_maze.src.html:2366` 仅判断 `else if (lv.parBlocks)` 未检查 `lv.allow.indexOf("repeat") >= 0`，导致 L1 第 1 关（仅允许 `forward`）误提示“用‘重复’积木不超过 2 块可拿三星徽章” | 提取 `hasRepeat = lv.allow.indexOf("repeat") >= 0`，仅在 `hasRepeat` 时提示“用‘重复’积木”，无 `repeat` 时动态提示「用不超过 N 块积木通关可拿三星徽章；最多可用 M 块」 |
| **BUG-03** | `f2784f14`（2026-12-23，#791 / PR #33） | `templates_src/hanzi_grade.src.html:118` 在 `@media (max-width:720px)` 设 `.hg-pocket{flex-wrap:nowrap;overflow-x:auto}`，手机竖屏 `390×844` 容器宽 284px 放不下 8 字（307px），第 8 字「土」被右边界裁切 17px（53%） | 移动端 `.hg-pocket` 改为 4 列自适应网格 `grid-template-columns:repeat(4,minmax(0,1fr));overflow-x:visible;`，8 字整齐排为 4×2 两行居中、单字槽放大至 `36px` 高，零裁切零溢出 |
| **BUG-04** | `7b72e380`（2026-12-23，#797 / PR #38） | `templates_src/english_phonics_lab.src.html:399-449` 未按低龄段隐藏国际音标 `c.ipa`，且未区分 `focus === "rhyme"` 整词韵律卡与字母音卡，导致 3–4 岁 `en-k34-rhyme-animals` 展示 `/həˈləʊ/` 及「认识字母精灵 / 听字母名 / 听自然音」 | 新增 `isKStageLesson()`（匹配 K 小/中/大班与幼儿园或 `focus==="rhyme"`）在探索卡与答对弹幕均隐藏 IPA 音标（改用友好节拍提示）；新增 `isRhymeWordLesson()` 适配整词韵律文案与「慢速跟读 / 欢快儿歌节奏」按钮（保留 `data-testid` 兼容） |
| **BUG-05** | `8c695ceb`（2026-12-23，#794 / PR #35） | `templates_src/life_math_studio.src.html:514-522` 点击图形卡片同时执行 `picked[sh] = !picked[sh]` 与 `runExperiment(sh)`，孩子点正方体做斜坡实验就会误留选中状态 | 拆分「实验」与「作答勾选」：点图形卡片仅放上木斜坡与堆叠台做实验并高亮当前观察对象（绝不自动勾选）；斜坡下方新增实验结果选择条 `shape-exp-bar` 与独立按钮 `shape-pick-toggle`（「✓ 选「XX」作答 / 取消选择」），并同步适配 `test_life_math_studio_e2e.py` |
| **BUG-06** | `fb07b7eb`（2026-12-16，#647 欢迎语）+ `17e1304b`（2026-12-25，#864 / PR #57 推荐卡与抽屉居中滚动） | ① `frontend/app.js:1753` 波波欢迎语未随首屏推荐卡更新，仍只催点右上角「选课」；② `frontend/js/lesson-drawer.js:49-56` 将默认激活的第 3 张课程包标签盲目居中滚动，且 `.pack-switcher` 缺 `position:relative`，导致 `scrollLeft=110` 将首标签 `4～5岁12周启蒙课` 左边界半截裁成「蒙课」 | ① 更新首页欢迎语同时引导直接点画面推荐冒险卡或右上角「选课」；② `.pack-switcher` 补充 `position:relative`，`scrollActivePackTabIntoView()` 改为基于 `getBoundingClientRect()` 精确判断：激活标签在首屏可见时保持 `scrollLeft=0`，超视口时按整卡左边界对齐，彻底消除左边界半截裁切 |

## 2. 决策记录（实现层面自主取舍）
- **BUG-03 排版选型**：采用 4 列均分网格（4×2 居中）而非简单横向留白滚动，使 8 个汉字在手机竖屏一眼全览无需盲猜左右滑，且字槽高度从 32px 增至 36px 提升低龄儿童点按容错。
- **BUG-05 解耦交互选型**：采用「点卡片=做实验 + 实验区独立勾选按钮」而非卡片内嵌双热点，避免手机窄屏下卡片面积过小导致误触。
- **BUG-04 兼容策略**：保留 `btn-say-name` / `btn-say-sound` 的 `data-testid` 不变，仅根据模式切换展示文本与朗读语速/文本，确保既有 E2E 零破坏。
