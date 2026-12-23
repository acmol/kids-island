# 目标 #800（G-P1-01）句型语法医院与词块造句火车设计文档

## 1. 需求定位与模块化边界
- 源自已完成目标 `#790`（`acmol/kids-island#31`）K–G5 补齐路线图 **`G-P1-01`**，继全部 5 项 P0 目标（`#793`–`#797`，正式站 v34、全站 635 关）合入上线后，顺次启动 P1 阶段首项，补齐小学 1–5 年级句型组装、标点停顿语气、把/被字句与陈述/反问转换、8 类复句关联词及 6 类常见病句修改互动体验。
- **模块化隔离与零回退**：不修改 `backend/data/knowledge_catalog.json`、`data/curriculum/master_syllabus.json` 与 `courses/island/course-pack.json`，全部 20 节分层关卡（80 道原创互动题）通过 `courses/island/weeks/sentence_builder.json`（周号 61–65）由 `CourseStore._merge_week_modules()` 自动加载；100% 保留既有 635 关及全部历史模板零回退，严禁触碰 `/data/kids.db`。

## 2. 通用国风火车站 × 语法小医院交互模板 `sentence_builder`
- 源文件：`templates_src/sentence_builder.src.html` → `templates/sentence_builder.html`（`tools/build_templates.py --check` 强校验源码与产物一致）；
- 严格 Schema：`templates/schemas/sentence_builder.json`（Draft 2020-12）+ 示例 `templates/schemas/examples/sentence_builder.json`；
- **四大动手语法玩法（全部支持点击 + 拖拽双模式触控交互，拒绝枯燥纯选择题）**：
  1. `train_compose`（词块造句火车 · G1–G3/G5）：蒸汽火车头 + 铁轨车厢连接槽，支持语义角色色标、多合法语序 `accepted_orders`、干扰词块专属错因 `why_wrong`、扩句/缩句原句对比与比喻/拟人/排比/说明方法修辞徽章，拼对后触发汽笛音效与发车平移动画；
  2. `punctuation_signal`（标点信号灯工坊 · G1–G4）：内置动态红/黄/蓝/橙/紫/绿信号灯塔，拖放/点击安装 `，。？！：“”、；` 标点即时点亮对应语气灯并解释停顿作用，错位给出针对性语气纠偏；
  3. `track_switch`（把/被字句与关联词变轨器 · G2–G5）：
     - `transform_switch`：先拨动铁路道岔开关（把/被字轨、陈述/反问轨），再将变轨后词块车厢按新语序挂接上轨；
     - `conjunction_bridge`：左右双栏铺设成对关联词桥板，内置 8 类复句家族表与自定义 `mismatch_feedback`，精准拦截跨家族混搭（如“虽然…所以…”“因为…但是…”“只有…就…”）并即时解释原因；
  4. `sentence_clinic`（病句小医院 · G3–G5）：两步真实问诊手术流程——先从器械盒挑选「＋ 增 / ✕ 删 / ⇄ 调 / ↻ 换」修改符号（错选器械立即提示病因方向），再直接在病句词块上剪除多余词、补全缺口词、对调颠倒词或从药箱换掉不当搭配词，康复后展示完整病历对比卡。

## 3. 平台规范与安全对齐
- `#735` Meta：20 节关卡 100% 携带多知识点合法 Meta，覆盖 G1–G5 全部 10 个学期代码（`grade1_up`–`grade5_down`），将全站权威知识点实关覆盖率从 `108/173 (62.4%)` 提升至 `116/173 (67.1%)`，语文 `literacy` 实关覆盖从 `29/42 (69.0%)` 提升至 `37/42 (88.1%)`；
- `#737` 懒加载：目录摘要 `/api/courses/island/catalog` 绝不下发单关 `args`，模板按需加载并支持 Gzip + ETag 304；
- `#713`/`#714` 通关与激励：单步仅静默 `Kit.reportState`，整关通过仅上报一次 `lesson.result` 与 `notifyAgent=true`；
- `#707`/`#722` 语音防打架与双通：所有朗读按钮以 `{ userInitiated: true }` 委托父窗口错峰播报与上行麦门控，通话静音下屏蔽非主动播报；
- 安全防 XSS 与资源隔离：所有 `args` 文本严格经 `textContent` / DOM TextNode 渲染，零 `innerHTML` 拼接、零外链资源、零内联事件；`courses/island/weeks/sentence_builder.json` 静态直访与路径穿越均返回 404。

## 4. 关键取舍记录
- **周包与编号**：归入 `courses/island/weeks/sentence_builder.json`（周号 61–65），承接 `poetry_garden.json`（51–55），不新增顶层 pack 避免破坏既有全站 pack 列表契约。
- **语义不变量强校验**：在 `generator/validator.py` 对 `sentence_builder` 全部 4 种玩法执行程序化还原校验（词块拼接=`target_sentence`、标点插入=`full_sentence`、关联词拼合=`full_sentence`、病句增删调换执行结果=`healed_sentence`），彻底杜绝人工笔误、索引越界或答案不在选项中。
