# 目标 #723 设计文档：全站小游戏配图全量逐题核对与数物一致修复

## 1. 背景与根因
- 用户反馈 `speak-mix-01`（「魔法数字大声报：六到十」）中，数字 6 配图是一朵 5 瓣花、数字 8 配图是一颗五角星，数字与配图元素数量严重不对应，并要求对全站所有小游戏配图全面核对。
- 根因溯源：
  1. Commit `00d68ff`（PR #10，`2026-12-19 14:43:58 +0800`，v7 `06:52:04Z` 上线）引入 `speak_quest` 模板时，仅支持单 `token` 装饰图标，未按目标数值生成对应数量的可数元素阵列；导致 `speak-mix-01`（6/8/10）、`speak-word-04`（3/5/2）及 `speak-mix-04`（口算大声答）全部仅画 1 个图形，且 `speak-mix-05`「彩虹」错用 `heart:pink`、`speak-mix-02`「泡泡」用实心 `circle:blue`。
  2. Commit `25628ba`（PR #7，`2026-12-19 12:49:37 +0800`）的 `generator/svg_factory.py` 中 `rainbow` 仅画了 6 条色带（缺靛蓝），且外弧略微遮挡标题；`w02-math-count` R3「小红花」配 `flower:pink`。
  3. Commit `0e5fc2e`（PR #3，`2026-12-17 13:21:00 +0800`）与 `25628ba` 中 `kit.js` 仅内置 16 种基础几何/自然图形，导致 `classify_lab` 5 个关卡、`island-tpl-flash`（山）及 `story_theater` 多幕被迫用无关符号替代具体动植物/水果/生活物品（如小鸭子配小鱼、小黄雀配五角星、麻雀配树叶、老鹰配白云、蝙蝠配菱形、小熊配棕爱心）。

## 2. 修复方案
1. **扩充 `templates_src/kit.js` 自包含绘本风矢量 SVG 库（+30 种）**：
   - 新增 `rainbow`（标准 7 色弧）、`bubble`、`mountain`、`bear`、`bird`、`eagle`、`duck`、`cat`、`dog`、`rabbit`、`bat`、`sheep`、`butterfly`、`elephant`、`penguin`、`peach`、`orange`、`pear`、`strawberry`、`grape`、`banana_peel`、`apple_core`、`box`、`bottle`、`newspaper`、`recycle`、`rocket`、`toothbrush`、`paw`、`wing`，零外部依赖并同步补充 `SHAPE_WORDS` 语音词表。
2. **增强 `templates_src/speak_quest.src.html` 与 `templates/schemas/speak_quest.json`**：
   - 新增可选 `visual_count`（1..20）、`visual_expr`（`+` 分组展示、`-` 总数+划去展示）与 `display_text`（口算题展示 `2 + 3 = ?` 不剧透答案）；
   - 增加自动防呆兜底：若 `target` 为 1~20 数字且未显式填 `visual_count`/`visual_expr`，自动按目标数值排布等量可数元素（2×3、2×4、2×5 十格阵等整齐布局）；
   - 所有可数主体标记 `data-countable-item="1"` 并支持孩子轻点逐个亮起计数 `1..N`；同时修复 `night` 主题下浅色卡片文字对比度问题。
3. **全站课程包与静态 SVG 同步修复**：
   - 修复 `courses/island/weeks/speak_quest.json`、`courses/island/course-pack.json`、`templates_src/classify_lab.src.html`、`templates/schemas/examples/classify_lab.json`、`generator/svg_factory.py`（补齐 7 色彩虹并下移防遮挡标题）及 `curriculum/age-4-5.yaml`，重新编译 `templates/*.html` 与 `courses/age-4-5/`。
   - 保持对并行 PR #17（`#720`）的严格隔离：不修改 `island-hanzi*` 与 `speak-energy-*`。
4. **自动化校验与防回归**：
   - 新增 `backend/tests/test_visual_consistency.py`（全仓数字题数物一致 + 全仓 token 注册与语义黑名单 + 七色彩虹 7 弧校验）与 `frontend_tests/test_visual_count_e2e.py`（真实渲染 DOM 计数、零重叠、零溢出、双视口布局、XSS 安全与截图）。
