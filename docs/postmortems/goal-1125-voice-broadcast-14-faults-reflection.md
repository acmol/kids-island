# 目标 #1125 深度复盘：启蒙岛近 14 天 14 次语音播报与音频链路故障系统反思及十期防复发护栏（VB1~VB6）

> **告警来源**：平台 `repeated_fault_alerts` 重复故障告警——项目「小小AI启蒙岛」（`acmol/kids-island`）在 `voice_site_wakeup`（语音通话 / 托管站点唤醒与音频）域近 14 天已累计爆发 **14 次**故障（核心代表：`#707/#812/#837/#939/#947/#950/#987/#989/#1010/#1043/#1064/#1069/#1094/#1108`，以及最新 `#1122` 关闭语音通话时自动语音播报极慢且成功率低）。
> **核心追问**：为什么仓库已经建成 **9 期 46 条语音护栏（`V1~V35` + `VA1~VA6` + `K1~K5`）**，并且刚在 3 小时前通过 `#1108`（PR `#143`）新增了 `test_basic_voice_playback_matrix_e2e.py` 发声组合矩阵测试，依然会在关闭语音通话后出现 **自动语音播报长达 10–24.8 秒、频繁无声/低成功率** 的严重事故 `#1122`？

---

## 1. 引入问题的 Commit 与时间线对照（严格遵循 #662，含父提交 vs 引入提交实锤）

针对第 14 次故障 `#1122`（`2026-12-31 16:41–16:48 UTC` 现网集中爆发），经 `git log --follow -p -S` 与 `git show` 逐行核验其**真实首次引入 Commit**（并明确区分后续参数演化 commit），由 **4 条历史引入链** 叠加共振触发：

| 引入链 | 真实首次引入 Commit（完整 SHA） | 父提交状态（`git cat-file`） | 关联 PR / 目标 | 首次合入时间（UTC） | 后续演化（非首次引入） | 引入的具体缺陷（`git show` 实证） |
|---|---|---|---|---|---|---|
| **链 1：看门狗结构未隔离网络下载期** | `df08cdc909676e683e774c31577353c1d0bb794a` | `f31de57`（无 `audio-arbiter.js`） | `#821` | `2026-12-23T16:51:09Z` (`12-24 00:51 +0800`) | `bf960983531f6e2815f796c106f8a68cef220739`（PR `#72` / `#947`，`12-27 01:21Z`）仅将公式从 `12000 / 260+2200` 放宽至 `24000 / 280+3200`，未解耦下载期 | 首次新建 `frontend/js/audio-arbiter.js`，在 `requestLocalSpeech` 入队即启动 `setTimeout(..., rawWatchdog)` 并在超时触发 `_finalizeLocalSpeech(..., "watchdog_timeout", { callStopHook: true })`，未将网络下载期与音频播放期分离；弱网下载短句至 8.57s 即被直接 `abort()` 误杀 |
| **链 2：硬编码未压缩 `wav` + 异步 `new Audio()` + 512KB 后端缓存上限 + Web Speech 缺 `onstart` 看门狗** | `ef6c88047c82d9048139cf6955916f27b7ceded8` | `361d244`（无 `platform-tts.js` 与 `/api/tts`） | PR `#50`（`#847`） | `2026-12-24T17:12:03Z` (`12-25 01:12 +0800`) | `35026c3efbcd40d30f060ba71072e2b40a212e7e`（PR `#95` / `#1012`，`12-29 06:30Z`）重构为单飞行+客户端 LRU 时延续了 `const format = "wav"` 与异步 `new Audio()`，并在 `audio.js` 新增最高 6000ms `document.readyState !== "complete"` 延迟门控 | 首次新建 `frontend/js/platform-tts.js`（L57 `format: "wav"`、L100 异步 `fetch` 后 `const audio = new Audio(); audio.play()`）；首次在 `backend/app/main.py` 引入 `/api/tts` 与 `_tts_cache_put` 的 `if size <= 0 or size > min(512 * 1024, max_bytes): return`（使 643–894KB 长读题永久缓存穿透）；首次在 `audio.js` 仅对 `isAndroidWebViewEnv() && voices.length === 0` 切 `/api/tts` 而无 `speechSynthesis` `onstart` 超时回退 |
| **链 3：全模板 60–95 字自动读题全面铺开（放大长句 WAV 带宽与连麦绕大模型延迟）** | `9cbf98173b5e1971b15737ddaf45a86477d8dd5e` / `d6786e3` | 此前多数模板无进关长句自动读题 | PR `#124`（`#1064`）+ PR `#127`（`#1079`） | `2026-12-30T20:15:00Z` | `de17a5b`（PR `#135`，`12-31 01:17Z`）修复 `dedupeKey` 400 | 全量 25 套模板补齐 60–95 字进关自动读题：连麦态走 `template_read_aloud` 绕大模型耗时 9.9–23.5s；关麦态直接将 60–95 字长句高频打到 `/api/tts`，引爆 643–894KB 未压缩 WAV 缓存穿透与 1Mbps 弱网传输雪崩 |
| **链 4：矩阵 E2E 吞掉 `audio.play()` reject 造假绿灯** | `85439c389ad0c0cc90d67b9c8b5e03dc84b9addb` | `5a7f0f2`（无 `test_basic_voice_playback_matrix_e2e.py`） | PR `#143`（`#1108`） | `2026-12-31T13:21:10Z` (`12-31 21:21 +0800`) | 2026-12-31 16:30Z 发布正式站 v121 | 首次新建 `frontend_tests/test_basic_voice_playback_matrix_e2e.py`，L241 将 `origAudioPlay.call(this)` 的 reject 回调强行改为 `firePlaying()`（`p.then(() => { firePlaying(); }, () => { firePlaying(); })`），并用 0ms 瞬时 8KB WAV 桩掩盖弱网延迟与 `NotAllowedError` 拒播 |

- **线上首次集中爆发时间（真实证据）**：`2026-12-31T16:41:01Z ~ 16:48:41Z`（正式站 `https://kids-island.tonglu.ai/` v121 于 `16:30:19Z` 保存上线约 11 分钟后，用户先在连麦态遭遇 `template_read_aloud` 走大模型 9.9–23.5s，随后关闭语音通话切回本地自动播报，在 `16:43–16:48 UTC` 撞上 643–894KB WAV 下载长达 8.7–24.8s 及频繁无声，并于 `16:48:57Z` 建单 `#1122`）。
- **时间线核验结论**：`df08cdc` (12-23 16:51Z) → `ef6c880` (12-24 17:12Z) → `bf96098` (12-27 01:21Z) → `35026c3` (12-29 06:30Z) → `9cbf981` (12-30 20:15Z) → `85439c3` (12-31 13:21Z) → v121 部署 (`12-31 16:30Z`) → 线上集中爆发 (`12-31 16:41Z–16:48Z`)，**全部真实首次引入与部署时间严格早于故障首次爆发时间，父提交→引入提交差异可经 `git show` 100% 复核，因果链完全闭环无冲突**。

---

## 2. 真实复现证据（生产原始日志 + 本地 Chromium 实测，遵循 #669）

### 2.1 真实生产日志（`supai-web-1` & Task `#3194`，2026-12-31 16:41–16:48 UTC，已脱敏）
1. **生产平台 TTS 上游统计（`supai-web-1`，`event=site.voice_tts`，共 63 条）**：
   ```text
   fmts={'wav'} | ms min=392 median=1399 max=4157 | bytes min=36960 median=240122 max=893724
   ```
2. **生产外网访问 `/api/tts` 端到端统计（`supai-web-1`，`host=kids-island.tonglu.ai`，共 66 条 >50KB 响应）**：
   ```text
   total_ms min=20 median=2007 max=24819 | >=5s: 20/66 (30.3%) | >=10s: 11/66 (16.7%)
   ttfb_ms median=1400 max=4203 | body_ms median=138 max=21427 | bytes median=244563 max=893724
   ```
   原始慢请求摘录（UTC）：
   ```text
   16:45:47 st=200 ttfb=3391.9ms body=21427.2ms tot=24819.2ms bytes=874782 ch=direct_plain
   16:46:16 st=200 ttfb=3314.1ms body= 5380.8ms tot= 8694.9ms bytes=778050 ch=direct_plain
   16:46:25 st=200 ttfb=3242.8ms body= 8632.3ms tot=11875.0ms bytes=779346 ch=direct_plain
   16:46:36 st=200 ttfb=3393.1ms body=11147.3ms tot=14540.4ms bytes=768124 ch=direct_plain
   16:46:40 st=200 ttfb=2694.0ms body=18835.9ms tot=21529.8ms bytes=643476 ch=direct_plain
   ```
3. **连麦态绕大模型延迟原行（Task `#3194`）**：
   ```text
   [2026-12-31T16:41:01.170849+00:00] user: [站点重大事件 site=kids-island type=template_read_aloud] ...未来超级发明展...
   [2026-12-31T16:41:24.717681+00:00] assistant: 欢迎来到未来超级发明展！...   (耗时 23.5s)
   [2026-12-31T16:42:39.392522+00:00] user: [站点重大事件 site=kids-island type=template_read_aloud] ...词块造句火车①...
   [2026-12-31T16:42:49.283620+00:00] assistant: 小朋友换了新游戏啦：词块造句火车！...   (耗时 9.9s)
   ```

### 2.2 本地真实 `uvicorn` + Chromium 复现输出（`master@93cce67`）
```json
E3_WATCHDOG_KILL: {"watchdogRescues": 1, "platformTtsPlays": 0, "lastTtsEvent": "platform_tts_request", "e3": {"reqs": [{"text": "嗨！波波在这里陪你玩，想玩哪一关？", "format": "wav", "lang": "zh-CN", "chars": 17}], "aborted": 1, "completed": 0, "playAttempts": 0}, "killed_at_s": 8.57}
E3_SYNTH_SILENT_STUCK: {"synth": {"speakCalls": 1, "ttsFetches": 0}, "subtitle": {"ttsBackend": "speech_synthesis", "lastTtsEvent": "queued", "speaking": true, "platformTtsPlays": 0}}
```
- **实锤 1**：17 字短句请求未压缩 `wav`，弱网下载至 **8.57s** 即被 `AudioArbiter` 看门狗触发 `watchdogRescues: 1` → `aborted: 1`、`completed: 0`、`playAttempts: 0`、`platformTtsPlays: 0`；
- **实锤 2**：非 WebView 浏览器 `speechSynthesis.speak()` 静默不发 `onstart` 时永久卡在 `queued` 且 `ttsFetches: 0`，从不降级 `/api/tts`。

---

## 3. 近 14 天 `voice_site_wakeup` 域 14 次重复故障全景演进表

| 序号 | 日期（UTC） | 目标 | 代表 Commit / PR | 故障表象 | 演进阶段与遗留盲区 | 对应护栏期次 |
|---|---|---|---|---|---|---|
| 1 | 2026-12-19 | `#707` | `114975e` (#14) | 连麦时站点常规语音与 AI 双播打架 | 粗暴静音本地语音 | `#821` `AudioArbiter` |
| 2 | 2026-12-23 | `#812` | `f31de57` (#43) | SDK/麦克风失败仍亮假绿灯 | 仅补前端错误映射 | 一期 `#878` |
| 3 | 2026-12-24 | `#837/#847` | `3624e20` (#45) / `ef6c880` (#50) | 真机无声；引入 `/api/tts` 兜底 | 埋下 512KB 缓存上限与无 `onstart` 看门狗 | 一期 `#878` |
| 4 | 2026-12-26 | `#939` | `fd2cf68` (#70) | 慢网 8s 超时回退旧 WS `hello` 致 1008 | 禁旧握手与假绿灯 | 二期 `#944`（`V1~V7`） |
| 5 | 2026-12-26 | `#947` | `bf96098` (#72) | 切后台收音断流与半双工锁死 | 看门狗未隔离下载期 | 三期 `#949`（`V8~V12`） |
| 6 | 2026-12-27 | `#950` | `9c0497f` (#74) | 通话态字幕与 AI `[say]` 对不上 | `agentSayOnly` 独占字幕 | 四期 `#953`（`V13~V17`） |
| 7 | 2026-12-28 | `#987` | `dc00cfd` (#88) | 缺语音交互桥 + 只读探查误判不计分 | 补交互桥与只读分类 | 五期 `#999`（`V18~V22`） |
| 8 | 2026-12-28 | `#989` | `a00e956` (#87) | 结算后 `frontend_eval` 后端队列超时 | 摘除重叠队列 | 五期 `#999`（`V18~V22`） |
| 9 | 2026-12-29 | `#1010/#1012` | `b18ea0c` (#94) / `35026c3` (#95) | 关麦被远端自动切关；首屏 TTS 并发优化 | 单飞行仍硬编码 `wav` + 异步 `new Audio()` | 六期 `#1018`（`V23~V26`） |
| 10 | 2026-12-30 | `#1043` | `e9aacf0` (#110) | 首页语音打开编程游戏无响应 | 打通首页导航 | 七期 `#1046`（`V27~V30`） |
| 11 | 2026-12-30 | `#1064` | `9cbf981` (#124) / `de17a5b` (#135) | 进关未自动读题 + `stage.act` 报错 | 方案 A 将自动读题转大模型（9.9–23.5s）并一度吞掉点播 | 八期 `#1080`（`V31~V35 + I1~I8`） |
| 12 | 2026-12-30 | `#1069/#1079` | `22b4fb0` (#130) / `d6786e3` (#127) | 全关卡交互与低龄全语音覆盖缺口 | 补 25 模板自动读题与小喇叭，放大了长句 `/api/tts` 频次 | `K1~K5` + 8 分片 E2E |
| 13 | 2026-12-31 | `#1094/#1108` | `87ab4aa` (#141) / `85439c3` (#143) | 拼音误走 AI 念成英文 A；连麦点波波哑巴 | 九期 `VA1~VA6` 管通道路由；`#1108` E2E 吞掉 `play()` reject 造假绿灯 | 九期 `#1096`（`VA1~VA6`） |
| 14 | 2026-12-31 | **`#1122`** | Task `#3324`（在跑） | **关闭语音通话后自动语音播报极慢（10–24.8s）且成功率低** | 暴露“只管路由正确、不管传输体积/缓存/看门狗/手势/回退/反假绿灯测试”的结构性盲区 | **本期 `#1125` 十期护栏（`VB1~VB6`）** |

---

## 4. 架构耦合与“9 期护栏 + `#1108` 矩阵 E2E 全绿仍漏测”的 5 大结构性盲区

### 4.1 架构耦合根因：启蒙岛确定性发声 vs 同路站点助手连麦音频的“三层耦合”
1. **状态机耦合**：前端 `SubtitleTrack` + `AudioArbiter` 同时承载“低延迟确定性本地读题”和“高延迟连麦 AI 伴学”两套时间尺度完全不同的系统，但用同一个按字数拍脑袋算的 `rawWatchdog`（8–24s）管理网络下载 + 音频播放两段生命周期，弱网一波动就把本地播报自己掐死。
2. **带宽/格式耦合**：`#1064/#1079` 把全部 25 套模板都改造成 60–95 字全语音自动读题后，单句文本长度翻倍，但底层兜底 `/api/tts` 仍沿用 `#847/#1012` 的未压缩 24kHz PCM WAV（9.5KB/字 → 单句高达 894KB），且服务端缓存上限仍停留在 512KB，导致**越长的自动读题既无法进缓存又要在 1Mbps 出口硬传 15–21 秒**。
3. **体验钟摆耦合**：用户开连麦时自动读题走大模型 Claude（`template_read_aloud` 耗时 9.9–23.5s）；用户觉得慢关掉语音通话切回本地自动读题，又撞上 894KB WAV（耗时 8.7–24.8s + 看门狗误杀 + 手势过期拒播），形成“开麦慢、关麦也慢且经常没声”的死循环。

### 4.2 既有自动化测试未能拦截 `#1122` 的 5 大盲区
1. **盲区 1（Mock 零延迟 + 8KB 迷你 WAV 假象）**：`test_basic_voice_playback_matrix_e2e.py:210-224` 拦截 `/api/tts` 瞬时（0ms）返回 8KB 正弦 WAV，完全不检查请求格式是否压缩、不模拟真实字节数与弱网延迟、不触发看门狗与手势窗口边界。
2. **盲区 2（把 `audio.play()` reject 伪装成成功——致命假绿灯）**：`test_basic_voice_playback_matrix_e2e.py:241` 写了 `p.then(() => { firePlaying(); }, () => { firePlaying(); })`，直接掩盖了移动端异步 fetch 后 `new Audio().play()` 抛出 `NotAllowedError` 导致无声的真实故障。
3. **盲区 3（重连麦、轻关麦进关自动读题）**：`#1108` 矩阵 4/5 场景在 `voiceCallActive=true` 下测试；关闭连麦后仅测首页点击波波的 `ttsCalls` 计数，从未测过关麦进入 `sentence_builder` 等课程关卡的自动读题全链路（0 绕大模型、首声延迟、缓存命中、真实波形 RMS）。
4. **盲区 4（前 9 期护栏只守“语义路由正确”，不守“传输性能与播放可靠性 SLA”）**：`VA1~VA6` 确保了“点播不走 AI、拼音不发裸字母”，但对格式（`wav` vs `mp3`）、后端缓存上限（512KB vs >=1MB）、看门狗下载期分离、共享播放器复用、Web Speech `onstart` 看门狗完全零覆盖。
5. **盲区 5（缺少生产慢样本 SLA 回放门禁）**：此前未建立将线上真实故障指标（如 874KB / 24.8s / watchdog kill）固化为可回归的 SLA 判定函数与单测断言。

---

## 5. 十期防复发架构与护栏矩阵（`VB1~VB6`）

| 规则 | 守卫核心 | 债务模式 | 阻断的历史/同类故障 |
|---|---|---|---|
| **`VB1`** | 声明式性能与可靠性契约 `tools/voice_broadcast_perf_contract.json`（关麦禁绕大模型、首声 <=2500ms、缓存命中 <=300ms、RMS >=0.05、禁仅 wav、后端缓存 >=1MB、安全不变量） | **严格零债务** | 防止后续改动悄悄放松性能与可靠性红线 |
| **`VB2`** | 静态审计 `app.js`/`action-sync.js`/`supai-sdk-bridge.js` 四道关麦阻断门控，确保未连麦自动播报 0 绕大模型 | **严格零债务** | 防止关麦态自动读题被误推给站点助手大模型 |
| **`VB3`** | 审计 `platform-tts.js` 压缩格式（禁硬编码唯一 `wav`）+ 单飞行 + 客户端 LRU、`backend/app/main.py` 支持 `mp3` + 缓存上限 >=1MB + SSRF/令牌安全 | 棘轮锁定 `#1122` 3 条在途债务，安全项零债务 | 彻底阻断 894KB WAV 挤爆弱网与长句缓存穿透 |
| **`VB4`** | 审计 `audio-arbiter.js`+`platform-tts.js` 下载期看门狗分离、共享播放器复用防 `NotAllowedError`、`audio.js` `onstart` 看门狗回退 + `_armAutoplayRetry` | 棘轮锁定 `#1122` 3 条在途债务，补播项零债务 | 彻底阻断下载中途 8.57s 看门狗误杀、异步拒播与 Web Speech 静默假死 |
| **`VB5`** | 扫描全仓 `frontend_tests/test_*.py` 严禁吞掉 `audio.play()` reject 造假绿灯；强制存在十期双模式端到端契约 E2E（未连麦 `sentence_builder` 自动读题、0 绕大模型、真实 RMS、缓存、`NotAllowedError` 真实暴露与恢复、单飞行抢占） | 棘轮锁定 `#1108` 存量 1 处假绿灯，新增 E2E 零债务 | 杜绝测试假绿灯，守住未连麦与连麦双态端到端 SLA |
| **`VB6`** | 自完备文件清单、CI 接线、复盘与铁律文档、新增测试严格 0 处未标注固定等待 | **严格零债务** | 防止门禁被摘除、文档脱节或 E2E 脆弱化 |

---

## 6. 与 `#1122`（Task #3324）零冲突协作与清债路线

1. **严格零运行时文件冲突**：本目标 `#1125` 绝不修改 `#1122`（Task `#3324`）正在改动的业务文件（`backend/app/main.py`、`frontend/app.js`、`frontend/js/audio.js`、`frontend/js/platform-tts.js`、`frontend/js/audio-arbiter.js`、`frontend/dist/*`），所有契约、门禁、单测、E2E 与复盘文档均为全新独立文件，仅在 `.github/workflows/backend-tests.yml` 追加 1 个 CI 步骤并在铁律手册追加第 8 节。
2. **自动清债与锁死零债务**：
   - 待 `#1122`（Task `#3324`）PR 合入 `master` 后，6 条 `VB3`/`VB4` 归属债务将自动转为 `RETIRED DEBT`；
   - 随后顺手清理 `test_basic_voice_playback_matrix_e2e.py:241` 的 1 处吞 reject 反模式，即可清空 `tools/voice_broadcast_baseline.json` 并将 CI 切换为 `python tools/check_voice_broadcast_guardrails.py --strict-no-debt` 永久锁死零债务。
