# 启蒙岛算术动画小游戏扩展设计说明与决策记录（目标 #686）

## 1. 背景与目标
用户反馈非常喜欢启蒙岛里的数字实物动画小游戏（`count_bond`：点数高亮计数、分堆凑数，几个东西加几个东西等于几），希望在此基础上把 **加（+）、减（-）、乘（×）、除（÷）** 全部用直观生动的实物动画做出来，并往后扩充丰富的递进关卡。

本设计严格遵守 `docs/architecture.md` 核心铁律：
- **全屏游戏级体验**：锁定 `100dvh` 零滚动条，适配 iPad 横屏（1024×768）与竖屏（768×1024），绘本暖色护眼、软糖立体按压手感（热区 ≥ 56px）、Web Audio 0ms 音效、波波陪伴微动效。
- **固定框架 × 参数解耦**：模板不写死任何具体题目或年龄段，全部由 `args.rounds` 经严格 JSON Schema（Draft 2020-12，`additionalProperties: false`）驱动。
- **无 AI 完整游玩**：所有新增关卡接入主舞台选课目录，支持离线连续游玩、真实记分、攒星解锁与错题记录。
- **向后兼容**：完整保留原有 `count` 与 `bond` 题型、DOM `data-testid`、`StageBridge` 协议与全部旧课程/样例。

---

## 2. 模板与动画交互设计（`count_bond`）

在 `templates_src/count_bond.src.html` 中保留 `count` / `bond`，新增 4 种参数驱动的四则运算题型，并内置 8 种童趣实物 SVG 图标（草莓 `strawberry`、香蕉 `banana`、胡萝卜 `carrot`、积木 `block`、小恐龙 `dino`、小鸡 `chick`、饼干 `cookie`、糖果 `candy`），叠加 `kit.js` 原有 16 种图标，形成丰富多样的绘本主题。

| 题型 (`type`) | 参数 | 实物动画与交互 | 答错温和引导 |
|---|---|---|---|
| `count`（兼容保留） | `count`, `choices?`, `item?`, `prompt?` | 点击逐个点亮并显示序号气泡、报数 | 轻晃 + 柔音 + 波波逐个高亮带数 |
| `bond`（兼容保留） | `total`, `given?`, `extra?`, `item?`, `prompt?` | 从篮子点选实物放进右盘凑够总数 | 轻晃 + 实时差额提示 + 逐个高亮核对 |
| `add`（新增：加法） | `a`, `b`, `choices?`, `make_ten?`, `item?`, `item2?`, `prompt?` | 左右两盘实物错峰飞入；点击任意实物逐个点亮报数；点击「合在一起」或触发引导时演示合并动画；`make_ten=true` 且跨 10 时把右盘 `10-a` 个移入左盘亮起「凑成 10」金框再看剩余 | 轻晃 + 柔音 + 自动演示合并（或凑十）并逐个亮起报数 |
| `sub`（新增：减法） | `total`, `take`, `choices?`, `borrow_ten?`, `item?`, `prompt?` | 先展示全部 `total` 个实物（`borrow_ten=true` 且 >10 时以「10 个一组」框展示），随后清晰播放 `take` 个实物划掉并飘入「拿走啦」云朵袋的动画；点击剩余实物逐个点亮点数；支持「再看一次拿走」重播 | 轻晃 + 柔音 + 自动重播拿走动画并逐个点亮剩余实物报数 |
| `mul`（新增：乘法） | `groups`, `per_group`, `choices?`, `layout?` (`plates`/`grid`), `item?`, `prompt?` | 以 `groups` 个盘子（或 `groups` 排阵列）分组呈现每组 `per_group` 个实物；点击任意一组整组点亮并弹出跳数累加标签（如 `2 → 4 → 6`），顶部累加条同步高亮；支持「一组一组数」自动跳数动画 | 轻晃 + 柔音 + 自动按组依次点亮跳数累加演示 |
| `div`（新增：除法） | `total`, `groups`, `choices?`, `item?`, `prompt?` | 顶部大篮展示 `total` 个实物，自动播放「一个一个轮流飞入下方 `groups` 个篮子」的平均分配动画；点击篮内实物逐个点亮点数确认每篮个数；支持「再分一次」重播平分动画 | 轻晃 + 柔音 + 自动重播轮流平分并逐个点亮第 1 篮实物报数 |

### 视口空间预算（iPad 横屏主舞台 iframe 内约 970×515px）
- `.top` 约 40px、`.dock` 约 56px，`.main` 净高约 385px；
- `.prompt`（单行紧凑约 34px）+ `.ops-bar`（等式徽章 + 动画重播按钮 + 计数徽章并排 1 行约 48px）+ 动画主舞台区（约 185~200px，按物品数量动态缩放 `--sz`）+ `.choices`（软糖大按钮，热区 ≥ 60px，约 70px）≈ 360px ≤ 385px，确保横屏（1024×768）与竖屏（768×1024）均 **零滚动条、无遮挡**。

### `stage.act` 联动扩展
- `highlight_steps` / `demo_count` / `show_hint`：在 `add`/`sub`/`mul`/`div` 题型中统一触发对应运算的分步动画演示（合并/凑十、拿走+数剩余、按组跳数、轮流平分+数第一篮）。
- `celebrate` / `reset`：完整沿用。

---

## 3. 模块化关卡加载与 28 关分阶课程包

为与并行开发的 `#687`（`block_maze` 扩展）零冲突：
1. **后端模块化加载（`backend/app/courses.py`）**：
   - `CourseStore.refresh()` 加载 `courses/<pack_id>/course-pack.json` 后，若存在 `courses/<pack_id>/weeks/` 目录，自动按文件名排序合并其中的 `*.json` 章节文件（支持 `{"weeks": [...]}`、`[...]` 或单个 `Week` 对象）。
   - 缓存指纹包含 `course-pack.json` 与 `weeks/*.json` 的所有 `(name, mtime)`，热加载与既有逻辑完全一致。
   - `Pack` 的 `lesson.id` 全局唯一校验与 `domain` 校验覆盖所有合并章节。
2. **安全防泄露（`backend/app/main.py`）**：
   - `_NoCacheDirs` 对 `/courses/` 下所有 `.json` 文件（含 `course-pack.json` 与 `weeks/*.json`）统一返回 404，防止题库/答案通过静态路由暴露。
3. **独立算术关卡包（`courses/island/weeks/arithmetic.json`）**：
   - 不修改 `courses/island/course-pack.json`，使用 `week: 11..16`，避免与 `#687` 的文件或周次号冲突。
   - 共 6 阶 28 关（87 个动画回合）：
     - Week 11「算术岛 ① · 加法闯关」（6 关：5 以内 → 10 以内 → 20 以内凑十法）
     - Week 12「算术岛 ② · 减法闯关」（6 关：5 以内 → 10 以内 → 20 以内退位减）
     - Week 13「算术岛 ③ · 加减混合」（4 关：10 以内混合、分合联动、20 以内进退位）
     - Week 14「算术岛 ④ · 乘法启蒙」（5 关：2/3/4/5 的等量分组与阵列跳数、表内进阶）
     - Week 15「算术岛 ⑤ · 除法启蒙」（4 关：平分 2/3/4/5 份、表内整除进阶）
     - Week 16「算术岛 ⑥ · 四则综合挑战」（3 关：加减乘除混合闯关）

---

## 4. 决策记录

1. **在 `count_bond` 扩展四则运算而非新建独立模板**（否决：新建 `arith_lab.html`）：用户明确称赞“几加几那个数字动画小游戏”并要求在其上把加减乘除都做上；扩展 `count_bond` 既保留一致手感与 `StageBridge` 契约，又 100% 兼容原有 `count`/`bond` 关卡。
2. **新增童趣 SVG 图标与 `cnNum` 内联在 `count_bond.src.html` 而非改 `kit.js`**（否决：修改 `kit.js`）：改 `kit.js` 会导致 `build_templates.py` 重建全部 6 个模板产物，极易与并行目标 `#687` 改动 `templates/block_maze.html` 产生合并冲突；局部封装在 `count_bond.src.html` 实现零冲突，后续如有需要再抽回 `kit.js`。
3. **`CourseStore` 自动合并 `courses/<pack_id>/weeks/*.json`**（否决：把 28 关直接塞进 `course-pack.json`）：避免 `course-pack.json` 膨胀和与 `#687` 的 Git 冲突，且复用现有主舞台选课目录、后端记分与热加载机制。
4. **`test_stage2_e2e.py` 课程卡数量断言改为 `>= 13`**（原为 `== 13`）：保留对原 13 门核心课的覆盖，同时兼容模块化扩充的新关卡。

---

## 5. 回滚方案
删除 `courses/island/weeks/arithmetic.json`、`frontend_tests/test_arithmetic_games.py` 及本设计/验收文档，还原 `templates_src/count_bond.src.html`、`templates/count_bond.html`、`templates/schemas/count_bond.json`、`templates/schemas/examples/count_bond.json`、`backend/app/courses.py`、`backend/app/main.py`、`backend/tests/test_courses.py`、`frontend_tests/test_stage2_e2e.py` 即可完整回退至原状态。
