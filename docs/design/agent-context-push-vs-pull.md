# 小小AI启蒙岛 · 站点 Agent 上下文 Push / Pull / 纠偏提醒指导准则

> **关联目标**：`#917`（2026-12-26）  
> **适用范围**：`acmol/kids-island` 前端 SDK 状态桥接（`frontend/js/sdk-context.js`、`supai-sdk-bridge.js`、`game-finish-bridge.js`）、站点常驻助手引导（`site.json`、`backend/app/tonglu.py`）与后端 Agent 接口纠偏反馈（`backend/app/main.py`）  
> **核心理念**：每句只高效直推最关键的最小现场指针（零噪音、零截断）；低频/大体积数据靠开头一次性指引 + 按需工具拉取；长规则与工具检索不每轮复读，仅在助手没做对或触发异常时定点纠偏提醒。

---

## 一、现状病灶与真实取证（Task #2100，2026-12-25 12:17Z–13:06Z）

### 1.1 真实日志暴露的两大痛点
在 `https://kids-island.tonglu.ai/` 正常玩关并语音对话时，常驻站点助手（Task #2100）收到的原始入站消息存在两类严重污染：

1. **大量杂乱、高频抖动、纯展示噪音字段每轮刷屏**：
   - `playtime.used_seconds` 每 15 秒心跳递增一次（`648 → 708 → 738 → 768 → 793 → 823 → 868 → 883`），即使页面毫无交互也会制造虚假 `[站点状态变化]`；
   - `localSpeech.endedAt` 每次本地 TTS 播完生成新的 13 位毫秒时间戳（如 `{"localSpeech":{"endedAt":1798203986979}}`），反复触发无语义 diff；
   - `stage_token`（内部渲染序号）、`subtitle_mood`、`subtitle_text`（长篇鼓励+家长叮嘱达 90~160 字）、`video_playing`、`stage_html_summary`（与 `lesson_title`/`template` 100% 重复）、`recent_actions`（带 10 位 Unix `ts` 的重复操作历史）把上下文塞得密密麻麻。
2. **结构化 JSON 在中间被硬截断成非法半截片段**：
   - 平台注入硬上限为 **480 字符**（语音上下文 / 状态变化，`supai/core/site_agent.py` `MAX_VOICE_COMPACT_CHARS = 480`）与 **360 字符**（`notifyAgent=true` 重要事件，`MAX_EVENT_NOTICE_CHARS = 360`），超长即按字符直接切尾并补 `…`；
   - 旧实现直接将给启蒙岛后端 8KB `/bridge/sync` 用的全量 `StateBridgeClient.buildSnapshot()`（通常 650~1500 字符）原样交给平台 SDK `SupaiSdkBridge`，导致几乎每一条语音消息和游戏结束事件都被腰斩为非法 JSON（如 `...,"recent_actions":[{"ts":1798203964,"kind":…`），既杂乱又丢掉了末尾真正有用的信息。

### 1.2 问题引入时间线
- `1743d565`（PR #13，2026-12-19 17:29 +0800）：接入 `/_supai/sdk.js` 时将 `SupaiSdkBridge.getSnapshot` 直接绑定为 `state.bridge.buildSnapshot()`，未区分“后端 8KB 全量 Pull 快照”与“每句极简 Push 指针”。
- `0cf195c`（PR #15，2026-12-19 20:01 +0800）、`e14fcf7`（PR #19，2026-12-19 21:24 +0800）、`df08cdc`（#821，2026-12-24 00:51 +0800）：陆续向 `buildSnapshot()` 叠加 `last_game_finish`、`game_progress`、`voice_route`、`localSpeech`（含 `endedAt`），进一步膨胀体积与抖动频次。

---

## 二、核心三层上下文治理准则

所有面向站点 Agent 的信息流必须严格归入以下三层，**严禁跨层混放**：

```
┌──────────────────────────────────────────────────────────────────────┐
│ 第一层 · 每句高效直推（Push）                                           │
│   仅传“不看就无法理解‘这关/这里/刚才/别抢话’”的最小高时效现场指针           │
│   硬预算 ≤ 200 字符 / ≤ 380 UTF-8 字节 · 白名单 · 优先级裁剪 · 零截断    │
├──────────────────────────────────────────────────────────────────────┤
│ 第二层 · 开头一次性指引 + 按需工具拉取（Upfront Guide + Pull）           │
│   会话开头通过 site.json 一次性说明角色、Push 字段字典与 Pull 工具地图     │
│   星星/时长/档案/识字/错题/课程目录/完整舞台详情一律按需调只读 API 拉取    │
├──────────────────────────────────────────────────────────────────────┤
│ 第三层 · 犯错/异常时才定点提醒（Correction-on-Mistake）                  │
│   平时不每轮复读长规则或反复提醒 tool_search                             │
│   仅当工具参数非法、关卡不存在、动作失败时返回结构化 correction_hint      │
└──────────────────────────────────────────────────────────────────────┘
```

### 2.1 第一层：每句高效直推（Push）准入准则

#### 准入黄金检验
一个字段要进入每句 Push 快照，必须同时满足三条：
1. **即时指代必需**：用户说出“这关怎么玩”“换一个”“刚才那个”“关掉这个弹窗”或本地正在朗读时，不直推此字段 Agent 就必须先额外多跑一轮工具才能听懂；
2. **语义稳定、低抖动**：仅在真实语义状态跃迁时变化（切关、开关核心弹窗、护眼触发、本地开始/停止朗读），**绝不随时间流逝或渲染刷新自动跳动**；
3. **短小紧凑**：省略一切 `null`、空字符串、默认值（如 `rest=false`、`scene="island"`、`layer=null`、`localSpeech.speaking=false`）。

#### Push 白名单（`frontend/js/sdk-context.js`）

| 字段 | 类型 | 出现条件 | 说明 | 裁剪优先级（数字越小越先保） |
|---|---|---|---|---|
| `stage` | `string` | 始终存在 | 舞台类型：`companion` / `template` / `image` / `video` / `html` | P0（必保） |
| `lesson_id` | `string` | 当前在关卡内 | 关卡唯一 ID（≤48 字符） | P1 |
| `lesson_title` | `string` | 当前在关卡内 | 关卡名称（≤24 字符，超预算优先截短至 12 字符） | P2 |
| `template` | `string` | 模板关 | 互动模板标识（≤32 字符） | P3 |
| `localSpeech` | `{"speaking":true}` | **仅本地正在播报时** | 实时防抢话信号（兼容 `#821` 仲裁）；空闲态**完全省略**，绝不传 `endedAt` / `lastSpokenText` / `source` | P1 |
| `rest` | `true` | **仅护眼休息层打开时** | 告知助手当前进入护眼休息锁定；常态 `false` 省略 | P2 |
| `layer` | `string` | **仅核心弹窗打开时** | 如 `lessons` / `dress` / `talk` / `parent_private`（家长锁与家长看板统一脱敏）；无弹窗省略 | P4 |
| `speak_round` | `string` | **仅 `speak_quest` 激活时** | 开口闯关当前轮次类型；非开口关省略 | P5 |
| `hint` | `string` | **仅语音在线切关后有后台建议话术时** | 脱敏极简开场建议话术（≤36 字），超预算最先裁剪 | P5 |
| `domain` | `string` | 当前在关卡内 | 学科域（`math` / `literacy` / `coding` 等） | P6 |
| `scene` | `string` | **仅陪伴态且非默认 `island`** | 陪伴场景标识；默认 `island` 省略 | P6 |

#### 显式禁止进入 SDK Push 的黑名单字段（全部下沉至后端 8KB Pull API）

| 禁止字段 | 禁止原因 | 正确获取途径（第二层 Pull） |
|---|---|---|
| `playtime` (`used_seconds`/`limit_seconds`/`reached`) | `used_seconds` 每 15 秒跳变，持续触发假 `[站点状态变化]` | `get_stage_state` |
| `stars` | 低频累计数值，不决定指代消解 | `get_stage_state` / `list_profiles` |
| `stage_token` | 纯前端渲染自增计数，无业务语义 | `get_stage_state`（调试用） |
| `subtitle_text` / `subtitle_mood` | 长篇鼓励与家长叮嘱文案（可达 160 字），极易撑爆预算 | `get_stage_state` |
| `video_playing` | 纯媒体播放展示态 | `get_stage_state` |
| `localSpeech.endedAt` / `lastSpokenText` / `source` / 长 `currentText` | `endedAt` 为 13 位毫秒时间戳，播完必制造无意义 diff | 实时协同仅需 `speaking: true`；详情查 `get_stage_state` |
| `recent_actions` | 带 Unix `ts` 的数组，与当前关和通关事件高度重复、体积极大 | `get_stage_state` |
| `stage_html_summary` | 与 `stage` / `title` / `template` 完全冗余 | `get_stage_state` |
| `last_game_finish` | 14 字段历史对象；通关瞬间已走 `notifyAgent: true` 摘要直推 | `get_stage_state` |
| `game_progress` | 小题中间进度（带 `updated_at` 抖动） | 仅静默留在本地/`get_stage_state` |
| `voice_route` / `pack_id` / `viewport` | 内部路由与视口尺寸噪音 | `get_stage_state` |

#### 硬预算与结构化防截断保证
- **前端硬预算**：`SDK_PUSH_MAX_CHARS = 200`（JSON 字符数）且 `SDK_PUSH_MAX_BYTES = 380`（UTF-8 字节数）。
- **为什么定 200 字符**：
  - 平台语音/增量上限 480 字符 − header（38~52 字符）= 426~440 字符，即使叠加平台少量字段也绰绰有余；
  - 平台重要事件上限 360 字符 − header+事件摘要（约 120~150 字符）= ~210 字符，将 `app` 控制在 ≤ 200 字符（常规 21~140 字符）可使 `[站点前端事件]` 也 100% 合法完整无截断。
- **结构化裁剪而非字符截断**：若未来字段膨胀超过预算，按 `P6 → P5 → P4 → P3 → 截短 title → 丢 title` 顺序逐项移除低优先级字段，绝不输出非法 JSON；若极端情况下仍超限，兜底返回 `{"stage":"..."}`。
- **语义去重上报**：`SupaiSdkBridge` 对静默上报（`notifyAgent: false`）先计算精简快照的规范化签名；**语义签名未变化时直接跳过无谓推送**，确保心跳、走秒、字幕波动零噪音。

---

### 2.2 第二层：开头一次性指引 + 按需工具拉取（Upfront Guide + Pull）

#### 开头一次性指引（仅在会话建立时注入，不每轮重复）
通过 `site.json` 的 `agent.state_summary_hint` 与 `agent.system_prompt`（同步 `site_agent` 与 `backend/app/tonglu.py`）在常驻助手启动时一次性讲清：
1. **直推字段字典**：告知助手每句只收到极简现场指针（`stage` / `lesson_id` / `title` / `template` / `domain` / `layer` / `rest` / `localSpeech.speaking`），**不要期待每句话里自动带星星数、游玩时长或错题记录**；
2. **按需 Pull 工具地图**：
   - 查星星、今日时长、护眼剩余、家长叮嘱、薄弱点、完整舞台/最近操作、管理员可信身份 → `get_stage_state`
   - 查孩子档案列表与星星进度 → `list_profiles`
   - 按学科/知识点/难度/关键词检索可玩课程与模板 → `list_lessons`
   - 查细粒度学习程度、已掌握汉字与错题记忆 → `get_learning_memory`
   - 查今日发星额度与 7 天重复衰减 → `get_star_quota`
   - 查全站权威知识点大纲与覆盖缺口 → `get_knowledge_coverage`（`view=coverage` 查覆盖率/缺口，`view=catalog` 查权威总清单；后端 `/api/knowledge/catalog` 保持兼容）
3. **`tool_search` / `search_site_apis` 使用边界（回应用户原话 #6）**：
   - 开头工具地图已列出启蒙岛高频接口，**已知接口直接调用 `call_site_api`，平时不要每轮重复调用 `tool_search` / `search_site_apis`，也不需要系统每轮提醒去 search**；
   - 仅在以下特定场景按需检索：
     1. 记不清某站点接口名/参数，或要确认站点是否新增了某能力 → 调 `search_site_apis`；
     2. 需要平台级能力（如按需截图 `site_agent_screenshot`、页内控屏 `site_agent_control`）但记不清参数 → 调 `supai_tool_search`；
     3. 调用接口返回报错和 `correction_hint` 提示查表时 → 按纠偏指引查询。

---

### 2.3 第三层：犯错/异常时才定点提醒（Correction-on-Mistake）

- **平时零说教**：正常成功响应与日常对话消息不塞长篇规则、不每轮重复提醒 `tool_search`。
- **犯错即刻定点纠偏**：当助手调用启蒙岛后端 Agent 接口出错（HTTP 400 / 404 / 409 / 422）时，响应 `detail` 统一附带结构化 `correction_hint` 字段，给出**唯一、具体、可执行的下一步动作**：

| 犯错场景 | 接口 | 状态码 | 定点 `correction_hint` 示例 |
|---|---|---|---|
| 传入不存在的 `lesson_id` | `/api/agent/navigate`、`/api/stage/navigate` | 404 | `未找到关卡「xxx」：请先调用 list_lessons（可传 q / domain / template）查询有效 lesson_id，切勿臆造 ID。` |
| 传入未知 `template` 或漏传 `template` | `/api/agent/navigate` | 422 | `请从 available_templates 选择合法模板名，或调用 list_lessons 查找对应课程；不确定本站接口时可调 search_site_apis。` |
| 按 `query` 未搜到课程 | `/api/agent/navigate` | 404 | `当前关键词未匹配到课程：请调用 list_lessons 浏览可用课程列表后再导航。` |
| 下发非法 `stage_command` 格式或超限 HTML | `/api/agent/command` | 422 | `请检查指令 op（仅支持 stage.show / stage.act / subtitle.speak）与必填字段；记不清参数时可调 search_site_apis 查询 stage_command。` |
| `award_stars` / `keep_score_after_js_inject` 漏传或写错专属 `ack` | `/api/agent/stars/*` | 400 | 保持现有安全校验错误，明确告知缺失的字段与规范要求。 |

---

## 三、统一“开口总控”架构：重大状态变化、沉默权与建议话术（`suggested_speech`）

> **属主 2026-12-26 统一拍板**：在语音通话模式下，只有带 `[say]` 前缀的消息才会朗读给孩子，不带 `[say]` 的思考与普通文本完全静默不出声。因此可以将“重大状态推送”与“站点自动/后台提示语”统一收口到站点助手单一口径。

### 3.1 两大核心原则
1. **重大语义状态变化照推，但允许助手保持沉默**：
   - 换关（`stage_changed`）、整局游戏结束（`game_finished`）、连续卡关（`stage_wrong`）、护眼时间到（`eyecare_reached`）、家长叮嘱（`parent_note`）、`speak_quest` 读错/求助等**真正有语义跃迁的重大节点**，一律用精简零噪音格式推送给站点助手；
   - 助手拥有完全的**沉默权**：若判断当下无需打扰孩子（例如刚说过话、孩子正在专注操作、或页面本身已经一目了然），只消化记录上下文，**不输出 `[say]` 前缀（静默不出声）**，严禁每收到一次状态变化就强行插嘴。
2. **站点自动/后台提示语（`suggested_speech`）在语音通话在线时统一交由 Agent 裁决**：
   - **语音通话离线 / 未连接时**：后端与前端保持原有本地播报（`SubtitleTrack` Web Speech / `/api/tts`），确保无 AI 时启蒙岛 100% 完整可玩；
   - **语音通话在线（AI 实时在线）时**：
     - 后台导演/切关自动发出的建议型提示语（`subtitle.speak` 带 `advisory: true` + `event_kind`，如切关开场白 `lesson_intro`、通关鼓励语 `lesson_completed`、连错安慰语 `stage_wrong`、护眼提醒 `eyecare_reached`、家长叮嘱 `parent_note`）**不再用本地 TTS 硬播与 AI 波波抢话**；
     - 前端仅**静默更新底部字幕文字**供视觉参考，同时将经过盲听零泄题过滤与敏感词脱敏的极简 **`suggested_speech`（≤60 字）** 随重大事件推送给站点助手，由助手做唯一开口总控：**原样 `[say]`、按当下情境换更自然的口吻 `[say]`，或直接沉默不说**；
     - **与 `#821` 显式点读的清晰边界**：孩子主动点击的“听故事 / 听示范 / 点读生字 / 朗读按钮”以及模板内显式交互发声（非 `advisory: true`）仍走 `#821` 单一 `AudioArbiter`（用户 > AI > 本地）即时发声，保证主动点读体验零退化。
     - **通关鼓励防双推**：当 `lesson_completed` 紧跟 `GameFinishBridge` 的 `【游戏结束】` 推送发生时，统一合入或去重，绝不向助手连发两条重复通关事件。

### 3.2 事件通知与上下文推送全量边界矩阵

| 触发源 | 渠道 | `notifyAgent` | 携带载荷 | 语音在线时本地 TTS | 助手开口纪律 |
|---|---|---|---|---|---|
| 用户语音说话 | 平台语音通道自动附带 | — | 极简 Push 快照（首轮全量，后续仅语义 diff，无变化=空） | 不触发 | 正常 `[say]` 回答 |
| 用户文字兜底发言 | `supaiSdk.pushState` | `true` | `summary="小朋友说：..."` + 极简 Push 快照 | 不触发 | 正常回复 |
| 整局游戏结束/通关（`#713`） | `GameFinishBridge` → `supaiSdk.pushState` | `true` | 精简战绩摘要（≤110 字，可附脱敏 `suggested_speech`）+ 极简 Push 快照 | 后台鼓励语静默字幕不硬播 | 夸奖鼓励并顺势引导，或视情沉默 |
| 换关开场建议话术（`lesson_intro`） | `advisory: true` → `supaiSdk.notifyMajorEvent(wakeAgent=false)` | `false` | 极简 Push 快照（含脱敏 `hint`）+ 建议话术摘要（不强行打断唤醒，防快速翻课连环刷屏） | 语音在线仅静默字幕；离线照常本地播报 | 随下次说话或状态变化自然消化，自主决定说不说 |
| 护眼 / 连续卡关 / 家长叮嘱 | `advisory: true` → `supaiSdk.notifyMajorEvent(wakeAgent=true)` | `true` | 极简事件头 + `suggested_speech`（≤60 字，标注可沉默）+ 极简 Push 快照 | 语音在线仅静默字幕；离线照常本地播报 | 自主裁决：`[say]` 说 / 改写说 / 不带 `[say]` 静默消化 |
| `speak_quest` 读错/求助（`#722`） | `SpeakVoiceRouter` → `supaiSdk.pushState` | `true` | 求助摘要（≤110 字）+ 极简 Push 快照 | 读对本地过关 0 打扰 | 温柔教读 |
| 开合弹窗 / 本地显式点读开始或结束 | 静默 `pushState` | `false` | 极简 Push 快照（语义签名去重） | 点读走 `#821` `AudioArbiter` | 仅刷新缓存，绝不打断 |
| 单步点击 / 小题进度 `game_progress` / `playtime` 心跳 / 字幕动画 | **仅自家后端 `/bridge/sync`（Pull 缓存）** | **严禁推送 SDK** | 完整 8KB 快照（供 `get_stage_state` 拉取） | 无 | 彻底与 SDK Push 解耦 |

---

## 四、同路主平台（`acmol/supai`）侧耦合点清单（供主控后续排期）

本目标严格只改 `acmol/kids-island`，通过把启蒙岛侧 SDK Push 快照压至 ≤200 字符且剔除抖动字段，即可在现有平台上立竿见影地根治杂乱、假 diff 与 JSON 截断。经只读源码排查，发现 `acmol/supai` 平台侧仍有 4 处结构性耦合点，建议主控另立目标在 `acmol/supai` 仓根治：

1. **`supai_tool_search` 联合索引当前绑定站点的 `site.json` `api[]`**（`supai/api/platform_routes.py:1995`）：
   - **现状**：`supai_tool_search` 目前只检索平台内置 API，站点自己的接口必须通过 `search_site_apis` 才能搜到，与用户直觉“在站点助手里 `tool_search` 应能搜到本站点自己的东西”存在断层。
   - **建议**：当调用方为站点常驻助手 Task 时，在 `supai_tool_search` 结果中联合检索其绑定站点的 `site.json` `api[]`（附带 `call_site_api` 调用模板），同时保留 `search_site_apis` 兼容。
2. **`_encode_bounded` 改为结构化字段级裁剪，彻底废除字符硬截断**（`supai/core/site_agent.py:1030-1037`）：
   - **现状**：超限时直接 `raw[:budget - 1] + "…"`，必然产出非法半截 JSON。
   - **建议**：优先丢弃 `dom.controls` → `dom.headings` → 次要 `app` 字段，确保输出永远是合法 JSON。
3. **`site-sdk.js` 空闲态 `audioArbiter.toCompactState()` 去除 `endedAt` 抖动**（`supai/web/static/site-sdk.js:2124` & `supai/core/site_agent.py:905-975`）：
   - **现状**：即使站点 `getState()` 已移除 `localSpeech.endedAt`，平台 `site-sdk.js` 自身仲裁器在本地播报结束后仍可能在顶层注入含毫秒时间戳 `endedAt` 的 `localSpeech`，导致跨轮次产生无意义 diff。
   - **建议**：仅在 `speaking: true` 或 3 秒内刚结束且尚未被消费时下发状态，避免毫秒时间戳持续制造 diff。
4. **首次全量状态 `dom` 采集与语音提示语瘦身**（`supai/core/site_agent.py:1061-1131`）：
   - **现状**：首次附带 `dom.headings`/`dom.controls` 易占满 480 字符上限，且重新建连语音时会附带 ~291 字固定通话提示语。
   - **建议**：当站点在 `site.json` 声明 `app` 极简模式或 `state_summary_hint` 时，默认跳过冗余 `dom.headings`/`dom.controls`（改由 `site_agent_get_state` 按需拉取）；通话规则首轮后不再重复注入。
