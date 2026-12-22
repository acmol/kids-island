# 100 以内数感进退位与竖式小棒工坊（#795 / #790 G-P0-03）设计文档

## 一、背景与教学目标
本设计承接 `#790`（PR #31，`b990bce7`）K–G5 综合教学大纲路线图 `G-P0-03`，补齐小学一二年级（G1–G2）在 100 以内数的认识、十进制位值、凑十/破十进退位算理与两位数标准竖式、连加连减混合及趣味竖式谜的教学空白，同时彻底补齐 `knowledge_catalog.json` 中既有的未覆盖数学知识点 `math.add_sub_within_100`。

## 二、架构与零冲突决策记录
1. **升级复用 `count_bond` 模板而非另起新模板**：
   - 保留既有 6 种题型（`count` / `bond` / `add` / `sub` / `mul` / `div`）与全部 37 节既有 `count_bond` 关卡 100% 向后兼容；
   - 不改动 `templates_src/kit.css` 与 `templates_src/kit.js`，对站内其他 9 套模板 0 影响；
   - 通过 `python3 tools/build_templates.py` 内联构建独立自包含 `templates/count_bond.html`，不引用外部 CDN 或 1.5MB 全量 TTF（遵守 `#737` 弱网规范）。
2. **新增独立模块化关卡文件 `courses/island/weeks/place_value_100.json`**：
   - 利用 `CourseStore` 对 `courses/island/weeks/*.json` 的自动合并能力，占用空闲周次 **Week 17–20**（紧接 `arithmetic.json` Week 11–16，早于 `block_maze.json` Week 21），关卡 ID 统一前缀 `pv100-*`；
   - **不修改** `backend/data/knowledge_catalog.json`、`courses/island/weeks/arithmetic.json` 及并行推进中的识字/拼音/生活数学模块，做到多目标并行零文件冲突；
   - 复用既有 81 个权威知识点中的 `math.add_sub_within_100`、`math.number_bond_10`、`math.compare_quantity`、`math.add_within_20_make10`、`math.sub_within_20_borrow`、`math.add_sub_mixed`、`math.add_within_10`、`math.sub_within_10`。

## 三、CPA 四大新增玩法模式（`templates/schemas/count_bond.json`）
| 题型 `rounds[].type` | 子模式 | CPA 教学路径与核心交互 | 联动能力 |
|---|---|---|---|
| `place_value` | `build` / `read` / `compare` | 具象摆小棒（+1捆/+1根、拖拽或点击满十捆一捆、拆一捆成10根）、读两位数、先比十位再比个位 `< = >` | 未满十捆绑规范校验、实时位值计数器、语音读数 |
| `vertical_add` | `digits` / `choices` | 20 以内凑十法与 100 以内两位数加：左侧十位/个位小棒点击「凑十捆一捆（进位 +1）」，右侧标准竖式同步点亮红橙色进位小 `1`，从个位算起填竖式 | 区分个位错/忘加进位 1/十位错，错答自动演示捆绑并记入错题本 |
| `vertical_sub` | `digits` / `choices` | 20 以内破十法与 100 以内两位数减（含整十退位 70−36）：左侧点击「拆一捆借十（退位 ·）」，十位 1 捆拆成 10 根并划去减数，右侧竖式十位上方点亮退位红点 `·` 与辅助数字 | 区分个位错/忘减退位 1/十位错，错答自动演示拆捆 |
| `vertical_puzzle` | `chain` / `mystery` | `chain`：两位数连加/连减/加减混合两步竖式接力；`mystery`：高思/学而思低年段启蒙趣味竖式谜，提供按个位→十位顺序的分步推理提示与唯一解验算 | 全部 3 道竖式谜经后端穷举验证严格唯一解，防前导零 |

## 四、平台规范集成与安全边界
- **`#735` Meta**：14 节新关 100% 配置合法多知识点 `meta`；
- **`#737` 懒加载**：`catalog?view=summary` 零泄漏 `args`，首屏不预载 `count_bond.html`；
- **`#713` / `#714`**：复用 `Kit.Run("count_bond")` 在 `end()` 触发 `lesson.result` → `game-finish-bridge.js` 推送唯一通知并落库记星/错题本；
- **`#707` 语音不打架**：所有朗读走 `Kit.speak` 静默门控，保留 `Kit.VoiceCall` 语音报数/比大小作答；
- **安全**：所有 `title`/`prompt`/`hint` 纯文本渲染防 XSS；`iframe sandbox="allow-scripts"`；`/courses/island/weeks/place_value_100.json` 静态直访返回 404。
