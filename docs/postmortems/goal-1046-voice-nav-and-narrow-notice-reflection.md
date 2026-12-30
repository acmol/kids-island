# 目标 #1046 深度复盘：为何六期语音防线（#1018）与三期窄屏防线（#1036）之后仍漏出 #1043 与 #1040？

> 复盘对象：项目「小小AI启蒙岛」（`acmol/kids-island`）近 14 天两类 `repeated_fault_alerts` 重复故障集群——`voice_site_wakeup`（11 次，最新 `#1043`）与 `topic:修复启蒙/发现的`（4 次，最新 `#1040`）。

## 1. 历史防线演进与新漏网时间线

| 时间（CST） | 提交 / PR | 目标与防线期次 | 核心守卫域 | 留下的结构性盲区 |
|---|---|---|---|---|
| 2026-12-25 15:59 | `27499ff` (#59) | `#878` 语音一期 | 托管站点打包发布权限、跨仓唤醒 SOP | 未校验前端状态快照与语音导航可达性 |
| 2026-12-26 15:07 | `5fdd51f` (#64) | `#924` 体验一期（E1~E6） | `390×844` 首屏横向溢出、按钮基础几何 | 未测 `352×626` 矮窄屏与动态提示条 |
| 2026-12-27 00:00 | `a75dcd2` | `#944` 语音二期（V1~V7） | WS 协议帧、麦克风权限与顶栏状态按钮 | 仅守语音建连与按钮状态，不检导航/入口 |
| 2026-12-27 07:38 | `53564f1` (#73) | `#949` 语音三期（V8~V12） | Android WebView 音频断流、半双工死锁、首屏字节 | 仅守音频通路，不检页面导航与工具 Schema |
| 2026-12-27 13:11 | `3a1b03a` (#75) | `#953` 语音四期（V13~V17） | 字幕 DOM 单一写入收口与通话态抑制 | **仅守“谁能写字幕 DOM”，未检字幕文案与结算真相（`stars_awarded`）的一致性** |
| 2026-12-28 15:00 | `0e58892` (#82) | `#979` 体验二期（E7~E10） | 双视口悬浮胶囊碰撞、交互状态机 | 仅检胶囊与顶底栏按钮，未覆盖模板内关麦展开黄条 |
| 2026-12-29 06:57 | `7a7d81e` (#92) | `#999` 语音五期（V18~V22） | `frontend_eval` 去重、只读污点、默认开麦四态、预算红线 | 聚焦开麦交互与关麦出站，未检反向入站与首页状态入口 |
| 2026-12-29 18:28 | `13084e1` (#100) | `#1018` 语音六期（V23~V26） | 舞台写入口 AST 全覆盖、巡检隔离、E2E 等待治理 | **聚焦“防误切/防串台（负向阻断）”，未检“开麦态首页正向语音导航可达性”与 `site_agent_get_state` 入口暴露** |
| 2026-12-30 08:39 | `e32d7e5` (#105) | `#1035` 魔法改题提示 | 结算卡片提示未计星与纯样式保分引导 | **只检前端结算卡片文字，漏检后端 `lesson.completed` 派发的波波底部字幕仍报「拿到 N 颗星星」** |
| 2026-12-30 09:11 | `980a6f3` (#103) | `#1036` 体验三期（E11~E14） | `352×626` 深嵌套 `#program`、`block_maze` 按钮文字 | **E11 仅白名单扫描内部交互框，未扫外层 `.sq-stage` 竖屏缺滚；E2E 仅扫 `button:not(:disabled)` 碰撞，漏掉所有非按钮提示条且未测显式关麦态** |
| 2026-12-30 10:22 | `8f6cef8` (#106) | `#1037` 三期存量清零 | 清零 20 条三期棘轮债务并切 `--strict-no-debt` | 同上：`test_goal1037` 虽测 `speak_quest` 但仅测默认态（`#voice-fallback` 隐藏）且只扫按钮 |
| **2026-12-30 12:50** | 真实通话 + v88 巡检 | **新漏网 `#1043` & `#1040`** | 首页语音打不开编程游戏卡 30s；`speak_quest` 关麦黄条压盖 `.dock`；0 星通关字幕误报得星 | 触发本专项 `#1046` 深度机制复盘与七期/四期护栏落地 |

---

## 2. 盲区 1 深度拆解（`#1018 → #1043`：首页语音导航与状态入口契约）

### 2.1 Task 2100 真实通话时间线还原（UTC 2026-12-30）
1. `04:50:42Z`：用户在通话中说「帮我打开编程游戏吧。」
2. `04:50:47Z`：波波（Task 2100）口头承诺「好呀，波波这就帮你打开编程游戏」，随即调用 `supai_tool_search("navigate_stage 跳转关卡")`。
3. `04:50:52Z`：波波读取返回的 `site_api_navigate_stage` 参数 Schema，看到 8 个字段全部是无任何说明的裸定义：`{"query":{"type":"string"}, "template":{"type":"string"}, "lesson_id":{"type":"string"}, ...}`。
4. `04:50:56Z`：波波不敢直接传 `query="编程游戏"`，转而调用 `site_agent_get_state(fresh=true)` 想看首页有哪些可点按钮——结果响应体高达 **98,491 字节**（含 298 个客户端对象被落盘），波波又花 4 秒跑 Python 读盘，却只读到：
   ```text
   {"stage": "companion"}
   ACTIONS null
   ```
5. `04:51:13Z`：已过去 **31 秒**，页面始终停在首页，用户连问「怎么还没有打开啊？」。
6. `04:51:17Z`：波波在首页没有入口的情况下又去 `supai_tool_search("list_lessons 课程列表")`，随后被环境杂音打断、通话结束，导航彻底失败。

### 2.2 四层叠加根因（为何 V1~V26 全部绿灯却拦不住）
1. **`site_agent_get_state` 复用 200 字 Push 裁剪器丢弃全部可执行入口（`frontend/js/supai-sdk-bridge.js:881` + `frontend/js/sdk-context.js:120`）**：
   - `buildSdkPushSnapshot` 为满足每轮被动 Push `<=200` 字符预算，刻意只保留白名单极简指针，**完全不包含 `interactive_actions`**；在首页 `stage=companion` 时甚至退化为裸 `{"stage":"companion"}`；
   - `supai-sdk-bridge.js:881` 却把同一个 `getCompactSnapshot()` 传给 `api.create({ getState })`，导致平台主动拉取 `site_agent_get_state` 时彻底丢失首页全部可执行入口。
2. **`site.json` `navigate_stage` 8/8 参数零 `description`（`site.json:212-248`）**：
   - 后端 `_find_lesson_for_agent_navigate` 明明内置了 `"编程": "block_maze"` 且 `POST /api/agent/navigate {query: "编程游戏"}` 实测可直接返回 `HTTP 200 (island-tpl-maze)`，但因为 Schema 未说明 `query` 支持自然语言口语关键词，Agent 在语音通话高时延压力下不敢贸然直调。
3. **跨学科口语路由别名表存在真实盲区（本次实验额外发现）**：
   - 实测 24 个常见学科口语词：`query="数学游戏"`、`query="语文"`、`query="语文游戏"` 直接返回 **HTTP 404 `lesson_not_found`**；`query="数学"` 因别名表缺 `"数学"` 而子串误命中 `phys-g5-lever-01`（`science_lab` 物理杠杆）！
4. **一至六期护栏的“防御偏科”**：
   - `V1~V26` 高度聚焦「连得上、不断流、关麦不外发、关麦不误切、巡检不串台」，把所有精力放在**负向阻断**上，却从未建立**开麦态首页正向语音导航可达性矩阵**与**全 stage 状态快照必含可执行入口**的双向契约守卫。

---

## 3. 盲区 2 深度拆解（`#1036 → #1040`：窄屏非按钮提示条碰撞 & 结算字幕矛盾）

### 3.1 盲区 2A：`speak_quest` `352×626` 显式关麦黄条压盖 `.dock` 10px 且文案矛盾
- **本地真实 Chromium 复现实测（`origin/master` `8f6cef8`）**：
  - 视口 `352×626`（iframe 有效高 `484px`），触发 `voice.call_state({status:'off', enabled:false})` 展开 `#voice-fallback`（`.fallback-note`）：
  - `.sq-stage` 计算样式：`overflowY: visible`、`justifyContent: center`、`maxHeight: 100%`；
  - `#voice-fallback` 实测矩形 `top=426, bottom=466`，而底栏 `.dock` 为 `top=456, bottom=480`、`#hint` 为 `top=459, bottom=477`——**精准向下压盖 `.dock` 10px、横切 `#hint` 文字上半截 7px**；
  - 同时 `#heard-bubble` 仍显示「直接开口大声说，波波实时听着呢～」，与下方 `#voice-fallback`「语音已关闭，点一下麦克风可重新打开……」正面矛盾。
- **为何逃过 `#1036` / `#1037` 三期护栏（`E11~E14`）？**
  1. **静态规则选择器盲区**：`E11` 仅白名单检查了内部卡片 `.magic-card` / `#program` / `.er-body`，未纳入外层竖屏舞台容器 `.sq-stage`（缺 `overflow-y:auto` 导致动态子块向下顶穿 `.dock`）；
  2. **E2E 状态覆盖盲区**：`test_goal1037` 虽测了 `speak-word-03`，但仅测默认启动态（`#voice-fallback` 为 `hidden: true`），从未注入显式关麦态或禁麦报错态；
  3. **E2E DOM 几何审计对象盲区**：`test_goal1037` 的 `AUDIT_TEMPLATE_JS` 循环选择器写死了 `document.querySelectorAll('button:not(:disabled)')`，**彻底忽略了全部非按钮可见块级提示元素**（`.fallback-note`、`.heard-bubble`、`.banner`、`.alert`、`.toast`、`.note` 等）。

### 3.2 盲区 2B：`stars_awarded == 0` 却在波波底部字幕播报「拿到 N 颗星星」
- **源码与真实调用实测**：
  - `backend/app/main.py:1878-1884` 派发 `lesson.completed` 信号时已完整传入 `stars`（理论分）、`stars_awarded`（实际发放 0）、`tainted_by_ai`、`play_mode`；
  - 但 `backend/app/director.py:490-511`（`DirectorEngine.handle_signal`）与 `backend/app/ai.py:38-41`（`MockProvider.on_signal`）**完全无视 `stars_awarded`/`tainted_by_ai`/`play_mode`**，仅读理论 `stars` 拼出「小豆真棒，拿到 2 颗星星！」/「满分拿到 3 颗大星星！」。
- **为何逃过 `#953`（V13~V17）与 `#1035` 测试？**
  - `#953` 只守「字幕 DOM 写入通道与通话态抑制」，不校验字幕文本与结算业务状态的语义一致性；
  - `#1035` 单测与 E2E 只校验了结算面板卡片 UI（`#lesson-result`），未断言 `lesson.completed` 信号生成的 `subtitle.speak` 指令内容。

---

## 4. 本期防复发机制升级总览（V27~V30 + E15~E17）

| 规则 / 护栏 | 覆盖盲区 | 落地文件 | 验证手段 |
|---|---|---|---|
| `V27` 导航 Schema 与全学科口语别名矩阵 | 盲区 1（`#1043` + 新发现 `数学/语文` 404） | `tools/check_voice_wakeup_v7_guardrails.py` + `backend/tests/test_goal1046_reflection_guardrails_v7_e4.py` | AST + JSON 静态门禁 + 17 学科口语词真 FastAPI 矩阵 + 反向变异击杀 |
| `V28` 全 `stage` 状态入口暴露守卫 | 盲区 1（`site_agent_get_state` 丢入口） | `tools/check_voice_wakeup_v7_guardrails.py` + 前后端契约测试 | 静态扫描 `api.create({getState})` + `/api/agent/state` 全 stage 契约（含家长私密层安全隔离） |
| `V29` 结算-字幕一致性 AST 与契约守卫 | 盲区 2B（`#1040 问题 1`） | `tools/check_voice_wakeup_v7_guardrails.py` + `backend/tests/test_goal1046_reflection_guardrails_v7_e4.py` | AST 校验 `director.py`/`ai.py`/`main.py` + 0 星/示范局/正常局契约测试 |
| `V30` 七期自完备与 CI / V25 零等待守卫 | 防护栏退化 / CI 脱钩 | `tools/check_voice_wakeup_v7_guardrails.py` + `.github/workflows/backend-tests.yml` | 必检文件 + CI 接线 + 新增 E2E 零 `wait_for_timeout` |
| `E15` 竖屏舞台可滚与非按钮提示块防裁切 | 盲区 2A（`#1040 问题 2` 布局溢出） | `tools/check_experience_quality_v4_guardrails.py` | 全仓 26 模板嵌套 `@media` CSS 静态解析 + 临时副本变异击杀 |
| `E16` 显式关麦态上下提示文案一致性 | 盲区 2A（`#1040 问题 2` 文案矛盾） | `tools/check_experience_quality_v4_guardrails.py` | JS 函数体联动静态扫描 + 临时副本变异击杀 |
| `E17` 跨模板双窄屏非按钮提示块碰撞 E2E | 盲区 2A（补齐三期只扫按钮的盲区） | `frontend_tests/test_goal1046_nav_subtitle_narrow_notice_e2e.py` | `352×626` & `390×844` 跨 9 模板实测（含显式关麦/报错态）+ 4 类在线 DOM 变异击杀 + XSS 安全边界 |

## 5. 给后续治理的长期经验沉淀
1. **每次修完“负向拦截”必须同步补“正向可达”契约**：防误切/防串台（`#1010`/`#1018`）与开麦态正向语音导航（`#1043`）是同一枚硬币的两面，单边加锁必然带来另一边的盲区。
2. **UI 几何护栏严禁只扫 `<button>`，也严禁只测“默认静默态”**：所有模板在 `352×626` 必须覆盖「动态提示条/告警条/关麦态/报错态」展开后的全量可见非按钮元素与 `.dock`/顶栏碰撞检测。
3. **跨通道展示必须共享同一业务真相字段**：卡片（UI 通道）、波波字幕（语音/字幕通道）、Agent 事件（桥接通道）在涉及星数/计分/开关状态时，必须由静态 AST + 运行时契约共同锁死读取同一真相字段（`stars_awarded`、`play_mode`、`tainted_by_ai`），绝不允许各通道各自取近似字段导致自相矛盾。
