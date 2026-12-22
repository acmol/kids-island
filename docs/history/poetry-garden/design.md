# 目标 #796（G-P0-04）古诗词花园与成语寓言互动剧场设计文档

## 1. 需求定位与模块化边界
- 源自 `#790`（`acmol/kids-island#31`）K–G5 补齐路线图 `G-P0-04`，在 `#793`（173 KP 知识图谱底座）之上补齐小学 1–5 年级古诗词、成语寓言与小古文语文核心体验。
- **模块化隔离与主干解冲突**：不修改 `backend/data/knowledge_catalog.json`、`data/curriculum/master_syllabus.json` 与 `courses/island/course-pack.json`，全部 20 节分级关卡通过 `courses/island/weeks/poetry_garden.json`（周号 51–55）由 `CourseStore._merge_week_modules()` 自动加载；在 `#797`（英语自然拼读，`7b72e380`）合入主干后，已同步对齐 `origin/master` 并妥善合并 `director.py`、`main.py`、`test_courses.py`、`validator.py` 4 个共享注册/测试文件，确保 `#797` 自然拼读魔法岛 100% 零回退。

## 2. 通用国风交互模板 `poetry_garden`
- 源文件：`templates_src/poetry_garden.src.html` → `templates/poetry_garden.html`（`tools/build_templates.py --check` 强校验一致）；
- 严格 Schema：`templates/schemas/poetry_garden.json`（Draft 2020-12）+ `templates/schemas/examples/poetry_garden.json`；
- **三大动手国风玩法**：
  1. `poem_canvas`（诗画飞花令 / 意境拼句）：水墨 SVG 场景画卷热区点击解锁题诗（`imagery_explore`）+ 宣纸词块点击拼句与撤回重排（`line_puzzle`）+ 朱砂飞花令牌印章补诗眼（`feihua_eye`）；
  2. `idiom_theater`（成语寓言小剧场 / 古今词义探秘）：2–3 幕绘本分镜故事点击翻演挂成语木匾（`fable_story`）+ 左右双栏古今词义/主题成语互动连线配对（`word_origin_match`）；
  3. `bamboo_scroll`（小古文竹简断句与通译工坊）：竹简逐字间触控缝隙点击落下朱砂断句斜杠 `/` 与漏标/多标精准反馈（`slash_break`）+ 原句关键词安全 DOM 高亮与古今配对（`gloss_pair`）+ 全文朗读与人物思辨（`meaning_quest`）。

## 3. 平台规范对齐
- `#735` Meta：20 节关卡 100% 携带多知识点合法 Meta，覆盖 6 大语文核心 KP（`literacy.poetry_idioms_g12`、`literacy.poetry_idioms_g2`、`literacy.homophone_idiom_g3`、`literacy.classical_chinese_intro_g3`、`literacy.classical_chinese_g4`、`literacy.classical_chinese_g5`）；
- `#737` 懒加载：目录摘要绝不下发单关 `args`，模板按需加载且支持 Gzip + ETag 304；
- `#713`/`#714` 通关与激励：单步仅静默 `Kit.reportState`，整关完成仅上报一次 `lesson.result`；
- `#707`/`#722` 语音防打架与双通：所有朗读按钮以 `{ userInitiated: true }` 委托父窗口错峰播报与上行麦门控，通话静音下自动屏蔽非主动播报；
- 安全防 XSS：全部 `args` 文本严格走 `textContent` / DOM TextNode 创建，绝不拼接 `innerHTML`，零外链资源与零内联事件。

## 4. 关键取舍记录
- **周包归属**：放入 `courses/island/weeks/poetry_garden.json`（周号 51–55），与现有 `life_math.json`（41–44）、`place_value_100.json`（17–20）保持一致，避免新增独立 pack 改动全站 pack 列表断言。
- **断句校验精度**：在 `generator/validator.py` 强制校验 `raw_text` 无标点、`breaks` 索引落在 `[1, len-1]` 且 `punctuated` 去标点后与 `raw_text` 完全一致，彻底杜绝内容错别字与错位断句。
