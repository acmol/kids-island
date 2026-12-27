# 目标 #953：启蒙岛语音与字幕双通道四期防复发护栏设计与复盘记录

## 1. 触发背景与复盘范围
1. **重复故障告警（2026-12-27 04:19 UTC）**：`小小AI启蒙岛` 项目 `voice_site_wakeup` 域近 14 天累计 7 次故障（`#812/#837/#847/#939/#947/#950`），在三期反思 `#949` 完成后数小时再次暴露 `#950`（开启通话/站点助手时，页面下方文字提示与 Agent `say` 语音对不上，本地提示直接覆写下方字幕栏）。
2. **主干 CI 红灯（连续两次主干复现）**：
   - `master@bf96098353` `frontend-tests` Run `#52037410647`（`e2e shard 3/4`，2026-12-27 01:28:15Z）失败：`test_goal949_voice_wakeup_contract_v3_e2e.py:174`（`AssertionError: assert 3 == 2`）；
   - `master@9c0497fe16`（PR `#74` 合入后）`frontend-tests` Run `#52056063651`（`e2e shard 4/4`，2026-12-27 04:27:38Z）在同一行再次报 `AssertionError: assert 3 == 2`。

## 2. 深度复盘：为何 `#878/#944/#949` 三期护栏漏出 `#950`？
- **盲区 1（只守音频通道，未守字幕归属权）**：前三期守卫（`V1~V12`）全部聚焦于音频建连、唤醒握手、`UplinkGate` 看门狗、假绿灯与首屏 160 KB 预算，**没有一条规则约束「谁有权写 `#subtitle-text` DOM」以及「通话开启态下字幕是否与 Agent `say` 1:1 对齐」**。
- **盲区 2（旧 E2E 把错误行为写成了“预期”）**：`#917`（`439672b3`）在前端固化了通话在线时仍以 `{ local: true, silent: true }` 把本地 `advisory` 导语写进 `#subtitle-text` 的设计，且多个既有测试把该覆盖行为写成正向断言，导致既有 4 分片 E2E 非但没拦住 `#950`，反而保护了错误行为。
- **盲区 3（PR `#74` 之后全仓审计仍检出 3 处 `agentSayOnly` 真相源边缘漏洞）**：
  1. `frontend/js/audio.js:483,488,605,699`：通话开启态下点读示范或播放课程音频时虽未覆写 `#subtitle-text`，但仍无条件覆写了 `this.state.source`（从 `"agent_say"` 改成 `"user_demo"` / `"audio_file"` / `"tts"`），破坏单一真相源；
  2. `frontend/js/audio.js:373-377, 892-895`：`clearSubtitle()` 清空 `text` 与 `source` 时未清空 `this.state.last`，且 `replay()` 未拦截通话态非 `agent_say` 重播，导致进入通话态后点空字幕或「再读一遍」仍会重播关通话前的旧机器提示；
  3. `frontend/js/assistant-status.js:392-397`：从关通话切到开通话态并清空旧机器字幕后，`assistantStatus.state.assistantEcho` 未清除非 `agent_say` 旧值，导致诊断面板仍残留关通话前的机器提示。

## 3. 主干 E2E 红灯根因与引入 Commit 时间线（#662）
- **引入 Commit**：`53564f1ba7478c0b7cabcca92d14a85a89d78942`（PR `#73`，2026-12-26 23:38:29Z 合入 `master`）新增 `frontend_tests/test_goal949_voice_wakeup_contract_v3_e2e.py`。
- **真实根因（堆栈实锤）**：`test_goal949_voice_js_no_fake_live_ready_error_and_401_security_classification` 为纯 `/js/voice.js`（`VoiceCompanion`）协议测试，但直接 `page.goto("/")` 加载了完整主应用 `frontend/app.js`，激活后台 `boot() -> startAssistantWarmup()`（并发启动 `state.voice.start()` 与 `state.voiceCall.init()`）以及 `installAuthFetchGuard()`：
  1. 在替换全局 `window.WebSocket = FakeWS` 的约 60ms 窗口期内，后台 `state.voice`（`voice.js:198`）与 `state.voiceCall`（`voice-call-client.js:534`）恰好拿到被测试 `page.route` 放行的 200 `/info` 与 `/ticket`，并发建链并向共享 `sent` 推入第 3/4 条 `hello` 帧（实测 `delay=80ms -> sends=3`，`delay=120ms -> sends=4`），直接触发 `assert 3 == 2`；
  2. 在 Step 2 将 `/ticket` 切为 `401` 时，若后台请求先收到 401 触发 `installAuthFetchGuard()` 置 `state.authExpired = true`，测试自身的 `fetch("/_supai/voice-call/ticket")` 会命中 `AUTH_BACKGROUND_POLL_RE` 抛出 `Error("auth_expired_poll_suppressed")`，导致 207 行偶发误归类 `local_fallback`。
- **根因修复**：
  1. 测试侧为纯 `/js/voice.js` 协议状态机与 401/403 分类（Step 1 & 2）提供经 `page.route("**/__test_voice_js_harness*")` 挂载的同源空白测试宿主，并按 `VoiceCompanion` 实例绑定校验 `wsErr` / `wsOk` 各自精确发送 1 条标准 `hello` 帧（保留并增强断言，零弱化）；Step 3 保留完整首页 `/` 的 401 整页安全与防 XSS 校验；
  2. `frontend/js/voice.js` 同步识别 `auth_expired_poll_suppressed` 归类为 `mode="auth_expired"`（真实边缘缺陷一并根治）。

## 4. 四期防复发静态守卫（`V13~V17`）与决策记录
- 新增独立四期守卫脚本 `tools/check_voice_wakeup_v4_guardrails.py`（延续三期分层隔离原则，接入 `.github/workflows/backend-tests.yml` 必跑）：
  - **V13 (`V13_SUBTITLE_DOM_SINGLE_WRITER_GATE`)**：全仓禁绕过 `audio.js` 直写 `#subtitle-text`/`subtitleText`/`subtitle-speaker`，禁 `this.textEl.innerHTML`，锁定 4 个受控写入方法及 `!this.state.agentSayOnly` 硬门控；
  - **V14 (`V14_AGENT_SAY_ONLY_STATE_SOURCE_AND_EPOCH_CONTRACT`)**：锁定 `setVoiceCallActive`、`clearSubtitle`（含 `last=null`）、`setAgentSay`（`stripSayPrefix` + `_isOlderEpoch` + `source="agent_say"`）、`handleAgentStopPlayback`、音频方法 `source` 防污染、`replay` 守卫与 `assistant-status.js` 清理；
  - **V15 (`V15_INCALL_LOCAL_PROMPT_FORWARD_TO_AGENT_CONTRACT`)**：锁定 `app.js` 通话开启态禁 `silent:true` 覆写字幕、必须 `notifyMajorEvent(suggestedSpeech)` 转交 Agent、`showWelcomeCompanion` / `stage.blind_mode` 守卫、`onAgentSay` / `onTranscript` 必走 `setAgentSay` 且双通道透传 `onStopPlayback`；
  - **V16 (`V16_VOICE_E2E_ISOLATION_NO_BACKGROUND_WS_RACE`)**：静态拦截在未隔离后台 `app.js` 的完整首页 `/` 上覆写全局 `window.WebSocket` 测 `/js/voice.js` 的竞态测试模式；
  - **V17 (`V17_VOICE_WAKEUP_V4_DOCS_AND_PROMPT_CONTRACT`)**：锁定四期文档、跨仓规范第十章与 `site.json`/`tonglu.py` 提示词约束。
- **决策记录（首屏预算与缓存失效）**：所有前端边缘修补控制在极简增量（< 200 B gzip），确保 `V9` 静态壳严格保持在 `154 KB` 硬上限内；同步将 `frontend/sw.js` 缓存版本号由 `kids-island-shell-v22` 递增至 `kids-island-shell-v23`。
