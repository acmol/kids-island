# 小小AI启蒙岛 · 语音通话 / 托管站点唤醒 / 音频仲裁防坑架构铁律手册

> 本文档由目标 `#1080` 沉淀，面向所有参与 `acmol/kids-island` 开发的工程师与 AI Agent。
> 凡改动语音通话、托管站点 SDK、音频/TTS、底部字幕轨、切关导航或游戏模板语音交互前，**必须逐条核对以下硬约束**，并在提 PR 前跑完文末自检命令。

---

## 1. 音频仲裁与字幕状态机 8 条硬不变量（`I1~I8`）

由独立模块 `frontend/js/audio-arbiter-invariants.js` 定义与强制校验：

| 编号 | 不变量名称 | 硬性约束 | 违规典型后果 |
|---|---|---|---|
| `I1` | `I1_SINGLE_ACTIVE_SPEAKER` | 任意时刻 `activeSpeakerCount <= 1`（`userSpeaking` / `aiSpeaking` / `localSpeaking` 互斥），且 `metrics.overlapViolations === 0` | 双声打架、麦克风回采死循环（`#707/#821`） |
| `I2` | `I2_PRIORITY_DOMINANCE` | `activeChannel` 严格按 `user > ai > local > none` 裁决 | 本地读题盖过孩子说话或波波回复 |
| `I3` | `I3_VOICE_OFF_NO_GHOST_AI_OR_AGENT_LOCK` | `voiceCallActive === false` 时必有 `!aiSpeaking && !userSpeaking && !hasDeferredPrompt && !subtitle.agentSayOnly` | 关麦后字幕永久锁死或顶栏假绿灯（`#812/#972/#1033`） |
| `I4` | `I4_VIDEO_PREEMPTS_LOCAL_AND_DEFERRED` | `videoPlaying === true` 时必有 `!localSpeaking && !hasDeferredPrompt` | 视频声音与本地旁白叠音 |
| `I5` | `I5_AGENT_SAY_ONLY_CHANNEL_PURITY` | `voiceCallActive && agentSayOnly` 时，`subtitle.source` 仅允许 `"none"` 或 `"agent_say"` | 开启通话时本地机器提示覆盖波波 `[say]` 字幕（`#950`） |
| `I6` | `I6_STAGE_SWITCH_ZERO_RESIDUAL` | 切关 / 回首页（`stage_switch`）后必有 `!localSpeaking && !hasDeferredPrompt && !subtitle.pending`，且非通话态不残留上一关字幕文本 | 切关字幕轨残留（`#1061`）及旧关延迟队列在新关诈尸播报（`#1080` 实测发现） |
| `I7` | `I7_LOCAL_SPEECH_CONSISTENCY` | `localSpeaking === localSpeech.speaking`，且 `!localSpeaking` 时 `localSpeech.currentText === ""` | 推送给站点助手的 `localSpeech` 卡死为 `speaking:true` 导致半双工静默 |
| `I8` | `I8_NO_SENSITIVE_TOKEN_OR_SAY_TAG_LEAK` | `localSpeech` 与 `subtitle.text` 严禁包含 `Bearer` / `supai_session=` / `x-supai-token` / `parent_token` / `cookie=` 或残留 `[say]` / `【say】` 协议标记 | 凭证泄露或工程黑话暴露给儿童（`#720/#821`） |

---

## 2. 四层动作协议闭环铁律（`V31`）

凡新增或修改站点助手可调用的舞台控制动作，必须同步保证 **4 处闭环一致**：
1. **`site.json`**（`api[]` 声明 + 关键参数必须有清晰 `description` + `agent.system_prompt` 提及的动作名必须真实存在）；
2. **`frontend/js/supai-sdk-bridge.js`**（`const actions = { ... }` 注册项指向的 `_runAction(target)` 必须闭合）；
3. **`frontend/js/sdk-actions.js`**（`SUPPORTED_LOCAL_STAGE_OPS` 与 `runSupaiSdkAction(name, params)` 必须提供显式路由，**严禁声明在 Set 里却在分发器落入 `unknown_action:*`**，复盘 `#1064`）；
4. **`templates_src/kit.js` 与 `templates_src/*.src.html`**（模板端动作处理器与壳层协议名完全一致）。

---

## 3. 模板层音频与幼儿全语音红线（`V32`）

1. **严禁绕过 `AudioArbiter`**：任何 `templates_src/*.src.html` 绝对禁止直接调用 `window.speechSynthesis.speak(...)` 或 `new Audio(...)`；全部人声播报必须经 `Kit.speak()` → `Kit.emit("stage.demo_speak", ...)` 交由顶层父窗口 `AudioArbiter` 统一仲裁。
2. **禁止哑巴模板**：每个互动模板必须具备通过 `Kit.speak` 或 `Kit.say(..., { speak: ... })` 的语音触发，以及可重播当前题目的 `read_aloud` / 重读能力（供不识字幼儿与站点助手按需重读）。
3. **修改模板后必须同步产物**：改完 `templates_src/*` 必须执行 `python tools/build_templates.py` 并通过 `--check`。

---

## 4. 切关与延迟音频原子清理铁律（`V33`）

1. **全切关入口统一走 `resetSubtitleForStage`**：`navigateToLesson`、`showWelcomeCompanion`、`applyCommand(stage.show)` 及任何未来新增的切舞台入口，必须同步停止旧本地播报并按当前通话态正确清理旧字幕。
2. **停止本地播报必须清延迟队列**：任何显式 `stopLocalSpeech` / 切关清理动作必须同步清空 `_deferredPrompt`，严禁让关卡 A 的延迟播报在关卡 B 中被 `setAiSpeaking(false)` 唤醒诈尸。
3. **异步延迟恢复回调必须重检全部高优先级门控**：如 `_schedulePlatformTtsAfterLoad` 等异步延迟执行点，恢复前必须重新检查 `token`、`voiceCallActive`、`videoPlaying`、`aiSpeaking`、`userSpeaking`。
4. **首屏预算红线**：调试/审计/不变量模块（如 `audio-arbiter-invariants.js`）保持按需动态 `import()`，严禁被 `frontend/app.js` 顶层静态引入导致突破 V9 154 KB 静态壳预算。

---

## 5. 托管站点反代、权限与单 WS 边界铁律（`V34`）

1. **反代双通道密钥兼容**：所有需校验 `client_secret` 的前后端接口（`/api/stage/navigate`、`/api/stage/command` 等），前端同时传 JSON body `client_secret` 与 `X-Kids-Client-Secret` Header，后端通过 `_read_client_secret(request, body.client_secret)` 优先读 body、回退读 Header，彻底免疫反向代理剥离自定义头引发 403（复盘 `#1010` PR #98）。
2. **关麦严禁远端切关**：`/api/agent/navigate`、`/api/agent/command` 等所有远端舞台写路由，必须经 `_guard_agent_stage_switch_voice_on` 校验；目标端处于显式关语音态时硬返回 HTTP 409。
3. **严禁重造重叠后端队列 `frontend_eval`**：`site.json` `api[]` 严禁再注册 `/api/agent/frontend/eval`，前端探查/改画一律走同源 `site_agent_control(action="stage_eval")` 或结构化 `get_stage_state` / `click_stage_action`（复盘 `#989`）。
4. **单 WS 互斥所有权 + 401 停轮询**：托管域下 `window.__kidsSupaiSdkVoiceOwned` 生效时，`voice.js` 严禁建立第二条 WebSocket；遇到 HTTP 401 立即归类为 `auth_expired` 并抑制轮询，严禁退化为高频请求风暴（复盘 `#1060`）。
5. **发版防丢权**：构建与上线前必跑 `tools/build_site_zip.py` + `tools/verify_site_release.py`，并在正式站核对 `permissions` / `platform_scopes` / `agent` 未丢权。

---

## 6. 开发者 PR 提交前防坑 Checklist

- [ ] 新增/修改语音或舞台动作时，已核对 `site.json` / `supai-sdk-bridge.js` / `sdk-actions.js` / `kit.js` 四方动作名闭合（`V31`）。
- [ ] 新增/修改模板时，0 处裸调 `speechSynthesis.speak` / `new Audio`，具备进关语音与 `read_aloud`（`V32`）。
- [ ] 涉及切关、音频、字幕或延迟回调的改动，已核对 `I1~I8` 全部不变量（`V33`）。
- [ ] 涉及舞台/助手 API 路由的改动，已兼容 JSON body `client_secret` 并守住关麦 409 与反代边界（`V34`）。
- [ ] 涉及读题、连麦静音抑制或拼音/语音课程包改动时，已核对三通道正交路由契约（`user_explicit_click` / `pinyin_phonetic` / `auto_enter_prompt`，`VA1~VA6`）。
- [ ] 新增 Playwright E2E 严格遵守 0 处未标注 `wait_for_timeout` / `sleep`（`V25` / `V35`）。
- [ ] 提交前本地全绿跑完以下命令：
  ```bash
  python tools/build_templates.py --check
  python tools/build_frontend.py --check
  python tools/check_voice_wakeup_guardrails.py --strict-no-debt
  python tools/check_voice_wakeup_v3_guardrails.py
  python tools/check_voice_wakeup_v4_guardrails.py
  python tools/check_voice_wakeup_v5_guardrails.py
  python tools/check_voice_wakeup_v6_guardrails.py
  python tools/check_voice_wakeup_v7_guardrails.py --strict-no-debt
  python tools/check_voice_wakeup_v8_guardrails.py
  python tools/check_voice_audio_routing_guardrails.py
  python tools/check_voice_broadcast_guardrails.py
  pytest backend/tests/test_goal1080_voice_wakeup_v8_guardrails.py backend/tests/test_goal1096_voice_audio_routing_guardrails.py backend/tests/test_goal1125_voice_broadcast_guardrails.py -v
  pytest frontend_tests/test_goal1080_audio_arbiter_and_wakeup_invariants_e2e.py frontend_tests/test_goal1125_voice_broadcast_e2e_guardrails.py -v
  ```

---

## 7. 声明式三通道音频路由与拼音禁走 AI TTS 铁律（#1096 · `VA1~VA6`）

由 `tools/voice_audio_routing_contract.json` 与 `tools/check_voice_audio_routing_guardrails.py` 强制守护：

1. **`user_explicit_click`（用户主动点击播音）**：点击「🔊 读题」「再听一遍」「听示范」「听发音」「听读音」「防误触小喇叭」「波波头像」「底部提示栏」时，**无论是否连麦都必须 0ms 本地播放**，严禁被 `isVoiceCallSuppressing()` 一刀切吞音，严禁反冲 `template_read_aloud`，严禁被 `HELP_HINT_BTN_RE` 误捕获为 `request_hint` 强唤醒 AI。
2. **`pinyin_phonetic`（汉语拼音单音/声韵母）**：严禁将包含裸拉丁字母（`a/o/e/i/u/ü/b/p/m/f...`）的拼音发音文本交由通用 AI TTS 朗读成英文字母；必须绑定专用标准普通话拼音音频资产或中文安全映射并在页面本地播放。
3. **`auto_enter_prompt`（系统自动进关读题）**：在连麦态下受控协调防双播（守住 `AudioArbiter` `activeSpeakerCount <= 1`），但绝不得越界压制 `user_explicit_click` 或把 `pinyin_phonetic` 推给 AI。
4. **全模板与课程包扫描（`VA5`）**：任何新增/修改模板必须注册 `Kit.setReadAloud(...)`，所有显式点击播音必须显式携带 `userInitiated: true`。

---

## 8. 语音播报性能、可靠性与反假绿灯测试铁律（#1125 · `VB1~VB6`）

由 `tools/voice_broadcast_perf_contract.json`、`tools/check_voice_broadcast_guardrails.py` 与 `frontend_tests/test_goal1125_voice_broadcast_e2e_guardrails.py` 强制守护（针对近 14 天第 14 次故障 `#1122` 补齐性能与可靠性盲区）：

1. **关麦自动播报严禁绕行大模型（`VB2`）**：关闭语音通话态（`voiceCallActive === false` 或 `voiceExplicitOff === true`）下，所有自动读题与页面播报必须本地直播，严禁向站点助手大模型外发 `template_read_aloud` 或 `notifyAgent: true`。
2. **平台 TTS 压缩传输与长句缓存覆盖（`VB3`）**：`/api/tts` 与 `platform-tts.js` 严禁硬编码唯一未压缩 `wav`（单句 80 字达 643–894KB 挤爆 1Mbps 出口耗时 10–24.8s），必须优先请求压缩格式（`mp3`）同时兼容 `wav`，且服务端单条缓存上限不得低于 1MB；维持单飞行 `maxInFlight <= 1` 与客户端 LRU 缓存，严禁 SSRF 或暴露 `x-supai-token`。
3. **播放可靠性与看门狗阶段分离（`VB4`）**：`AudioArbiter` 看门狗必须隔离网络下载期与播放期（防弱网 8.5s 误杀）；`platform-tts.js` 应复用已解锁音频元素防异步 `new Audio()` 手势过期报 `NotAllowedError`；`audio.js` 对 `speechSynthesis.speak` 必须设 `onstart` 超时看门狗自动降级 `/api/tts` 并保留 `_armAutoplayRetry`。
4. **E2E 测试反假绿灯红线（`VB5`）**：任何语音播报 E2E 测试严禁在 `HTMLAudioElement.prototype.play()` 桩里把 reject 回调包装成成功（必须真实暴露 `NotAllowedError` 并验证恢复链路），且必须覆盖未连麦进关自动读题（含 `sentence_builder`）、首声延迟、缓存命中与真实解码波形能量 `RMS > 0.2`。

---

## 9. 语音状态同步、切关留驻、反算式误触与单音频焦点/语速红线（#1143 · `VS1~VS7`）

由 `tools/voice_state_sync_nav_contract.json`、`tools/check_voice_state_sync_nav_guardrails.py` 与 `frontend_tests/test_goal1143_voice_state_nav_and_transcript_e2e.py` 强制守护（复盘 `#1134` 上线后爆发的 `#1142`、`#1144`、`#1146`）：

1. **状态同步严禁在途静默丢包（`VS2`）**：`StateBridgeClient.syncNow` 在 `_syncInFlight` 期间必须记录 pending 队列并在请求结束后自动补发，严禁静默丢弃 `{ force: true }` 的 `voice_call_on` / `voice_call_off`；切换通话态须双通道强刷 `/bridge/sync` 与 `/frontend/state`；前端经 SDK 发起 `navigate_stage` 时必须对齐语音态，杜绝“前端已重开麦却被后端过期 409 拒绝”。
2. **双仓防旧包回写与 `open_layer` 去黏滞（`VS3`）**：后端 `StateBridge` 须校验单调版本/防乱序回写；`/api/agent/state` 严禁使用 `sb_snap_dict.get("open_layer") or hub_snap.get("open_layer")` 导致 `parent_private` 永久黏滞；409 `target_voice_call_off` 须带 `correction_hint`，`agent_navigate` 须显式感知并提示 `parent_private` 家长区状态。
3. **切关留驻与防弹层倒灌（`VS4`）**：`applyCommand("stage.show")` 切入非 `companion` 关卡时须自动关闭冲突非私密弹层（`lessons-layer` 等）；`openLessonDrawer()` 异步加载完成后须校验导航代际，禁止切关后异步弹出选课抽屉冲刷关卡。
4. **严禁听单个数字/算式复述自动放东西或自动提交（`VS5`）**：非语音题型模板（特别是 `count_bond` / `flash_card` / `pattern_strip`）严禁通过裸 `Kit.VoiceCall.on("transcript", ...)` 抽取首个数字即往盘子放东西或自动点击「凑好啦」提交；`Kit.voiceMatch.parseNumber` 必须排斥算式/复述句（如「3+几=5」「已经有了 3 颗再加几颗变成 5 颗」）；`Kit.VoiceCall.on` 必须防止重复 `init()` 叠加监听器；壳层派发 `voice.transcript` 严禁将 `is_final=false` 流式中间态透传或硬编码为 `isFinal: true`。
5. **单一音频焦点互斥与严禁调慢语速（`VS6`）**：收到 AI `assistant` 转写或说话态必须同步维护 `AudioArbiter` 保护态，彻底杜绝站点本地读题与 AI 波波下行语音双声打架；**严禁为修打架而调慢语速**（锁死 `zh-CN rate >= 0.92`、`en rate >= 0.86`、禁 `< 0.95` 降速参数）；严禁削弱 `#1010` 关麦 409 安全底线或泄露家长私密层隐私。

---

## 10. 全仓音频白名单、30 模板语音输入防误触契约与语速防调慢铁律（#1173 · `VM1~VM6`）

由 `tools/voice_mutex_input_contract.json`、`tools/check_voice_mutex_and_input_guardrails.py`（严格 `--strict-no-debt`）与 `frontend_tests/test_goal1173_voice_mutex_and_input_guardrails_e2e.py` 强制守护（三期专项反思 `#1173`，彻底封堵 `#1143/#1144/#1146` 之后全仓残余盲区并锁死十一期 `VS1~VS7` 零债务）：

1. **全仓音频引擎白名单与反别名绕过（`VM2`）**：全仓 `frontend/`、`templates_src/` 与直出 `templates/` 仅允许 `audio.js`、`platform-tts.js`、`voice-stage-bridge.js`（仅 `.cancel()`）、`kit.js`（仅 `!isHostedFrame()` 回退）与 `stage_count.html`（仅 `!isHosted()` 回退）触碰底层语音/音频 API；其余全部文件严禁出现 `speechSynthesis`、`SpeechSynthesisUtterance`、`new Audio(` 或 `<audio>`，彻底封堵 `var s = window.speechSynthesis; s.speak(u)` 局部变量别名逃逸；同时全链强守卫 `SupaiSdkBridge` `engine.activeSources` 实时探测、`noteAssistantTranscript` / `noteAiInterrupt` 保护窗、`AudioArbiter` 重入保护与 `_prePlayYielded` 起播前硬件门禁。
2. **全仓 30 模板语音输入能力穷举契约（`VM1` / `VM3`）**：每个模板必须在 `tools/voice_mutex_input_contract.json` 显式归类为 `none` / `passive_reject_only` / `strict_nav_helper` / `controlled_voice_interactive`（新增未登记模板直接阻断 CI）；非语音交互模板严禁在被动 `transcript` 中调用 `.next()` / `.click()` / `parseNumber` / `submit*` 改写进度；所有在 `init()` 注册的 `Kit.VoiceCall.on("transcript", ...)` 必须带命名槽 `{ key }` 防重玩叠加泄漏，快捷口令必须经 `Kit.VoiceCall.matchExactCommand` 精确整句校验。
3. **全仓语速防调慢硬红线（`VM4`）**：全仓扫描所有 `.rate` / `opts.rate` / `playbackRate` / `speed_ratio` / `speechRate`，严格锁死 `audio.js`（`zh >= 0.92, en >= 0.86`）、`kit.js`（`zh >= 0.88, en >= 0.88`）、`stage_count.html`（`>= 0.88`），严禁任何业务模板透传动态语速参数或前后端注入 `< 0.95` 降速配置。


