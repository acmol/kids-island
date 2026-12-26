# 小小AI启蒙岛重复故障深度复盘与体验质量防线（目标 #924）

> **触发来源**：平台 `master_check_plan` 重复故障告警（`repeated_fault_alerts`）——`小小AI启蒙岛` 近 14 天在「活体巡检 / 实跑深审抓出现网体验缺陷」主题上连续发生 2 次集中返工（`#912` 与 `#922`，共 **9 项** 逃过 307 条 pytest + 212 条 4 分片 Playwright E2E 的真实缺陷）。  
> **复盘基线**：`acmol/kids-island` `master@8859a130ba1cba78e21beb9d74844588aab443cd`  
> **参考架构**：`acmol/supai` 目标 `#915`（PR `#1503`）「默认基线记账不扩张 + `--strict-no-debt` 锁死零债务」防复发护栏模式。

---

## 1. 核心结论：为什么 307 条 pytest + 212 条 E2E 全绿，却接连漏出 9 项现网体验缺陷？

一句话总结：**现有自动化测试本质上是“能打开 + 能点通 + 记分落库”的功能烟雾，而不是“站在 4–10 岁孩子与手机 390px 屏幕前的体验验收”**。

把 `#912`（3 项）与 `#922`（6 项）放在一起横向解剖，全部 9 项漏测都不是偶发疏忽，而是暴露了 **4 大系统性测试盲区**：

| 盲区类别 | 核心成因 | 对应逃逸缺陷 |
|---|---|---|
| **盲区 A：生产环境差异盲区**（本地快网 + 免鉴权掩盖生产冷启动超时与 401） | 本地 `127.0.0.1` 15ms 拉完字体、免鉴权永远 200，导致 `srcdoc` 字体超时降级分支与 401 退避路径在 CI 中 **0 次执行** | `#912-1` 字体 CORS、`#912-3` 过期会话 355 条 401、`#912-2b` 冷启动早点选课无反馈 |
| **盲区 B：视口与容器裁切检查失明**（只看 `documentElement.scrollWidth`，反而主动豁免 `overflow-x:auto`） | 旧 E2E 只断言整页不溢出且仅查 8/25 模板；`test_goal864_playability_audit_e2e.py:272` 甚至明文对 `overflowX:auto` 内按钮设 `inScroll=true` 放行；顶栏测试只用 0 星而非 3 位数 102 星 | `#912-2a` 390px 顶栏贴边裁切、`#922 BUG-03` `hanzi_grade` 第 8 字“土”裁切、`#922 BUG-06a` `pack-switcher` 左侧 Tab 半截裁切 |
| **盲区 C：教研内容与文案语义零校验**（只查 JSON 结构与可解性，不读给孩子看的话） | `test_visual_consistency.py` 只查图物对应不查题干剧透；`test_block_maze_pack.py` 只跑求解器不查 `Kit.say` 提示词；`test_english_phonics_e2e.py` 只点按钮不检适龄规范 | `#922 BUG-01` `stage_count` 字幕剧透“5 颗蛋”、`#922 BUG-02` `block_maze` L1 误提“重复积木”、`#922 BUG-04` 3–4 岁展示国际音标 `/həˈləʊ/`、`#922 BUG-06b` 首页欢迎语与推荐卡矛盾 |
| **盲区 D：Happy-Path 机器人测试盲区**（测试脚本只按标准答案点，不模拟真实儿童探索行为） | 自动化脚本提前知道正确答案，直接点 `cylinder` + `sphere` 提交，从不像 5 岁孩子一样先点 `cube` 放上斜坡看看滚不滚 | `#922 BUG-05` `life_math_studio` 点图形做实验同时自动勾选答案 |

---

## 2. 9 项现网逃逸缺陷逐项时间线与漏测根因解剖

### 2.1 第一批：`#912`（2026-12-26 活体巡检发现，PR `#61` / `0fb1e98` 已修复）

| # | 缺陷现象 | 引入 Commit 与时间 | 首次发现证据 | 为何逃过 307 pytest + 212 E2E（精确到代码/测试行号） |
|---:|---|---|---|---|
| **1** | **`srcdoc` iframe 加载 `/fonts/kids-shell.woff2` 触发控制台 CORS 报错与错误 MIME** | `8fd8847`（2026-12-16 08:09 UTC）增加字体转码超时降级 `fontEmbedDisabled`，未剥离远程 `@font-face`，且后端未为 `/fonts/*` 下发 CORS/CORP/MIME | 2026-12-26 05:59 CST Task `#2631` 正式站 v50 巡检实录 | 本地 E2E 访问 `127.0.0.1` 在 ~15ms 内完成 `/fonts/kids-shell.woff2` 拉取并转成 `data:font/woff2`，`if (fontUri)` 恒为真，**超时的 else 降级路径在 CI 中从未执行**；后端静态路由也从未验证 `.woff2` 的 `Content-Type: font/woff2` 与 `Cross-Origin-Resource-Policy: cross-origin`。 |
| **2** | **手机 `390×844` 顶栏“小探险家”贴边裁切 + 冷启动前 ~2 秒早点「选课」无反馈** | 顶栏紧凑样式 `17e1304`（2026-12-25 PR `#57` / `#864`）；异步懒加载抽屉 `fb07b7e` 起未做早点排队 | 2026-12-26 05:59 CST Task `#2631` 正式站 390×844 截图 | 旧 E2E 使用全新测试档（0~12 星，1~2 位数），未测线上真实 **3 位数 102 星** 把 `.corner-actions` 撑宽至 256px 挤压 `.brand-copy` 仅剩 44px 的边界，且 `.brand-kid` 写了超出父容器的 `max-width: 78px`；所有旧 E2E 均先 `goto_ready()` 等 `state.ready===true` 才点 `#btn-lessons`，从未模拟冷启动未就绪时抢点。 |
| **3** | **过期会话静默轮询 24h 刷出 355 条 HTTP 401 日志噪音** | `fb07b7e`（2026-12-16）起 `pollStageEvents`/`connectSSE`/`playtime`/`bridge`/`supaiSdk` 均无 401 熔断 | 2026-12-26 05:59 CST Task `#2631` 近 24h 线上日志审计 | 本地 uvicorn 无鉴权中间件，所有接口恒返回 200；212 条 E2E 中 **0 条** mock 过 HTTP 401 并断言轮询定时器停止与温和刷新提示出现。 |

### 2.2 第二批：`#922`（2026-12-26 目标 `#918` 25 类游戏 54 次双视口深审抓出，Task `#2662` 修复中）

| # | 缺陷现象（`v2-evolution-roadmap.md §1.3`） | 引入 Commit 与时间 | 源码精确定位（`master@8859a13`） | 为何逃过 307 pytest + 212 E2E（精确到旧测试盲区） |
|---:|---|---|---|---|
| **4** | **BUG-01：首页第 1 卡 `stage_count`（`island-count`）字幕直接剧透答案“5 颗蛋”** | `fb07b7e`（2026-12-16 `#647`） | `courses/island/course-pack.json`：`island-count` `args.count=5`，`subtitle="小恐龙藏了 5 颗蛋，数一数，点出正确的数字吧！"` | `backend/tests/test_visual_consistency.py` 仅校验 `count` 与图形/选项一致，不检查 `subtitle`/`prompt` 是否泄露答案数字；全部 12 处打开 `island-count` 的 E2E（如 `test_stage2_e2e.py:68`、`test_goal864_playability_audit_e2e.py:339`）直接硬编码点击 `choice-5`，从未审读字幕文案。 |
| **5** | **BUG-02：`block_maze`（`w01-coding-maze` 第 1 关）无“重复”积木却提示“用‘重复’积木不超过 2 块可拿三星”** | `4bc6c9d`（2026-12-19 PR `#6` / `#687`） | `templates_src/block_maze.src.html:2366`：`else if (lv.parBlocks) tipTxt = "用“重复”积木不超过 " + lv.parBlocks + " 块可拿三星徽章..."`（未判 `lv.allow.indexOf("repeat") >= 0`） | `backend/tests/test_block_maze_pack.py:120` 仅用求解器验 `min_blocks <= par_blocks`；`frontend_tests/test_block_maze_levels.py:425` 主要在已有 `repeat` 积木的第 3 阶验证三星提示，未断言 `Kit.say(tipTxt)` 只能提及 `lv.allow` 中真实存在的积木。**全仓实扫证实该 Bug 波及 12 个无 `repeat` 却设了 `par_blocks` 的关卡！** |
| **6** | **BUG-03：`hanzi_grade` 手机竖屏 `390×844` 底部 8 字栏第 8 字“土”右裁切一半** | `f2784f1`（2026-12-23 PR `#33` / `#791`） | `templates_src/hanzi_grade.src.html:118-119`：`@media (max-width:720px)` 设 `.hg-pocket{flex-wrap:nowrap;overflow-x:auto}`；实测 `pocketClientW=280 < pocketScrollW=307`，第 8 字“土” `right=336 > pocketRight=319`（裁切 17px） | ① `frontend_tests/test_hanzi_grades_e2e.py:253-264` 只检查 `document.documentElement.scrollWidth <= innerWidth + 2`（整页确为 354px 无溢出）及 `.hg-pocket` 与上下区域纵向不重叠，**未检查 `.hg-pocket` 内部 `.hg-slot` 是否超出容器右边界**；② `test_goal864_playability_audit_e2e.py:203-212` 未收录 `hanzi_grade`，且第 272–274 行显式对 `overflowX:auto` 容器内的按钮跳过裁切检测（`inScroll=true`）！ |
| **7** | **BUG-04：`english_phonics_lab` 给 3–4 岁低龄幼儿展示国际音标 `/həˈləʊ/` 并把整词当字母听“字母名/自然音”** | `7b72e38`（2026-12-23 PR `#38` / `#797`） | `courses/english/course-pack.json`（`en-k34-rhyme-animals` 含 5 处 IPA）+ `templates_src/english_phonics_lab.src.html:426,446-448,556` 无条件渲染 `.ls-ipa` 与 `"听字母名" / "听自然音"` | `frontend_tests/test_english_phonics_e2e.py` 只验证按钮可点击、语音事件触发与通关落库，缺乏面向 3–5 岁低龄课程的“禁国际音标”教学适龄守卫。**全仓实扫证实 3–5 岁低龄课程共 5 节 31 处 IPA，另有 K5–6 大班 4 节 26 处 IPA。** |
| **8** | **BUG-05：`life_math_studio`（`lm-shapes3d-01`）点立体图形做斜坡实验同时自动勾选为答案** | `8c695ce`（2026-12-23 PR `#35` / `#794`） | `templates_src/life_math_studio.src.html:514-522`：`shape-card` 的 `click` 同时执行 `picked[sh] = !picked[sh]` 与 `runExperiment(sh)` | `frontend_tests/test_life_math_studio_e2e.py` 走纯 happy-path，只点击正确选项 `cylinder` 与 `sphere` 后直接提交，从未模拟孩子先点干扰项 `cube`/`cuboid` 做实验再提交的真实探索路径。 |
| **9** | **BUG-06：选课抽屉左侧 Tab 半截裁切 + 首页波波欢迎语仍仅叫“点右上角选课”与推荐卡矛盾** | `pack-switcher` 居中滚动 `17e1304`（2026-12-25 PR `#57` / `#864`）；欢迎语 `fb07b7e`（2026-12-16 `#647`） | `frontend/js/lesson-drawer.js:54` `sw.scrollLeft = Math.max(0, activeTab.offsetLeft - (sw.clientWidth - activeTab.offsetWidth)/2)`（390px 实测 `scrollLeft=234` 把 `idx=1` `自然拼读魔法岛` 推至 `left=-25` vs `srLeft=41`）；`frontend/app.js:1753` 固定欢迎语 | `test_goal864_playability_audit_e2e.py:155-168` 只断言 `.pack-tab.active` 可见（`ar.left >= sr.left - 4`），完全忽略了为居中第 3 个 Tab 而把左侧相邻 Tab 切成半截的视觉瑕疵；首页测试只验证推荐卡存在与可点，未比对 `#subtitle-text` 欢迎语是否与首屏布局一致。 |

---

## 3. 全仓同类隐患盘点清单（本次实扫扩展发现）

基于 `master@8859a13` 全仓 479 节静态课程 + 25 个模板源码与 390px 实测，除上述 9 项已曝光缺陷外，还排查出以下同类潜伏隐患：

1. **低龄英语 IPA 扩张面（不止 `en-k34-rhyme-animals` 1 节）**：
   - **3–5 岁小中班（已纳入 E1 护栏基线）**：`en-k34-rhyme-animals`（5 处）、`en-k45-alpha-ag`（7 处）、`en-k45-alpha-hn`（7 处）、`en-k45-alpha-ou`（7 处）、`en-k45-alpha-vz`（5 处），共 **5 节 31 处**；
   - **5–6 岁幼儿园大班（建议在 V2-09 同步评估收紧）**：`en-k56-sounds-1..4` 共 **4 节 26 处** IPA（`/s/`, `/æ/`, `/dʒ/` 等）。
2. **`block_maze` 误提“重复”积木影响面（不止 `w01-coding-maze` L1 1 关）**：
   - 因 `templates_src/block_maze.src.html:2366` 缺少 `lv.allow.indexOf("repeat") >= 0` 判断，全仓共 **12 个关卡** 实际命中误文案：`w01-coding-maze` L1~L3、`w02-coding-maze` L1~L2、`w03-coding-maze` L1~L2、`w05-coding-debug` L1~L2、`w07-coding-maze` L1~L2、`maze-g4-list-01` L1。同时 `maze-g3-*` / `maze-g4-*` / `maze-g5-*` 的 `hint` 字段在开局时易直接给出完整解法序列（已在 `v2-evolution-roadmap.md` 列入打磨项）。
3. **中高年级 B 级模板手机触控密度与容器内裁切风险**：
   - 虽然本次 390×844 实测其余 9 类代表模板（含 `data_chart_lab`、`idiom_vocab_arena`、`science_lab`、`reading_detective`）均无文档级横向溢出（`docOverflowX=0`），但 `v2-evolution-roadmap.md §1.2` 已指出 `hanzi_grade`（12 处）、`english_reader`（10 处）、`data_chart_lab`（10 处）、`english_phonics_lab`（9 处）在手机端仍存在较多 `<40×36px` 偏小触控点，后续改造（V2-07~V2-09）须同步降小触控数。
4. **“非对称环境路径”回归风险**：
   - 凡依赖冷启动慢网（>1.5s 字体超时）、鉴权过期（HTTP 401）、高积分态（3 位数 102 星）才能触发的前端分支，若无静态契约守卫 + 显式模拟故障的 E2E，极易在后续样式或框架重构中静默回退。

---

## 4. 自动化体验质量防线设计（参照 `supai #915` 模式）

为保证 **“不再靠人工/AI 巡检事后返工，而是在 PR 合并前自动拦截”**，本目标落地双层自动化护栏，并采用 **「默认基线记账不扩张 + `--strict-no-debt` 零债务锁死」** 机制：

### 4.1 第一层：毫秒级静态/结构门禁（`tools/check_experience_quality_guardrails.py`）
已接入 `.github/workflows/backend-tests.yml` 与 `backend/tests/test_goal924_experience_quality_guardrails.py`，覆盖 6 条硬规则：

| 规则码 | 守护目标 | 当前基线债务（`master@8859a13`） | 触发拦截条件 |
|---|---|---:|---|
| **`E1_NO_EARLY_AGE_IPA`** | 低龄（3–5 岁）课程禁国际音标 + `english_phonics_lab` 低龄隐藏守卫 | 6 条（5 课 31 处数据 + 1 模板守卫，归属 `#922`） | 任何新低龄课含 IPA、已有课 IPA 数增加、或缺失模板隐藏守卫 |
| **`E2_NO_ANSWER_SPOILER`** | 数数/答题类课程字幕与题干禁直接剧透正确答案 | 1 条（`island-count`，归属 `#922`） | 任何数数类 `subtitle`/`prompt` 出现“藏了/共有/一共/有 + 答案数字 + 量词” |
| **`E3_BLOCK_MAZE_HINT_CONSISTENCY`** | `block_maze` 模板提示分支与全仓关卡 `allow` 积木一致性 | 1 条（`block_maze.src.html:2366`，归属 `#922`） | 模板 `parBlocks` 分支未判 `repeat` 却提“重复”；或任何关卡文案提及不在 `allow` 内的积木 |
| **`E4_SRCDOC_FONT_CORS_AND_401_GUARD`** | `#912-1` 字体 CORS/CORP/MIME、`srcdoc` 无条件剥离远程字体、`#912-3` 401 停轮询 | **0 条（零容忍）** | 任何 `/fonts/*` 头缺失、`stage.js` 退化回 `if (fontUri)` 条件剥离或 `fontEmbedDisabled=true`、模板直连外部字体 CDN、401 熔断符号缺失 |
| **`E5_MOBILE_VIEWPORT_CSS_AND_CLIP_STATIC`** | 手机 390px 顶栏 `.brand-kid` 退化、`@media` 紧凑条 `nowrap+overflow-x:auto`、`pack-switcher` 居中裁切 | 2 条（`hanzi_grade.src.html:118` + `lesson-drawer.js:54`，归属 `#922`） | 顶栏退化固定 px `max-width`、任意新模板在移动端使用无换行横向溢出条、或抽屉无保护居中滚动 |
| **`E6_TEMPLATE_INTERACTION_SAFETY`** | `life_math_studio` 实验与勾选解耦、首页欢迎语与推荐卡一致 | 2 条（归属 `#922`） | `lab_roll_stack` 卡片点击耦合 `runExperiment` 与 `picked[sh]=!picked[sh]`、或首页引导语矛盾 |

### 4.2 第二层：手机 `390×844` 运行时防溢出/零裁切巡检 E2E（`frontend_tests/test_goal924_mobile_viewport_guard_e2e.py`）
自动被 `tools/e2e_shards.py` 动态纳入 4 分片 `frontend-tests` CI，核心突破：
1. **高星压力态顶栏断言**：注入 `102` 星（3 位数），验证 390px 顶栏 `.brand-kid` 零裁切且与右侧绿色通话按钮间距 ≥ 4px；
2. **克服“豁免 `overflow-x:auto`”盲区**：不再跳过 `overflowX: auto` 容器，而是显式检测 `.hg-pocket` 内部 `.hg-slot` 是否超出容器右边界、以及 `pack-switcher` 首屏是否有 Tab 在左边界被切成半截；
3. **跨学科 10 类代表模板巡检 + 控制台 0 CORS 报错**：对除 `#922` 记账项外的 9 类模板零容忍校验水平溢出、可见按钮裁切与控制台 0 CORS；
4. **内置在线 DOM 变异击杀自证**：在真实浏览器 iframe 中动态注入越界按钮与水平溢出条，断言巡检函数必定红灯拦截。

### 4.3 `#922` 合入后的零债务锁死路径
1. **当前阶段（`#924` 先于 `#922` 合入）**：CI 运行 `python tools/check_experience_quality_guardrails.py`（默认不扩张模式），当前 `master` 保持 6/6 全绿，同时彻底锁死零新增体验债务；
2. **`#922` 合入瞬间**：随着 6 项修复合入，债表中对应项自动标记为 `RETIRED DEBT`（不误红 CI）；
3. **收口清零**：删除已清零的基线条目，并将 `.github/workflows/backend-tests.yml` 中的命令切换为 `python tools/check_experience_quality_guardrails.py --strict-no-debt`，永久锁死体验零债务！
