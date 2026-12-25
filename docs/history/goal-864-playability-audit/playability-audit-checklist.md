# 启蒙岛全站可玩性体检清单（目标 #864）

- **巡检日期**：2026-12-24 / 2026-12-25
- **测试环境**：本地真实 `uvicorn backend.app.main:app_factory` + 独立临时 SQLite + Playwright 无头 Chromium
- **测试视口**：iPad 横屏 `1024×768` + 手机竖屏 `390×844` 双视口
- **巡检范围**：首页首屏引导、顶部导航栏、选课抽屉、`site-sdk` 慢载/冷启动衔接、以及 `templates/` 全部 **25 类游戏模板** 逐类真实加载与交互实测（非仅 HTTP 200）。

---

## 一、首页、选课抽屉与初始化链路体检

| 区域 | iPad 1024×768（改前） | 手机 390×844（改前） | 分级 | 本轮修复与改后结果 |
|---|---|---|---|---|
| 顶部导航栏 | 正常（通话开 / 换装 / 选课 / 家长） | **P0 遮挡 + 入口失踪**：绿色通话按钮压住左上角「小小AI启蒙岛 / 小探险家」；「选课」文字被隐藏仅剩无标签书本图标 | **P0 (B1)** | **已修**：`.brand`/`.brand-name` 截断防溢出，手机顶栏按钮紧凑排版且保留 `#btn-lessons`「选课」标签；改后双视口零压字、零横向溢出 |
| 首屏主舞台 | 仅有波波与「点一点波波，和我打招呼」，零直接开玩按钮 | 同左，且底部引导语被截断成「点一点右上角的『选…」，新手完全不知如何开玩 | **P0 (B2)** | **已修**：伙伴态首页新增「点一下马上开玩」3 张精选一键开玩卡片 +「全部课程 →」入口，1 次点击直入游戏；游戏进行中自动卸载零占位 |
| `site-sdk` 初始化 | 慢载 3s 时首屏被锁死 `3342ms` | 同左（线上助手冷启动时可卡死 `boot-overlay` 10–20s 无法点击任何关卡） | **P0 (B4)** | **已修**：`boot()` 先隐藏 `boot-overlay` 并置 `ready=true` 实现打开即玩，`supaiSdk.init()` 转后台异步预热 + 8s 脚本加载超时护栏 |
| 选课抽屉 | 默认 `island` 包 359 课 + 75 周次（滚高 35,670px），无难度快筛/搜索 | 同左（滚高 48,723px），且当前激活「体验课」Tab 滚出右边界不可见 | **P1 (B5)** | **已修**：新增关键词搜索框（纯文本匹配防 XSS）+ `L1 启蒙 / L2 进阶 / L3 挑战` 一键难度快筛 + 抽屉显影后自动将当前激活课程包滚入视口居中 |

---

## 二、全部 25 类游戏模板双视口真玩巡检矩阵

| # | 模板 ID | 抽检真实关卡 | iPad 1024×768 | 手机 390×844（改前） | 分级 | 本轮修复与改后验证 |
|---|---|---|---|---|---|---|
| 1 | `ai_theater` | `age-4-5/w03-story-ai` | 927ms，按钮可点，互动正常 | 782ms，布局与按钮正常 | 通过 | 零缺陷（仅受外层顶栏 B1 影响，B1 已修） |
| 2 | `block_maze` | `age-4-5/w01-coding-maze` | 757ms，真拖/点积木通关 L1 | 708ms，布局与按钮正常 | 通过 | 零缺陷 |
| 3 | `classify_lab` | `age-4-5/w04-coding-classify` | 629ms，正常 | 顶部「教一教 1/4」压徽章，底部「AI的小脑袋」压住 `#hint` | **P1 (B9)** | **已修**：竖屏改为紧凑可滚容器，改后零重叠 |
| 4 | `count_bond` | `age-4-5/w01-math-count` | 683ms，正常 | 617ms，布局清晰正常 | 通过 | 零缺陷 |
| 5 | `data_chart_lab` | `island/dcl-g2-chart-01` | 688ms，正常 | 640ms，布局清晰正常 | 通过 | 零缺陷 |
| 6 | `english_phonics_lab` | `english/en-k34-rhyme-animals` | 645ms，正常 | 底部 5 个单词胶囊被压在 `#hint` 下方不可见 | **P1 (B7)** | **已修**：压缩竖屏字卡与图标高度，5 胶囊全部露出在卡片内 |
| 7 | `english_reader` | `island/er-g1-01` | 677ms，正常 | 630ms，视觉正常（长句内滚区可滚） | 通过 | 零缺陷 |
| 8 | `flash_card` | `age-4-5/w01-literacy-flash` | 571ms，正常 | 绿色「下一个」压住 `#hint`，「象形图画」压住「日 rì」 | **P1 (B10)** | **已修**：紧凑竖屏字卡尺寸与边距，双重叠彻底消除 |
| 9 | `geometry_sandbox` | `island/geo-g3-area-01` | 689ms，正常 | 652ms，布局清晰正常 | 通过 | 零缺陷 |
| 10 | `hanzi_grade` | `hanzi-curriculum/hanzi-preschool_4_5-u01` | 635ms，正常 | 584ms，布局清晰正常 | 通过 | 零缺陷 |
| 11 | `hanzi_magic` | `age-4-5/w01-literacy-magic` | 674ms，正常 | `.hm-board` `overflow:hidden` 导致魔法字袋 6 按钮裁切并压在 `#hint` 后 | **P1 (B6)** | **已修**：竖屏卡片可滚 + 紧凑排版，6 格魔法字袋全部清晰可点 |
| 12 | `idiom_vocab_arena` | `island/iva-g2-pinyin-01` | 706ms，正常 | 600ms，布局清晰正常 | 通过 | 零缺陷 |
| 13 | `life_math_studio` | `island/lm-shapes3d-01` | 656ms，正常 | 639ms，布局清晰正常 | 通过 | 零缺陷 |
| 14 | `math_lab_g35` | `island/mlg-g3-frac-01` | 683ms，正常 | 564ms，布局清晰正常 | 通过 | 零缺陷 |
| 15 | `pattern_strip` | `age-4-5/w04-math-pattern` | 751ms，正常 | 624ms，布局清晰正常 | 通过 | 零缺陷 |
| 16 | `pinyin_magic` | `pinyin/pinyin-s1-aoe` | 671ms，正常 | `.pm-board` `overflow:hidden` 导致底部 `a o e` 切换栏被腰斩一半 | **P1 (B8)** | **已修**：竖屏卡片可滚 + 紧凑排版，`a o e` 全部完整可见 |
| 17 | `poetry_garden` | `island/pg-g1-poem-01` | 602ms，正常 | 621ms，布局清晰正常 | 通过 | 零缺陷 |
| 18 | `reading_detective` | `island/rd-g3-predict-01` | 652ms，正常 | 623ms，布局清晰正常 | 通过 | 零缺陷 |
| 19 | `sample_tap` | `sample/sample-math-1` | 554ms，真点 5 次通关+3星 | 548ms，正常 | 通过 | 零缺陷（`#713/#714` 已验） |
| 20 | `science_lab` | `age-4-5/w01-science-lab` | 639ms，正常 | 641ms，布局清晰正常 | 通过 | 零缺陷 |
| 21 | `sentence_builder` | `island/sb-g1-train-01` | 658ms，正常 | 645ms，布局清晰正常 | 通过 | 零缺陷 |
| 22 | `speak_quest` | `island/speak-word-01` | 657ms，正常 | 「听波波示范」「家长确认已念对」按钮直接压在 `#hint` 上 | **P1 (B11)** | **已修**：紧凑竖屏卡片与语音球尺寸，按钮与 `#hint` 分离清晰 |
| 23 | `stage_count` | `island/island-count` | 581ms，通关+3星 | **横向溢出 54px + 3 按钮裁切**，左边蛋切半、答案 `6` 切出屏 | **P0 (B3)** | **已修**：补齐竖屏 `flex-direction: column` 响应式排版，手机端真点通关+3星 + `#713` 回调正常 |
| 24 | `story_theater` | 官方示例《小熊过河》 | 551ms，正常 | 555ms，布局清晰正常 | 通过 | 零缺陷（P2 建议见下） |
| 25 | `word_problem_atelier` | `island/wpa-k56-queue-01` | 706ms，正常 | 底部 3 个答题按钮被切边在绿卡下方只露圆角 | **P1 (B12)** | **已修**：紧凑竖屏 `.wpa-arena` 弹性高度，3 个答题按钮完整可见 |

---

## 三、P2 后续体验演进建议（留给主控按需续派）
1. **`story_theater` 纳入精选课程包**：目前 25 类模板中仅 `story_theater` 在现有课程包中引用数为 0（仅存在于 `templates/schemas/examples/story_theater.json`），建议后续在 `age-4-5` 或 `island` 中加入 3–5 节交互式分支绘本故事课。
2. **默认 `island` 体验包按年级分栏**：`island` 包当前累积了 74 周 / 359 课（涵盖幼儿园到五年级），本轮已加关键词搜索与 L1/L2/L3 难度快筛；后续可进一步在后端目录增加明确 `grade`（K / G1 / G2 / G3 / G4 / G5）标签以支持家长一键按孩子年级锁定课表。
3. **小按钮触控热区精修**：`data_chart_lab`、`english_reader`、`hanzi_grade`、`science_lab` 等高年级实验台有少量辅助小按钮宽度/高度在 28–31px 区间，后续可统一补足透明热区或 `min-height: 36px` 进一步提升平板与手机指尖容错。
4. **本地独立开发态 404 降噪**：本地无同路反代时 `/_supai/voice-call/info` 会固定返回 2 条预期 404（当前被 15+ 个既有 E2E 用例主动拦截验证）；可在后续统一封装本地探测开关并同步更新测试断言。
