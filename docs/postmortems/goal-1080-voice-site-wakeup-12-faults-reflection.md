# 目标 #1080 深度复盘：启蒙岛 `voice_site_wakeup` 近 14 天 12+ 次重复故障系统性反思与八期护栏（V31~V35 + I1~I8）

> **告警来源**：平台主动检查 `repeated_fault_alerts` 告警——项目「小小AI启蒙岛」（`acmol/kids-island`）在 `voice_site_wakeup` 域（语音通话 / 托管站点唤醒与音频）近 14 天内反复出现 **12 次以上同类故障**（核心代表：`#707/#812/#837/#939/#947/#950/#972/#977/#987/#989/#1010/#1033/#1040/#1043/#1045/#1052/#1060/#1061/#1064/#1069/#1079`）。
> **复盘目标**：跳出“头痛医头”的单点补丁循环，回答**“为什么已经建成 7 期 30 条语音护栏（V1~V30）仍屡修屡犯？”**，并落地与在跑目标 `#1064/#1065/#1069/#1079` 零冲突的工程级防复发护栏。

---

## 1. 近 14 天 12+ 次故障完整演进时间线

| 序号 | 日期（UTC） | 目标编号 | 关联 PR / Commit | 核心故障现象 | 所属防线期次 |
|---|---|---|---|---|---|
| 1 | 2026-12-19 | `#707` | 早期音频仲裁前 | 语音通话期间站点自带常规语音未关闭，双路打架与麦克风回采 | `#821` 引入 `AudioArbiter`（`df08cdc`） |
| 2 | 2026-12-23 | `#812` | 语音状态误显修复 | SDK 建连或麦克风权限失败时，顶栏仍假绿灯显示「实时通话中」 | `#878` 语音一期（PR #59） |
| 3 | 2026-12-24 | `#837` | `3624e20` (PR #45) | 手机端既没声音也听不到用户说话（发版丢权、`Permissions-Policy` 403、假绿灯） | `#878` 语音一期 + `verify_site_release.py` |
| 4 | 2026-12-26 | `#939` | `a75dcd2` 配套修复 | 慢网 8s 超时回退废弃 WS `hello` 帧致 1008 哑火、standby 假绿灯、弹窗重复按钮 | `#944` 语音二期（`V1~V7`） |
| 5 | 2026-12-26 | `#947` | `53564f1` (PR #73) | 真实手机通话完全听不到声音且说话收不到（Android WebView 断流、半双工死锁、首屏阻塞） | `#949` 语音三期（`V8~V12`） |
| 6 | 2026-12-27 | `#950` | PR #74 | 开启通话/站点助手时，下方文字提示与波波实际 `[say]` 语音对不上，本地机器提示覆盖字幕 | `#953` 语音四期（`V13~V17`） |
| 7 | 2026-12-27~28 | `#972` / `#977` | `9580aeb` (PR #85) | 关麦后仍向站点助手发消息；冷启动单击 `#btn-call` 竞态停「准备中」；关麦字幕错乱 | `#979` 体验二期 + `#992`/`#993` |
| 8 | 2026-12-28 | `#987` | `dc00cfd` (PR #88) | 纯语音游玩缺通用按钮交互桥；助手只读探查触发 `tainted_by_ai=true` 误判不计分 | `#999` 语音五期（`V18~V22`） |
| 9 | 2026-12-28 | `#989` | `a00e956` (PR #87) | 游戏结算后 `frontend_eval` 回执超时（`ack:false, timed_out:true`）拖垮语音响应 | `#999` 语音五期（摘除重叠后端队列） |
| 10 | 2026-12-29 | `#1010` | `b18ea0c` (PR #94) / `d22276b` (PR #97) / `8615669` (PR #98) / `b21e84b` (PR #99) | 关语音通话后玩着玩着自动切关；连发 4 个 PR 才堵完多写入口、反代剥离 Header 与跨 tab 串台 | `#1018` 语音六期（`V23~V26`） |
| 11 | 2026-12-29~30 | `#1033` / `#1040` / `#1043` / `#1045` | `a76734f` (#102) / `b036837` (#108) / `e9aacf0` (#110) / `4955a28` (#111) | 关麦冷启动顶栏误显「准备中」；0 星通关字幕误报得星；首页 `stage=companion` 语音打开编程游戏卡 30s 无响应；只读校验误判 | `#1046` 语音七期（`V27~V30`）+ `#1047` 清债 |
| 12 | 2026-12-30（最新） | `#1052` / `#1060` / `#1061` / `#1064` / `#1069` / `#1079` | `b47c54a` (#115) / `53ce58c` (#118) / `ab1aa9f` (#120) / PR #124（在跑） | `speak_quest` 关麦文案写反；状态/轮询请求风暴；**切关字幕轨残留（#1061）**；**进关/切题未自动读题 + `stage.act read_aloud` 报 `unknown_action:stage.act`（#1064）**；全关卡真交互与低龄全语音覆盖缺口（`#1069/#1079`） | **本期 `#1080` 语音八期（`V31~V35` + `I1~I8`）** |

---

## 2. 故障模式分类矩阵（5 大域 × 历史故障 × 现存盲区 × 八期护栏映射）

| 故障模式域 | 覆盖历史故障 | 典型故障机理 | 前 7 期（V1~V30）遗留盲区 | 本期（#1080）防复发落地 |
|---|---|---|---|---|
| **M1. 音频仲裁冲突** | `#707`、`#821`、`#947`、`#1064`、`#1079` | 本地播报、AI 语音、用户开口、视频与模板 iframe 各自发声；半双工死锁；切关后延迟播报诈尸 | 仅检 `AudioArbiter` 存在与看门狗，未校验全量 8 条运行期不变量；未检模板层是否私调 `speechSynthesis.speak`/`new Audio`；未检 `stopLocalSpeech` 清理 `_deferredPrompt` 与 `_schedulePlatformTtsAfterLoad` 重检 | `audio-arbiter-invariants.js`（`I1/I2/I4/I7`）+ `V32`（零容忍禁绕过仲裁）+ `V33`（延迟队列与 load 门控棘轮守卫） |
| **M2. 读题与字幕竞态** | `#950`、`#1040`、`#1052`、`#1061`、`#1064`、`#1079` | 通话态本地提示覆写 Agent `[say]` 字幕；0 星结算字幕报得星；切关不清空旧字幕轨；23 模板缺自动读题与 `read_aloud` 重读 | `V13~V17` 只守 DOM 单写口，`V29` 只守结算字段，未守全模板 `Kit.speak` + `read_aloud` 覆盖，也未守切关后字幕轨零残留不变量 | `I5`（Agent Say 纯度）+ `I6`（切关零残留）+ `I8`（防 `[say]` 前缀与敏感令牌泄露）+ `V32` 模板矩阵 + `V33` 切关 `resetSubtitleForStage` 覆盖 |
| **M3. 未连麦 / 连麦唤醒链路** | `#812`、`#939`、`#947`、`#972`、`#977`、`#1010`、`#1033`、`#1043`、`#1052` | SDK/麦克风失败仍显绿灯；慢网退化旧握手；关麦冷启动误显「准备中」；关麦后仍外发事件或被远端切关；开麦首页缺入口 | 前期聚焦负向阻断（防误切/防串台），动作协议缺乏四方闭环校验；`voice.js` 与 `supai-sdk-bridge.js` 双通道状态同步复杂易失步 | `I3`（关麦态零幽灵态）+ `V31`（四层动作协议闭环）+ `V34`（单 WS 所有权守卫与关麦远端阻断） |
| **M4. 托管站点代理与权限** | `#837`、`#987`、`#989`、`#1010`（PR #98）、`#1045`、`#1060` | 发版丢 `permissions`/`platform_scopes`；反代剥离自定义 HTTP Header（`X-Kids-Client-Secret`）致 403；后端重叠 `frontend_eval` 队列超时；401 持续轮询风暴 | 仅在单个 PR 内加单测，缺少跨端点 AST 静态校验反代双通道密钥、`frontend_eval` 禁回流与 401 停轮询门禁 | `V34`（后端 AST 校验 `_read_client_secret` 双通道 + 全写路由验签 + 禁 `frontend_eval` 回流 + 401 分类）+ FastAPI 真实 200/403 安全单测 |
| **M5. 切关 / 切态旧态残留** | `#972`、`#987`、`#1010`、`#1061`、`#1064`、`#1069` | 切关后旧字幕、旧播报、旧 `_deferredPrompt`、旧 `gameSession`、旧 `client_id` 跨关污染；缺少全关卡真实交互回归 | `AudioArbiter.stopLocalSpeech()` 漏清 `_deferredPrompt`（本期 Chromium 实测复现：切关后待 AI 结束旧关题目在新关诈尸播报）；E2E 覆盖不均且曾依赖脆弱固定等待 | `I6`（切关零残留断言）+ `V33`（全切关入口与 `_deferredPrompt` 清理守卫）+ `V35`（E2E 零固定等待自完备）+ 双视口切关 E2E 回归 |

---

## 3. 深挖“为何 7 期 30 条护栏后仍屡修屡犯”的 5 大架构与验收根因

### 根因 1：壳层补丁式思维 vs 四层跨域协议漂移
启蒙岛语音与舞台交互横跨 **4 个独立边界**：
1. 平台清单层（`site.json` `api[]` + `agent.system_prompt`）
2. 壳层桥接层（`frontend/js/supai-sdk-bridge.js` + `frontend/js/sdk-actions.js`）
3. 后端代理与状态层（`backend/app/main.py` + `stage.py` + `director.py`）
4. 沙箱模板层（`templates_src/kit.js` + 23 个 `templates_src/*.src.html`）

前 7 期护栏（`V1~V30`）每次只针对“上次爆雷的那一层”加正则规则，**从未把四层动作名、路由与能力矩阵做端到端闭环校验**。
- **实锤证据（实验 E2）**：`frontend/js/sdk-actions.js:6` 在 `SUPPORTED_LOCAL_STAGE_OPS` 中声明了 `"stage.act"`，但 `runSupaiSdkAction(name, params)` 根本没有 `name === "stage.act"` 分支；真实 Chromium 调用 `runSupaiSdkAction('stage.act', { op: 'read_aloud' })` 直接返回 `{'ok': False, 'error': 'unknown_action:stage.act'}`——这就是 `#1064` 线上站点助手喊不动模板读题的直接元凶，而 `V1~V30` 全部绿灯！

### 根因 2：状态机只记指标不验不变量，隐藏竞态靠人工踩雷
`frontend/js/audio-arbiter.js` 虽实现了 `AudioArbiter` 并统计了 `overlapViolations`，但缺少**跨 `AudioArbiter + SubtitleTrack + 阶段切换` 的统一状态机不变量断言器**。
- **实锤证据（实验 E3）**：本轮代码审计与真实 Chromium 复现直接挖出一个前 7 期从未发现的跨关诈尸竞态：
  - `audio-arbiter.js:380-390` 的 `stopLocalSpeech()`（以及 `_finalizeLocalSpeech`）**未调用 `_clearDeferred()`**；
  - 当 AI 正在说话时，关卡 A 的 `essentialPrompt` 进入 `_deferredPrompt`；紧接着切到关卡 B（调用 `stopSpeech()`），`hasDeferredPrompt` 仍为 `true`；AI 说完后 `setAiSpeaking(false)` 触发 `_scheduleDeferredFlush()`，**关卡 A 的旧题目就在关卡 B 里诈尸播报出来！**
- **同构盲区**：`audio.js:649-669` 的 `_schedulePlatformTtsAfterLoad()` 在窗口 `load` 完成后只检查 `token !== this.token || this.state.voiceCallActive`，漏检 `videoPlaying` / `aiSpeaking` / `userSpeaking`。

### 根因 3：“负向防误触”与“正向可达性/覆盖度”长期单边失衡
- `#1010`/`#1018`（六期）全力封堵“关麦不误切、巡检不串台”，结果紧接着在 `#1043` 暴露“开麦首页打不开编程游戏”；
- `#821`/`#950`/`#953` 全力防止“双声打架、本地字幕覆盖 Agent say”，结果在 `#1064`/`#1079` 暴露“大量模板进关/切题压根不自动读题、7 个模板缺 `read_aloud`/重读入口、不识字幼儿只能盲猜”。
- **根治之道**：任何负向门禁都必须配对一条正向覆盖矩阵（如 `V32` 同时守「禁绕过仲裁（负向）」与「全模板必有 `Kit.speak` + `read_aloud`（正向）」）。

### 根因 4：反代透明假设破产 + 双通道演进遗留债
- 托管站点经同路平台反代转发时，自定义 HTTP Header 可能被反代清洗（`#1010` PR #98 才被迫补 JSON body `client_secret` 兼容）；
- 历史演进遗留了两条语音建连路径（`voice.js` 与 `supai-sdk-bridge.js`）以及曾并存的后端 `frontend_eval` 队列与同源 `site_agent_control`（`#989`），一旦缺乏 AST 级静态门禁锁死，后续改动极易回流。

### 根因 5：测试分层缺口——只测“快乐路径单关”，缺“跨关状态机压力 + 真交互遍历”
- 此前 E2E 多停留在单关默认态验证，直到 `#1061` 才暴露跨关字幕残留、`#1069` 才补全全关卡真实点击/拖拽回归；
- 同时并行 PR 高频改动同一批热点文件（`frontend/app.js`、`audio.js`、`frontend/dist/*`、`templates/*`），若护栏脚本本身没有**棘轮基线（Ratchet）+ 文件边界隔离**机制，就会在合并冲突中反复回退或延迟落地。

---

## 4. 本期工程级防复发护栏总览（八期 `V31~V35` + 运行时 `I1~I8`）

| 护栏组件 | 文件路径 | 守卫核心内容 | 防止哪类故障复发 |
|---|---|---|---|
| **运行时不变量校验器（I1~I8）** | `frontend/js/audio-arbiter-invariants.js` | 8 条硬不变量（`I1_SINGLE_ACTIVE_SPEAKER`、`I2_PRIORITY_DOMINANCE`、`I3_VOICE_OFF_NO_GHOST_AI_OR_AGENT_LOCK`、`I4_VIDEO_PREEMPTS_LOCAL_AND_DEFERRED`、`I5_AGENT_SAY_ONLY_CHANNEL_PURITY`、`I6_STAGE_SWITCH_ZERO_RESIDUAL`、`I7_LOCAL_SPEECH_CONSISTENCY`、`I8_NO_SENSITIVE_TOKEN_OR_SAY_TAG_LEAK`）+ `assertAudioArbiterInvariants` + 无侵入转移探针 `createArbiterTransitionProbe`（0 字节首屏回流） | M1 音频叠音、M2 字幕串台/泄密、M3 关麦幽灵态、M5 切关残留与诈尸播报 |
| **八期静态与契约门禁（V31~V35）** | `tools/check_voice_wakeup_v8_guardrails.py` + `tools/voice_wakeup_v8_baseline.json` | `V31` 四层动作协议闭环、`V32` 23 模板音频与 `read_aloud` 矩阵、`V33` 切关与仲裁清理、`V34` 反代双通道鉴权与双 WS 互斥、`V35` 自完备与零固定等待 | 阻断 `#950/#987/#989/#1010/#1043/#1060/#1061/#1064/#1079` 同构回归，精确锁定 9 条存量待清零债务 |
| **CI 硬门禁接线** | `.github/workflows/backend-tests.yml` | PR / push 自动执行 `python tools/check_voice_wakeup_v8_guardrails.py` | 防止任何新 PR 引入新债务或绕过门禁 |
| **后端单测 + 变异击杀 + 安全验证** | `backend/tests/test_goal1080_voice_wakeup_v8_guardrails.py` | 全量 V31~V35 临时副本反向变异击杀（逐规则证明改坏必红）、敏感 Token / `[say]` 清洗验证、FastAPI 真实反代 `client_secret` 200 vs 403 越权测试 | 确保护栏本身真实有效、反代安全边界不退化 |
| **真浏览器 E2E 状态机与双视口守卫** | `frontend_tests/test_goal1080_audio_arbiter_and_wakeup_invariants_e2e.py` | 真实 uvicorn + SQLite + Chromium：I1~I8 压力状态转移 + 违例精准拦截（含实测抓捕 `stopLocalSpeech` 诈尸竞态）+ `1024×768` / `352×626` 双视口切关与通话态字幕实测（0 处未标注固定等待） | 端到端验证壳层、仲裁器与双视口零残留 |
| **开发者防坑架构铁律手册** | `docs/design/voice-audio-wakeup-invariants.md` | 面向全员的 8 条不变量红线、四层协议修改 Checklist、反代与模板规范、PR 前自检命令 | 消除团队知识盲区，降低新功能踩坑率 |

---

## 5. 与在跑目标 `#1064 / #1065 / #1069 / #1079` 的边界隔离与清债路线

1. **严格零文件冲突边界**：本期所有代码、测试与文档均为全新独立文件，仅在 `.github/workflows/backend-tests.yml` 追加 2 行步骤；完全不修改 PR #124（`#1064`）与 PR #122（`#1065`）占用的 `frontend/app.js`、`audio.js`、`audio-arbiter.js`、`sdk-actions.js`、`supai-sdk-bridge.js`、`frontend/dist/*`、`templates*/*`、`site.json` 与 `backend/app/*`。
2. **存量债务棘轮清零路线**：
   - `V31:sdk_actions_missing_direct_stage_act_route` 与 `V32:template_missing_read_aloud:*`（6 个模板）将在 `#1064`（PR #124）及 `#1079` 合入 `master` 后自动转为 `RETIRED DEBT`；
   - `V33:audio_arbiter_stop_missing_clear_deferred` 与 `V33:audio_load_gate_missing_arbiter_recheck`（本轮实测新挖出的 2 处真实隐患）将在 PR #124 合入后由 10 行级清债小 PR 彻底修复，随后切换 CI 为 `python tools/check_voice_wakeup_v8_guardrails.py --strict-no-debt` 锁死零债务。
