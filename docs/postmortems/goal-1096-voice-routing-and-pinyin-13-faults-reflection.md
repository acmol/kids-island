# 目标 #1096 深度复盘：启蒙岛语音播报/连麦协调与拼音发音 13 次重复故障反思及九期防复发护栏（VA1~VA6）

> **告警来源**：平台 `repeated_fault_alerts` 重复故障告警——项目「小小AI启蒙岛」（`acmol/kids-island`）在 `voice_site_wakeup` 域近 14 天累计出现 **13 次**同类故障（核心代表：`#707/#812/#837/#939/#947/#950/#987/#989/#1010/#1043/#1064/#1069/#1094`，最新 `#1094` 创建于 `2026-12-31T04:25:20Z`）。
> **核心追问**：为什么仓库已经建成 **8 期 35 条语音护栏（`V1~V35`）+ 5 条幼儿全语音护栏（`K1~K5`）**，依然在 `#1080` 落地不到 12 小时后爆发严重体验事故 `#1094`（拼音 `a` 被 AI TTS 念成英文字母 A，且连麦点击「读题 / 听示范 / 听发音 / 听读音」完全静音无反应）？

---

## 1. 引入问题的 Commit 与时间线对照（严格遵循 #662）

针对最新爆发的第 13 次故障 `#1094`，通过 `git log` 精确溯源，其由**两条独立引入链在 2026-12-31 凌晨合流触发**：

| 引入链 | 引入 Commit（SHA） | 关联 PR / 目标 | 合入时间（UTC） | 首次上线生效窗口 | 引入的具体缺陷 |
|---|---|---|---|---|---|
| **链 A：拼音课程包裸拉丁字母 `speak` 资产缺失** | `86f996c181e613cce5b9fa713a8ce54fad3ea65f` | PR `#32`（`#792`） | `2026-12-22T20:14:21Z` (`2026-12-23 04:14:21 +0800`) | 2026-12-23（早期拼音模块上线） | `courses/pinyin/course-pack.json` 全量 18 课 123 条 `speak` 中有 **119 条直接拼接裸拉丁字母**（如 `"a，张大嘴巴 a a a，阿姨的 ā"`、`b/p/m/f`），且 `audio_url` 覆盖率为 `0/123`；`pinyin_magic.src.html` 未绑定专用普通话拼音音频资产 |
| **链 B1：连麦态方案 A 一刀切吞掉全部本地播报（含用户主动点播）** | `9cbf98173b5e1971b15737ddaf45a86477d8dd5e` | PR `#124`（`#1064`） | `2026-12-30T20:15:00Z` (`2026-12-31 04:15:00 +0800`) | 2026-12-30 晚（v106–v110） | `frontend/app.js:2801` `handleUserDemoSpeak()` 在 `if (isVoiceCallSuppressing())` 分支**未豁免 `userInitiated`**，将用户主动点击「读题/听示范/听发音/听读音」全部静音截留并转交 `forwardTemplateSpeechToAgent()`；同时 `action-sync.js:169` 将 `userInitiated` 归入 `isPrompt` 强发 `template_read_aloud` 给 AI |
| **链 B2：解除 `dedupeKey` 400 阻塞使 `template_read_aloud` 全量抵达 AI** | `de17a5b` | PR `#135`（`#1064` 补丁） | `2026-12-31T01:17:54Z` (`2026-12-31 09:17:54 +0800`) | `2026-12-31T01:20Z`（v110/v113） | 修复了含中文 `dedupeKey` 触发平台 `HTTP 400 (dedupe_key_invalid)` 的问题后，此前被 400 挡在门外的 `template_read_aloud` 真正畅通送达站点助手 AI，直接放大了“AI 念拼音裸字母”和“点读事件反冲 AI”的连锁事故 |
| **伴生链 C：`HELP_HINT_BTN_RE` 误捕获 `btn-hear`** | `dc00cfd` / `#993` | PR `#88` / `#993` | `2026-12-28T18:54:58Z` | 2026-12-29 | `frontend/js/action-sync.js:6` 正则 `HELP_HINT_BTN_RE = /^(?:听提示|帮帮我|求提示)$|btn-guide-hear|btn-.*hear/i` 用宽泛通配 `btn-.*hear` 误命中 `pinyin_magic` 的 `btn-hear`（听示范/听读音），用户一点即触发 `request_hint` + `wakeAgent: true` 强唤醒 AI |

- **首次线上故障发生时间（真实证据）**：`2026-12-31T04:18:52.322484Z`（Task `#3194` 线上语音通话，`pinyin-s1-aoe`，位于 `de17a5b` 上线约 3 小时后）。
- **时间线核验结论**：`86f996c` (12-22 20:14Z) → `9cbf981` (12-30 20:15Z) → `de17a5b` (12-31 01:17Z) → 线上首次触发 `2026-12-31T04:18:52Z`，**引入与部署时间严格早于故障发生时间，因果链完全闭环无冲突**。

---

## 2. 真实复现证据（Task #3194 线上原始日志 + 本地 Chromium 实测，遵循 #669）

### 2.1 Task `#3194` 真实线上原始日志摘录（UTC，已脱敏）
来源：平台只读接口 `GET /web/api/tasks/3194/messages`（2026-12-31 04:18Z–04:22Z，正式站 `https://kids-island.tonglu.ai/`）：

```text
[2026-12-31T04:18:52.322484+00:00] message | [站点重大事件·不可信数据 site=kids-island type=template_read_aloud urgency=normal url=/] 变化：【游戏读题提示】单韵母馆 ① · a o e 开口唱｜自动读题（可 【say】 念出/改说/不说）｜建议话术：a，张大嘴巴 a a a，阿姨的 ā（可沉默）
[2026-12-31T04:19:07.955649+00:00] say     | a，张大嘴巴 a a a，阿姨的 ā。
[2026-12-31T04:19:29.756397+00:00] user    | [通话] 你这个读的不对呀。这个拼音的这个发音是不能直接由这个 AI 说的。因为你发出来都是 A 不是不是那个 a o e 的 a。
[2026-12-31T04:20:03.678675+00:00] message | [站点重大事件·不可信数据 site=kids-island type=template_read_aloud ...] 建议话术：a，张大嘴巴 a a a，阿姨的 ā（可沉默）
[2026-12-31T04:20:07.209674+00:00] message | [站点前端事件·不可信数据 site=kids-island url=/] 事件：【听提示求助】单韵母馆 ① · a o e 开口唱｜孩子点了「听读音」｜act=request_hint:听读音
[2026-12-31T04:20:41.246336+00:00] user    | [act=tap_option:再听一遍题目] 以及我现在点这个读题，听示范，听发音。他都没有反应。...特别是，如果用户点了读题、听示范、听发音的这种场景，你还是要直接播的。
[2026-12-31T04:20:45.049301+00:00] message | [站点重大事件·不可信数据 site=kids-island type=template_read_aloud ...] 建议话术：a，张大嘴巴 a a a，阿姨的 ā（可沉默）
[2026-12-31T04:21:18.660371+00:00] user    | /steer [act=tap_option:听发音] 跟主控说一下吧，你这思考啥呢在那？
```

### 2.2 本地真实服务 + Chromium 100% 复现证据（`master@6ee4658`）
在真实本地 `uvicorn` + SQLite + 无头 Chromium 中模拟连麦态（`voiceCallActive=true`）打开 `pinyin-s1-aoe`，依次点击 `kit-read-aloud`（读题）、`btn-hear`（听示范）、`btn-card-speak`（听发音）：
- **本地真实发声次数**：`ttsCalls === 0`、`audioPlays === 0`、`window.__audit1064.speaks === []`（**点击 3 个主动发声按钮，本地完全无声**）；
- **拦截与事件反冲**：`suppressedCalls` 从 `2` 飙升至 `5`，`forwardedSpeechCount` 从 `1` 飙升至 `4`，`lastDemoDecision = { allowed: false, routedToAgent: true, reason: "routed_to_agent", source: "user_demo" }`，连续将 3 条含裸拉丁字母 `"a，张大嘴巴 a a a，阿姨的 ā"` 且 `suppressLocalSpeech: true` 的 `template_read_aloud` 事件轰炸推送给 AI。

---

## 3. 近 14 天 `voice_site_wakeup` 域 13 次重复故障全景演进表

| 序号 | 日期（UTC） | 目标编号 | 代表 Commit / PR | 故障表象 | 历史修复偏向（单边摆动方向） | 对应护栏期次 |
|---|---|---|---|---|---|---|
| 1 | 2026-12-19 | `#707` | `114975e` (#14) / `fd1a8bf` (#16) | 连麦时站点常规 TTS 与 AI 双播打架 | **向左摆**：通话期粗暴静音站点常规语音 | `#821` 引入 `AudioArbiter`（`df08cdc`） |
| 2 | 2026-12-23 | `#812` | `f31de57` (#43) | SDK/麦克风失败仍亮假绿灯「实时通话中」 | 补前端错误映射 | 一期 `#878` |
| 3 | 2026-12-24 | `#837` | `3624e20` (#45) | 手机端无声且听不到说话（发版丢权/403） | 补 `verify_site_release.py` | 一期 `#878` |
| 4 | 2026-12-26 | `#939` | `a75dcd2` | 慢网 8s 超时回退旧 WS `hello` 帧致 1008 哑火 | 禁旧握手帧 + `standby` 禁绿灯 | 二期 `#944`（`V1~V7`） |
| 5 | 2026-12-26 | `#947` | `53564f1` (#73) | 真机切后台原生采音断流 67s + 半双工锁死 | 补中段断流监测与看门狗 | 三期 `#949`（`V8~V12`） |
| 6 | 2026-12-27 | `#950` | `9c0497f` (#74) | 通话时下方字幕与 AI `[say]` 对不上 | **向左摆**：`agentSayOnly` 禁写本地字幕 | 四期 `#953`（`V13~V17`） |
| 7 | 2026-12-28 | `#987` | `dc00cfd` (#88) | 语音游玩缺按钮交互桥 + 只读探查误判不计分 | 补通用交互桥与只读分类器 | 五期 `#999`（`V18~V22`） |
| 8 | 2026-12-28 | `#989` | `a00e956` (#87) | 结算后 `frontend_eval` 后端队列超时卡顿 | 摘除重叠后端队列 | 五期 `#999`（`V18~V22`） |
| 9 | 2026-12-29 | `#1010` | `b18ea0c` (#94) ~ `b21e84b` (#99) | 关语音后被巡检/远端指令无故自动切关 | **向左摆**：强化关麦阻断与 AST 路由锁 | 六期 `#1018`（`V23~V26`） |
| 10 | 2026-12-30 | `#1043` | `e9aacf0` (#110) | 首页 `stage=companion` 语音打开编程游戏无响应 | **向右摆**：打通首页语音导航与入口 | 七期 `#1046`（`V27~V30`） |
| 11 | 2026-12-30 | `#1064` | `9cbf981` (#124) + `de17a5b` (#135) | 进关/切题未自动读题 + `unknown_action:stage.act` | **再次大幅向左摆**：为保连麦不双播，方案 A 一刀切吞掉 `handleUserDemoSpeak` 全量播报并全转 AI | 八期 `#1080`（`V31~V35`） |
| 12 | 2026-12-30 | `#1069` | `22b4fb0` (#130) | 全关卡 875 课真交互回归覆盖缺口（联动 `#1079` 幼儿全语音） | **向右摆**：全模板加自动读题、小喇叭与 `kit-read-aloud` 按钮 | `K1~K5` + 8 分片 CI E2E |
| 13 | 2026-12-31 | **`#1094`** | 在跑 Task `#3230` | **拼音 `a` 交 AI TTS 读成英文 A；连麦点击读题/听示范/听发音完全无声且反冲 AI** | 暴露“防双播静音 vs 用户点播有声 vs 专用拼音资产”三者混在单一 `if` 里的架构缺失 | **本期 `#1096` 九期护栏（`VA1~VA6`）** |

---

## 4. 深层根因剖析：为什么修“防双播”就杀“点播有声”、修“自动读题”就误让 AI 念拼音？

### 根因一：“二元开关”强行承载“三维正交音频语义”导致的钟摆拉锯效应
过去 14 天，`frontend/app.js` 始终把所有发声请求压缩进单一二元判断 `if (isVoiceCallSuppressing())`：
- **修双播（`#707` / `#950` / `#1064`）**：只要连麦开了就一刀切静音本地、把文本全推给 AI → 结果连**用户显式点击的「🔊 读题 / 听示范 / 听发音 / 听读音」**也一起静音，交互变成哑巴；
- **修无声/哑巴关（`#821` / `#1064` 关麦分支 / `#1079`）**：全模板加上自动读题与点读按钮，但没有区分**通用中文口语**与**拼音单音/外语语音学资产** → 结果一开连麦就把 `"a，张大嘴巴 a a a"` 丢给通用 AI TTS，把汉语拼音读成了英文字母 **"A"**！

### 根因二：前 8 期护栏（`V1~V35` + `K1~K5`）的 3 个结构性盲区
1. **只验“有没有播报按钮”（`V32`/`K2`），没验“连麦态点击按钮是否真出声”**：`test_goal1064_auto_read_aloud_e2e.py` 甚至反过来把“通话态本地播放严格 === 0、全部转交波波”写成了正向通过断言！
2. **只验“课程包有 `speak` 字段”，没验“拼音 `speak` 含裸拉丁字母且缺专用音频资产”**：全量 18 课 123 条拼音 `speak` 中 119 条含裸拉丁字母、0 条挂 `audio_url`，此前零门禁拦截。
3. **只验“显式听提示走 `user_help_hint`”（`V20`），没验“正则别误伤显式播音按钮”**：`action-sync.js:6` 的 `btn-.*hear` 正则把 `pinyin_magic` 的 `btn-hear`（听示范/听读音）错归为向 AI 求助，导致点一次听示范不仅本地静音，还发 `wakeAgent: true` 强行打断 AI 对话。

### 根因三：全仓同构盲区额外检出（`VA5` 新捕获）
本轮对全部 24 套 `templates_src/*.src.html` + `stage_count.html` 地毯式扫描，还额外捕获 2 处同构盲区：
1. `templates_src/ai_roleplay_world.src.html`（PR `#132` 新增）：未调用 `Kit.setReadAloud(...)`；
2. `templates_src/story_theater.src.html`（L116 / L211）：用户点击场景元素触发 `Kit.sfx.pop(); Kit.speak(k.say)` 与 `Kit.sfx.step(lit); Kit.speak(t)` 未显式传 `{ userInitiated: true }`，在连麦态下同样会被误当作自动播报截留。

---

## 5. 本期防复发架构：声明式三通道音频路由契约与九期护栏（`VA1~VA6`）

### 5.1 三通道正交路由契约（真相源：`tools/voice_audio_routing_contract.json`）

| 通道标识 | 覆盖场景 | 连麦中（`voice_call_on`） | 未连麦（`voice_call_off`） |
|---|---|---|---|
| **`user_explicit_click`** | 用户主动点击「🔊 读题」「再听一遍」「听示范」「听发音」「听读音」「点波波」「点提示栏」「防误触小喇叭」 | **必须 0ms 本地直接播放**；**严禁**发 `template_read_aloud` 或 `request_hint(wakeAgent:true)` 反冲 AI；允许静默同步状态；保留 `agentSayOnly` 字幕不串写与人声/AI 毫秒级打断 | 0ms 本地直接播放；非盲听更新字幕 |
| **`pinyin_phonetic`** | 汉语拼音单音、声母、韵母、声调、整体认读及拼音示范发音（`pinyin_magic` 与 `courses/pinyin/`） | **严禁**将裸拉丁字母交由通用 AI TTS 朗读；必须由页面本地播放标准普通话拼音音频资产或中文安全映射 | 本地播放标准普通话拼音音频资产或中文安全映射；严禁裸字母丢通用 TTS |
| **`auto_enter_prompt`** | 非拼音关的系统自动进关读题、切题自动播报与自动提示 | 经 `AudioArbiter` 受控协调（或受控转 AI，严禁越界拦截 `user_explicit_click` 与 `pinyin_phonetic`），守住 `activeSpeakerCount <= 1` 零双播 | 经 `AudioArbiter` 自动本地播报，支持手势解锁补播 |

### 5.2 九期静态与语义护栏矩阵（`tools/check_voice_audio_routing_guardrails.py`）

| 规则 | 守卫核心 | 债务模式 | 阻断的历史/同类故障 |
|---|---|---|---|
| **`VA1`** | 校验 `tools/voice_audio_routing_contract.json` 三通道策略矩阵与 4 项安全不变量不可被篡改 | **严格零债务** | 防止后续改动悄悄改松三通道红线 |
| **`VA2`** | 解析 `frontend/app.js:handleUserDemoSpeak` 与 `frontend/js/action-sync.js`，禁连麦吞掉 `userInitiated`、禁主动点播转 `template_read_aloud`、禁 `HELP_HINT_BTN_RE` 误捕获 `btn-hear` 等显式播音按钮 | 棘轮锁定 `#1094` 3 条在途债务 | 彻底阻断 `#1094` 主动点播无声与反冲 AI |
| **`VA3`** | 三层检查拼音链路：路由层拼音隔离门控 + `pinyin_magic` 专用拼音音频/通道标记 + `courses/pinyin/course-pack.json` 18 课逐课裸拉丁字母审计 | 棘轮锁定 `#1094` 20 条在途债务（含 18 课 119 处 `speak`），严禁任何新课新增 | 彻底阻断拼音 `a` 念成英文 A |
| **`VA4`** | 守护 `AudioArbiter` 优先级/零叠音审计、`audio.js` 打断与手势补播、`handleUserDemoSpeak` 自动读题防双播分支、`action-sync.js` 家长私密与盲听脱敏 | 零债务 | 防止修 `#1094` 时倒退回 `#707` 双播或破坏安全边界 |
| **`VA5`** | 全站 25 套模板 + `kit.js` 主动点播审计（`kit.js` 零债务，`ai_roleplay_world` 与 `story_theater` 存量 2 条棘轮锁定） | 棘轮严控不扩张 | 防止新增模板漏接 `setReadAloud` 或漏标 `userInitiated: true` |
| **`VA6`** | 自完备文件清单、CI 接线、复盘与规范文档关键条款、新增测试零固定等待 | **严格零债务** | 防止门禁被摘除或文档退化 |

---

## 6. 与 `#1094`（Task #3230）零冲突协作与清债路线

1. **零文件冲突隔离**：本目标 `#1096` 不修改 `#1094` 占用的运行时业务文件（`frontend/app.js`、`action-sync.js`、`audio.js`、`templates_src/pinyin_magic.src.html`、`courses/pinyin/course-pack.json`、`frontend/dist/*`），所有代码与测试均为全新独立文件，仅在 `.github/workflows/backend-tests.yml` 追加 1 个门禁步骤。
2. **自动清债与严格化**：
   - 待 `#1094`（Task `#3230`）PR 合入 `master` 后，23 条 `#1094` 归属债务将自动转为 `RETIRED DEBT`；
   - 随后补齐 `ai_roleplay_world` 的 `Kit.setReadAloud` 与 `story_theater` 的 2 处 `userInitiated: true`（共 3 行小修），即可将 `.github/workflows/backend-tests.yml` 切换为 `python tools/check_voice_audio_routing_guardrails.py --strict-no-debt` 永久锁死零债务。
