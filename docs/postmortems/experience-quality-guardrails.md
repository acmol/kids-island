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

---

## 5. 二期复盘：为什么 `#924` 落地 2 天后，v66 活体巡检（`#975`）仍漏出 `#977` 的 5 项缺陷？（目标 `#979`）

> **触发来源**：平台 `repeated_fault_alerts` 告警（同主题 `topic:修复启蒙/发现的` 近 14 天发生第 3 次集中缺陷修复：`#912` → `#922` → `#977`）。  
> **复盘区间**：`#924`（`5fdd51f`，2026-12-26）→ `#960`/`#962`/`#971`/`#972`（`9b33567`..`f150554`，2026-12-28）→ `#977`（PR `#81` / `859fc23`，2026-12-28）。

### 5.1 `#912 → #922 → #924 → #977` 演进时间线与四类结构性盲区对比

| 阶段 / 目标 | 日期 & Commit | 暴露缺陷 / 护栏覆盖 | 仍留下的结构性盲区 |
|---|---|---|---|
| **`#912`（PR `#61`）** | 2026-12-26 `0fb1e98` | 修复字体 CORS、手机顶栏裁切/早点选课、401 轮询风暴（3 项） | 仅修复点状缺陷，尚未抽象全仓守卫 |
| **`#922`（PR `#65`）** | 2026-12-26 `5f0e2b6` | 修复 25 类游戏深审捕获的 6 项现网体验 Bug（剧透/误提示/字栏裁切/低龄 IPA/实验耦合/Tab 裁切） | 逐项修补回归测试 |
| **`#924`（PR `#64`）** | 2026-12-26 `5fdd51f` | 落地一期 E1~E6 静态守卫 + `test_goal924_mobile_viewport_guard_e2e.py`（390px 溢出/裁切 + 102 星顶栏） | ①只检越界裁切（`viewport_clip`/`container_clip`），**未检悬浮控件与兄弟按钮的 `boundingBox` 碰撞**；②未检关麦态超长胶囊文案；③未检跨模块多键状态机与模式切换后文案残留；④未检全局浮层 `z-index`/`elementFromPoint` 遮挡与顶栏回首页导航契约 |
| **`#960/#962/#971/#972`** | 2026-12-28 `9b33567`..`f150554` | 快速迭代主体放大、通关 3 选 1、家长学习方向偏好、关麦停发站点助手 | 新特性各自只测 happy-path，未交叉覆盖“关麦态 × 手机窄屏 × 外部 SDK 浮层 × 进课回首页”组合边界 |
| **`#977`（PR `#81`）** | 2026-12-28 `859fc23` | v66 活体巡检（`#975`）再次抓出 1 P1 + 4 P2 共 5 项缺陷并修复上线 | 需升级二期自动防复发护栏（`#979`）将 4 类盲区永久锁死在 CI |

### 5.2 `#977` 5 项缺陷引入 Commit 与现有测试漏测精确定位

| 编号 | 缺陷现象（`#975` v66 实测） | 精确引入 Commit 与源码定位 | 为何逃过 `#924` 与 200+ 条 E2E（精确到测试文件与行号） | 归类盲区 |
|---|---|---|---|---|
| **P1-2** | 已关麦（`disabled`）态单击 `#btn-call` 停在「准备中（`standby`）」，13.5s 未建连，需点两次才通话 | `f150554`（`#972`，2026-12-28 09:26）叠加历史双键 `6b02246`（`vcall-disabled`）与 `fb07b7e`（`call-enabled`）；`voice-call-client.js` 仅读写单键、`toggle()` 未覆盖 `disabled`、`disconnect('disabled')` 未置 `enabled=false`、`delegated_to_sdk` 不调 `setVoiceEnabled(true)` | `test_goal972_voice_off_stop_assistant_e2e.py:47-60` 未预置 `localStorage` 双键（`call-enabled=0` + `vcall-disabled=1`），`startVoice()` mock 同步返回无异步 `connecting` 过渡态，且从未断言双键一致与 `delegated_to_sdk` 重连路径 | **盲区 ①：跨模块状态双写 / 多键持久化不变量缺失** |
| **P2-2** | 手机 `390×844` 进入 `w01-science-lab` 时，右下「通话已关·点此重开」胶囊遮挡「刷右下牙」按钮 | `00d68ff`（`#698` `templates_src/kit.js` 写死 9 字关麦文案）+ `58092af`（`#700` `science_lab.src.html`）+ `9b33567`（`#960` 未给非 `phys-mode` 开 `flex-wrap:wrap`） | `test_goal924_mobile_viewport_guard_e2e.py:35,46-119` 虽收录 `w01-science-lab`，但只在非关麦短文案态跑，且 `audit_mobile_frame_390()` 只检 `docOverflowX` 与 `viewport_clip`/`container_clip`（实测旧基线 `ovfX=0, clipped=[]`），**未算兄弟按钮与 `.voice-cue` 的 `boundingBox` 交叠面积**；`test_goal960_*.py:250` 仅测 `phys-g3-thermal-05` | **盲区 ②：壳层/悬浮控件与课程交互元素的双视口几何碰撞盲区** |
| **P2-3** | 关麦态底部字幕栏仍残留「正在叫醒小助手… / 小助手准备好了 / 正在准备语音…」误导文案 | `d818aef`（`#863` `assistant-status.js` & `app.js` `startAssistantWarmup` 无条件 `markWaking`）+ `ef6c880`（`#847` `platform-tts.js`）在 `f150554`（`#972`）关麦改造后未同步净化 | `test_goal972_voice_off_stop_assistant_e2e.py:258-268` 只断言 `len(subtitle) > 0`（字幕非空），**从未检查 `#assistant-status-label` 与 `#audio-status` 是否残留站点助手语义黑词** | **盲区 ③：多模式切换后的文案/字幕语义一致性盲区** |
| **P2-4** | 进课后顶栏无清晰「返回首页」入口，点击左上角品牌区无反应 | `fb07b7e`（`#647` `frontend/index.html` 将 `.brand` 写为静态 `<div>`），`#925` 每日三关上线后缺回程交互 | 全部 200+ E2E 通过 `page.reload()` 或直调 `/api/stage/navigate` 切关，**0 条测试模拟“进课 → 点顶栏回首页 → 看到每日三关”核心导航闭环** | **盲区 ④：核心导航入口与全局浮层层级契约缺失** |
| **P2-5** | 无麦克风错误 toast 与平台 SDK 右下红浮层遮挡家长看板保存状态 | `fb07b7e`（`#647` `.toast` 未设 `pointer-events:none` 与抽屉避让）+ `78adc0b`（`#971` 新增家长偏好保存状态） | `test_goal971_parent_learning_prefs_e2e.py:135-143` 仅检查 `textContent.includes('已保存并生效')`，既未模拟 SDK 高 `z-index` 浮层，也未用 `boundingBox` 与 `document.elementFromPoint()` 校验顶层可见可点 | **盲区 ④：核心导航入口与全局浮层层级契约缺失** |

### 5.3 二期自动化防复发护栏（目标 `#979` + `#980` 盲区补强 · 严格零债务）

1. **静态/结构强门禁（`tools/check_experience_quality_v2_guardrails.py`，已接入 `.github/workflows/backend-tests.yml` 严格零债务执行）**：
   - **缺失即阻断铁律（`#980` 补强）**：E7~E10 涉及的全部 10 个目标文件均通过 `_require_file()` 强制检查存在性，**彻底消除 `is_file()` 静默跳过**；任一受检文件被误删、移动或重命名，门禁立即输出 `:missing:<rel_path>` 阻断 Finding 并返回非零退出码 `1`。
   - **`E7_VOICE_STATE_SINGLE_SOURCE_AND_TOGGLE`**：强制 `voice-call-client.js`、`supai-sdk-bridge.js`、`app.js` 同步读写 `call-enabled` / `vcall-disabled` 双键，锁死 `toggle()` 覆盖 `disabled`、`disconnect('disabled')` 置 `enabled=false`、`delegated_to_sdk` 主动 `setVoiceEnabled(true)`、`setVoiceEnabled()` 与 `#btn-call`/`voice.request_call` 处理块存在性，以及 `startVoice()` 前清 `voiceExplicitOff=false`。
   - **`E8_VOICE_OFF_SUBTITLE_SEMANTICS`**：强制 `assistant-status.js` 显式关麦分支先于 waking 输出「自动语音播报」、`startAssistantWarmup()` 判 `isVoiceCallExplicitlyOff()`、`platform-tts.js` 禁用「正在准备语音…」。
   - **`E9_STAGE_HOME_NAVIGATION_CONTRACT`**：强制顶栏语义化 `#btn-home` 与 `#brand-home-chip`、`stage.js` `onStageKindChange` 回调及桌面 ≥48px / 手机 ≥44px 热区（运行时 E2E 容差下限 `43.5px`）。
   - **`E10_OVERLAY_ZINDEX_AND_MOBILE_COLLISION_STATIC`**：强制 `kit.js` 关麦胶囊文案 ≤6 字（禁回退「通话已关·点此重开」）、`science_lab.src.html` 非 `phys-mode` 窄屏安全换行、`app.js` 同步 `body.parent-open`、`.toast` 设 `pointer-events:none` 与家长态避让且 SDK 浮层 `z-index < .layer`。
2. **双视口与状态机运行时护栏（`frontend_tests/test_goal979_dual_viewport_and_state_guardrails_e2e.py`，自动纳入 4 分片 CI）**：
   - **全仓 14 个 `mountCue` 模板（15 场景）双视口悬浮碰撞矩阵 + 防漏动态扫描守卫（`#980` 补强）**：
     - 通过 `discover_mount_cue_templates()` 动态扫描 `templates_src/*.src.html` 中所有调用 `mountCue(` 的模板，在后端单测与 Playwright E2E 中双重断言 100% 覆盖（当前覆盖全部 14 个模板共 15 个双视口场景：`ai_theater`、`count_bond`、`english_phonics_lab`、`flash_card`、`idiom_vocab_arena`、`life_math_studio`、`math_lab_g35`、`pattern_strip`、`pinyin_magic`、`poetry_garden`、`reading_detective`、`science_lab`（含非 phys 刷牙课与 phys 物理课）、`sentence_builder`、`word_problem_atelier`），**任意新增调用 `mountCue` 的模板若未登记到矩阵即自动打红**；
     - 在关麦最坏态下扫描桌面 `1280×800` 与手机 `390×844` 全部 15 个场景，对多阶段模板（`flash_card` 听音挑战、`pinyin_magic` 易混音闯关）真实交互推进至胶囊挂载态并强制校验 `floaterCount >= 1`（杜绝停在未挂载阶段空扫放行），按 §5.5 显式容差口径断言无实质重叠、无横向溢出、无按钮裁切且顶栏/语音球热区达标；
   - **家长看板保存状态遮挡防线**：同时激活 `#toast` 与模拟 `z-index:99999` SDK 红浮层，校验 `boundingBox` 零重叠 + `elementFromPoint` 3 点顶层命中；
   - **语音双键状态机与字幕语义不变量**：覆盖初始关麦（零站点助手消息外发）→ 单击一次建连 → 挂断零外发 → 再单击一次重连 → 历史双键冲突自愈 + 字幕 XSS 纯文本安全验证；
   - **3 类代表课程回首页导航闭环** + **6 组先红后绿反向变异击杀**（含 5 组实时浏览器 DOM/状态机变异与 1 组 `mountCue` 漏配/新增模板覆盖守卫变异）。

### 5.4 新功能开发与 PR 验收防复发强制核对清单（长期约束）

后续任何涉及前端状态、壳层样式、模板交互或语音/字幕逻辑的 PR，在提交前必须逐条核对：
1. **状态单一真源**：凡新增 `localStorage` 键或跨模块布尔标志（如语音开关/家长状态），必须集中通过同一读写契约同步，并在 E2E 中预置“已关闭/历史漂移态”验证**单击一次**完成切换。
2. **双视口几何碰撞扫描与全模板覆盖**：任何新增调用 `mountCue` 的课程模板或改动悬浮按钮、胶囊、toast 或窄屏按钮条，必须同步登记到 `COLLISION_MATRIX_LESSONS`（否则 CI 自动红灯），并在 **桌面 `1280×800` + 手机 `390×844`** 且包含 **最坏文案态（如关麦态）与真实渲染胶囊态（`floaterCount >= 1`）** 下验证满足 §5.5 容差标准，不得只看 `scrollWidth`。
3. **模式切换文案一致性**：关闭/切换某个功能通道（如关闭站点助手切本地语音）时，必须同步审计所有关联状态胶囊、加载提示与错误文案，并在 E2E 中对旧模式黑词做负向断言。
4. **浮层分层与 `elementFromPoint` 实测**：任何弹窗/抽屉/toast 改动，必须核实 `z-index` 分层协议（`.layer: 60` > 外部注入浮层: `50`，`.toast` 设 `pointer-events: none` 且避让关键状态文本），并用 `elementFromPoint` 确认关键交互与反馈文本位于最顶层。
5. **核心导航回程闭环**：禁止仅用 `page.reload()` 或后端 API 代替用户导航路径；新页面/舞台必须保留可触达、热区达标（CSS ≥44px / 运行时 ≥43.5px）的返回首页入口并在 E2E 中真实点击回程。
6. **静态门禁路径同步**：移动或重命名受 E7~E10 守护的 10 个核心前端/模板文件时，必须同步更新 `tools/check_experience_quality_v2_guardrails.py`，任何目标文件缺失均将触发 CI 阻断。

### 5.5 双视口运行时几何判定容差口径（目标 `#980` 显式校准）

为避免文档表述与自动化判定阈值口径偏差，二期双视口护栏（`frontend_tests/test_goal979_dual_viewport_and_state_guardrails_e2e.py`）所有几何阈值统一收口为具名常量，具体口径与技术依据如下：

| 检查项 | 代码常量 | 判定阈值（通过条件） | 容差设定依据 |
|---|---|---|---|
| **壳页 / iframe 横向溢出** | `MAX_OVERFLOW_X_PX` | `scrollWidth - innerWidth <= 2px` | 兼容 Linux/macOS/Windows 不同字体回退、DPI 缩放与浏览器滚动条宽度四舍五入引起的 1–2px 亚像素抖动；任何真实排版撑破通常 `>= 8px`，`> 2px` 立即阻断。 |
| **可见按钮左右越界裁切** | `BUTTON_CLIP_TOLERANCE_PX` | `rect.left >= -2px` 且 `rect.right <= vw + 2px` | 与横向溢出容差保持一致，容忍按钮阴影/描边在视口边缘 1–2px 亚像素对齐，超出 2px 即判裁切阻断。 |
| **悬浮胶囊与按钮重叠面积** | `MAX_OVERLAP_AREA_PX2` | `ix * iy <= 1px²` | 容忍 CSS Flex/Grid 紧邻元素在亚像素抗锯齿下可能出现的 `<= 1px²` 边线贴合；任何实质遮挡（如 `#977 P2-2` 胶囊盖住按钮）重叠面积在数十至数千 `px²`，`> 1px²` 立即阻断。 |
| **顶栏 / 语音球核心热区** | `MIN_HOTZONE_PX` | `width >= 43.5px` 且 `height >= 43.5px` | CSS 契约仍严格按 Apple HIG / WCAG 要求 `>= 44px`（桌面顶栏 `>= 48px`）；运行时 `getBoundingClientRect()` 在非整数缩放/字体行高计算下可能返回 `43.6px–43.9px`，因此预留 `0.5px` 亚像素取整容差，`< 43.5px` 立即阻断。 |
| **可见 `.voice-cue` 存在性** | `require_floater=True` | `floaterCount >= 1` | 强制校验碰撞矩阵内每个 `mountCue` 模板场景均处于已渲染可见胶囊的真实交互阶段，防止停在未挂载胶囊的前置页面导致空扫误绿。 |

