# 目标 #797 设计文档：启蒙岛自然拼读魔法岛（`english_phonics_lab` / `G-P0-05`）

> 关联目标：`#797`（源自 `#790` K–G5 综合教学大纲路线图 `G-P0-05`）｜对标底座：`#793` `knowledge_catalog.json` v2.0.0（`domain="english"` K–G2 全部 13 个知识点）

## 1. 设计目标与并行零冲突边界
- **零冲突原则**：不修改 `backend/data/knowledge_catalog.json`、`data/curriculum/master_syllabus.json`、`templates_src/kit.js` 及其他并行课程包文件，通过独立模板 `english_phonics_lab` + 独立课程包 `courses/english/course-pack.json` 实现 100% 增量交付。
- **绘本级四合一动手玩法**（绝非静态选择题）：
  1. `letter_sounds`（字母精灵岛 · K小班–K大班）：英文四线三格字卡 + IPA 自然拼读本音 + 形象绘本图词卡 + 盲听零泄题魔法音球闯关（页面与父窗口字幕双层零泄题）。
  2. `cvc_train`（CVC 拼读小火车 · K大班–G1）：车头 + 首辅音/短元音/尾辅音三节磁吸车厢，支持拖拽（Drag-and-Drop）与点选装车双操作，每装一节实时读音，发车时分段高亮连读合体并展示词义插画。
  3. `magic_e`（Magic-e 魔法棒与二合字母工坊 · G1–G2）：
     - `magic_e`：将闪亮魔法棒 `✨ e` 拖到或点击施法至词尾（如 `cap → cape`、`kit → kite`、`hop → hope`、`cub → cube`），触发短元音变长元音发光变身动画，并紧接盲听长短音对比检验；
     - `digraph_build`：拖拽或点击二合字母/连缀魔法石（`sh/ch/th/ph/wh/ee/oo/bl/st`）嵌进词框空槽合体解码。
  4. `sight_words`（高频词魔法气泡与绘本语境拼句 · G1–G2）：支持盲听戳破 Dolch 高频词气泡（`bubble_catch`）与拖/点高频词补全绘本短句（`sentence_fill`），内置无麦克风纯触控通关与 `#722` 可选开口跟读双通。
- **英语发音与 `#707/#722` 语音通话协调**：
  - 模板托管态统一调用 `Kit.speak(text, "en-US", { userInitiated, essentialPrompt, keepSubtitle })` 经 `stage.demo_speak` 委托父窗口；
  - 扩展 `frontend/app.js`（`handleUserDemoSpeak`）与 `frontend/js/audio.js`（`_executeCoordinatedDemo` / `_fallbackTts`）透传并识别 `lang: "en-US"`，在语音通话中自动执行防回声上行麦门控与 AI 错峰队列；不修改 `templates_src/kit.js`，避免触发全部 13 个既有模板重建。
- **确定性规则引擎与校验闭环**：
  - 新增 `backend/app/phonics_rules.py` 与 `templates/schemas/english_phonics_lab.json`，接入 `generator/validator.py`，对拼读拼写一致性（`onset+vowel+coda == word`、`base+"e" == magic`、`before+digraph+after == word`）、盲听防泄题与 26 字母/5 短元音/Magic-e/二合字母覆盖率做严格校验。
  - 新增按需轻量接口 `GET /api/knowledge/phonics`（1 Mbps 弱网友好，不预载于首屏）。

## 2. 课程体系编排（5 周 24 关，覆盖全部 13 个 K–G2 英语知识点）
| 周次 | 学段 | 关数 | 核心内容 | 映射 `english.*` 知识点 |
|---|---|---|---|---|
| Week 1 | K小班–K中班 | 5 关 | 韵律儿歌具象词 + 26 字母大小写 Aa–Zz 分四组认读 | `rhyme_rhythm`, `basic_concrete_words`, `alphabet_26_forms`, `daily_themes_intro` |
| Week 2 | K大班 | 5 关 | 26 字母自然本音（Jolly Phonics 四组）+ RAZ A–C 绘本句 | `letter_sounds_26`, `raz_ac_picture_reading`, `daily_themes_intro` |
| Week 3 | K大班–G1 | 5 关 | CVC 拼读小火车（短元音 a/e/i/o/u 各 5 词共 25 词） | `phonics_cvc_short_vowels`, `letter_sounds_26` |
| Week 4 | 小学一年级 | 5 关 | Magic-e 魔法棒（a_e / i_e / o_e & u_e）+ Dolch 高频词气泡与交际句 | `phonics_magic_e_long_vowels`, `sight_words_dolch_100`, `starters_speaking_raz_dj` |
| Week 5 | 小学二年级 | 4 关 | 二合字母（sh/ch/th/ph/wh）+ 元音组合/连缀（ee/oo/bl/st）+ There be/Wh- 桥梁拼句 | `phonics_blends_digraphs`, `core_patterns_there_be_can`, `raz_gl_bridge_reading` |

## 3. 决策记录（设计取舍）
- **为何不改 `kit.js` 而在父窗口 `audio.js` + 模板独立回退支持 `en-US`**：`kit.js` 已原生在 `stage.demo_speak` 透传 `lang` 字段；只改 `frontend/app.js` 和 `frontend/js/audio.js` 即可让托管模式 100% 走 `en-US` 语音且零改动既有 13 个模板产物，彻底杜绝并行冲突。
- **为何建独立课程包 `courses/english/` 而非塞入 `courses/island/`**：对齐 `#792` `courses/pinyin/` 的模块化独立课程包架构，选课抽屉按需懒加载 `/api/courses/english/catalog`，首屏 0 字节增量，且与并行 `#796` 完全文件隔离。
