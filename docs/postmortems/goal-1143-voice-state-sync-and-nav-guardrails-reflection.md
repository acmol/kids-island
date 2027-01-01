# 目标 #1143 深度复盘：启蒙岛近 14 天 17 次 `voice_site_wakeup` 重复故障反思与十一期防复发护栏（`VS1~VS7`）

> **告警来源**：平台主动检查 `repeated_fault_alerts` 硬告警——项目「小小AI启蒙岛」（`acmol/kids-island`）在 `voice_site_wakeup` 域近 14 天累计爆发 **17 次重复故障**。在已完成 10 期 52 条语音护栏（`V1~V35` + `VA1~VA6` + `VB1~VB6` + `K1~K5`）之后，刚合入上线 `#1134`（两层语音架构重构 P0，PR `#149` / `3dbdd39b`），即在 3 小时内集中爆发 **4 类基础核心功能回归**：
> 1. **`#1142-A`（2027-01-01 09:51 UTC）**：关闭通话 → 重开通话（`app.act="voice_call_on:开启通话"`）后，后端 `clients[0]` 仍锁死在 `voice_active=false, voice_explicit_off=true, last_seen=旧值`，致 `navigate_stage` 连续 ≥4 次 HTTP 409 `target_voice_call_off`；且停留在 `parent_private` 家长区时切课被阻断无提示；
> 2. **`#1142-B`（2027-01-01 10:01 UTC）**：调用 `navigate_stage(lesson_id="hanzi-blocks-huiyi")` 返回 HTTP 200 与 `event_ids 45, 46`，但前端页面仍停在 `stage=companion / layer=lessons`（冲突层未关 / 选课抽屉重渲染冲刷）；
> 3. **`#1144`（2027-01-01 09:58 UTC）**：在 `w03-math-compare`（`count_bond`）中，孩子仅仅在语音里念出题目公式「3+几=5」，页面听到数字就直接把 3 颗东西强行放进右盘并连续 5 次自动点击「凑好啦」（`localSpeech` 抖动「四」「六」）；
> 4. **`#1146`（2027-01-01 10:02–10:03 UTC）**：在 `hanzi-preschool_4_5-u01`（`hanzi_grade`）语音通话中，站点本地读题语音与 AI 波波下行语音两个声音同时出声打架；同时属主明确红线：**「语速太快不是啥问题，就是两个打架是问题。你不要最后把语速给我调慢了。」**

---

## 1. 引入问题的 Commit 与时间线对照（严格遵循 #662）

经 `git log -p -S`、`git blame` 与 `git show` 逐行溯源，本次集中爆发的四大故障由 **4 条历史引入链 + PR `#149` (`#1134`) 架构切换放大器** 共振引爆，全部引入时间严格早于线上首次发生时间：

| 故障线 | 真实首次引入 Commit（完整 SHA） | 关联 PR / 目标 | 首次合入时间（UTC） | 放大/触发 Commit | 首次发生时间（UTC） | 引入缺陷源码实锤 |
|---|---|---|---|---|---|---|
| **`#1142-A` 同步丢包** | `6b02246a9b617f268562b21c52dc448e91fb3d56`（缩写 `6b02246`） | PR `#11`（`#621`） | `2026-12-19` | `3dbdd39bebe7cc7170f6a88cf927583f0c795bcf`（PR `#149` / `#1134`，`2027-01-01T06:55:48Z`） | `2027-01-01T09:51Z` | `frontend/js/bridge.js:227` `if (!profile \|\| this._syncInFlight) return null;` 无 pending 排队补发与失败重试，且定时周期 120s；PR `#149` 在 `handleLocalSpeechLifecycle` / `handleUserDemoSpeak` 新增 3 处高频 `scheduleSilentSync`，大幅抬高 `_syncInFlight` 碰撞概率，导致 `{ force: true }` 的 `voice_call_on` 被静默丢弃 |
| **`#1142-A` 双仓覆写 & 家长区黏滞** | `b18ea0c767d5dab98a7b450b8178dec9f4891be7`（`#1010`） + `dc00cfd`（`#987`） | PR `#94`（`#1010`） + PR `#88`（`#987`） | `2026-12-29T05:53:59Z` | 同上 | `2027-01-01T09:51Z` | ① `backend/app/bridge.py:277-287, 510-544` 与 `main.py:4522-4530` 无单调版本防旧包回写，迟到 `/frontend/state` 覆盖新 `voice_call_on`；② `backend/app/main.py:2645` `open_layer = sb_snap_dict.get("open_layer") or hub_snap.get("open_layer")` 导致单仓清零后仍永久黏滞 `parent_private`；③ `app.js:1374-1376` 仅刷 `/bridge/sync` 不刷 `/frontend/state`，`sdk-actions.js:265` 未对齐语音态，409 与 `parent_private` 均缺结构化提示 |
| **`#1142-B` 切关弹层不关与抽屉倒灌** | `6b02246`（初始壳层 `applyCommand`） + 选课抽屉异步改造 | PR `#11` / 后续懒加载 PR | `2026-12-19` 起存续 | PR `#149`（`2027-01-01T06:55:48Z`）后实测切课频繁暴露 | `2027-01-01T10:01Z` | ① `frontend/app.js:2227-2337` `applyCommand("stage.show")` 漏调 `closeLayer("lessons-layer")` 等冲突层（仅手点 `navigateToLesson` L2997 有关层）；② `frontend/app.js:2894-2944` `openLessonDrawer()` 在多个 `await` 后无条件 `showLayer("lessons-layer")`，无导航代际取消令牌防倒灌；③ 后端返回 200 写入异步队列而前端静默拦截时调用方不知情 |
| **`#1144` 听数字乱放东西连点提交** | `00d68ff` | PR `#10`（`#698`） | `2026-12-19` | `3dbdd39b`（PR `#149` / `#1134`，`2027-01-01T06:55:48Z` 恢复常规关本地播报并移除 165ms RMS 静音） | `2027-01-01T09:58Z` | ① `templates_src/kit.js:870-896` `VM.parseNumber` 直接 `raw.match(/\d{1,3}/)` 从任意算式/复述句抽取首个数字（`"3+几=5"` → `3`）；② `templates_src/count_bond.src.html:2245-2258, 2313` 在 `Kit.VoiceCall.on("transcript", ...)` 中不验 `isFinal`、不排斥算式直接塞 3 颗进右盘并 `checkBtn.click()`；③ `kit.js:1011` `on()` 不清理叠加监听器 + `app.js:1589, 1982` 透传流式分片并硬编码 `isFinal: true`；PR `#149` 恢复本地读题和数数配音后放大回声/流式吐字彻底引爆 |
| **`#1146` 双声打架（本地朗读 vs AI 语音）** | `3dbdd39bebe7cc7170f6a88cf927583f0c795bcf`（直接触发） + `9c0497f`（早期 `onTranscript` 未置 `aiSpeaking`） | PR `#149`（`#1134`） + PR `#74`（`#950`） | `2027-01-01T06:55:48Z`（PR `#149`） | 同上（上线约 3 小时后实测爆发） | `2027-01-01T10:02Z` | PR `#149` 废除 `#1064` 方案 A，将 `hanzi_grade` 等常规关进关自动读题在连麦态改为 Layer 1 本地直出（`hanzi_grade.src.html:331` 260ms 延迟触发 `Kit.speak`），但 `frontend/app.js:1950-1961` 收到 `onTranscript(role="assistant")` 时只调 `interruptLocalSpeech` 却**未同步拉高 `setAssistantSpeaking(true)`**，导致 `AudioArbiter` 误以为 `aiSpeaking=false` 而直接放行本地朗读，与 AI 波波下行语音同刻双声打架 |

- **时间线核验结论**：全部首次引入 commit（`2026-12-19` → `2026-12-29` → `2027-01-01T06:55:48Z` PR `#149`）均严格早于线上首次发生时间（`2027-01-01T09:51Z ~ 10:03Z`），因果链完全闭环无冲突。

---

## 2. 本地真实复现证据（`master@3dbdd39`，遵循 #669）

在未修复主干 `3dbdd39` 上通过本地真实 FastAPI `TestClient` 与本地真实 `uvicorn` + SQLite + 无头 Chromium 实测全部 6 组改前先红证据：
1. **E1（`open_layer` 黏滞）**：`/frontend/state` 清除 `open_layer=null` 后，`/api/agent/state` 仍返回 `"stage_context": {"open_layer": "parent_private"}`、`interactive_actions_len: 0`。
2. **E2 / E2b（旧包覆写 409 & 家长区无提示）**：`voice_call_on` 后迟到旧 `/frontend/state(voice_explicit_off=true)` 立即将后端覆写，导致 `/api/agent/navigate` 返回 `409 target_voice_call_off`（无 `correction_hint`）；开麦+家长区打开时 `/api/agent/navigate` 返回 `200` 且 `warnings: [], has_open_layer_field: false`。
3. **E3（前端 `_syncInFlight` 静默丢包）**：前序 `syncNow("voice_call_off", {force:true})` 在途时，`syncNow("voice_call_on", {force:true})` 返回 `null`，`calls_sent_count: 1`（`voice_call_on` 永久丢失）。
4. **E4（`hanzi-blocks-huiyi` 选课抽屉未关）**：打开 `#btn-lessons` 后 `/api/agent/navigate(lesson_id="hanzi-blocks-huiyi")` 返回 `http_status: 200, event_ids: [1, 2]`，但 `open_layer_after_nav: "lessons-layer", lessons_layer_hidden: false`。
5. **E5（`w03-math-compare` 念算式误放 3 颗）**：真实打开 `w03-math-compare` 第 1 轮（「已经有了 3 颗，再加几颗变成 5 颗？」），注入 `voice.transcript` `{transcript: "3+几=5", isFinal: false}` 后，`before_right_items: 0 → after_right_items: 3`，`auto_bond_check_clicks: 1`（且 `parseNumber("3+几=5") === 3`）。
6. **E6（`hanzi-preschool_4_5-u01` 双声打架 & 语速基线）**：执行 `app.js:1955-1956` AI `assistant` 转写路径后 `aiSpeakingAfterAssistantTranscript: false`，紧接着 `arbiter.requestLocalSpeech` 返回 `allowed: true, deferred: false`（`overlap_risk_confirmed: true`）；语速基线确认 `audio.js:806` 为 `u.rate = isEn ? 0.86 : 0.92`，无降速参数。

---

## 3. 近 14 天 `voice_site_wakeup` 域 17 次故障演进与“10 期 52 条护栏为何全部失灵”盲区矩阵

| 既往护栏期次 | 对应脚本与规则 | 原本守卫范围 | 为何未能拦截 `#1142-A` / `#1142-B` / `#1144` / `#1146`（精准盲区） |
|---|---|---|---|
| 一~五期（`#878/#944/#949/#953/#999`） | `V1~V22` | 假绿灯、废弃 WS 握手、首屏预算、字幕单写口、交互桥 | 只守建连、字幕 DOM 与静态预算，零覆盖 `StateBridge` 并发丢包、双仓一致性、切关弹层清理与模板上行语音误触 |
| 六期（`#1018`） | `V23~V26` + `test_goal1010*` | **单向**关麦拦截（关麦调 `navigate_stage` 必须 409）、`client_id` 隔离、零固定等待 | **单向护栏陷阱**：全仓 0 个测试测过 `voice_call_off → voice_call_on → navigate_stage` 往返恢复闭环，未测 `_syncInFlight` 竞态与双仓乱序覆写 |
| 七期（`#1046/#1047`） | `V27~V30` | 首页导航入口可达性、结算字幕一致性 | 只测 `/api/agent/navigate` 返回 200 与 schema，未断言在 `lessons-layer` / `parent_private` 打开时切关后冲突层关闭与目标关卡真实留驻 |
| 八期（`#1080`） | `V31~V35` + `I1~I8` | 四层动作闭合、模板禁绕过 `AudioArbiter`、切关清 `_deferredPrompt`、反代双通道密钥 | `I1` 在 `AudioArbiter` 内部单测 `aiSpeaking=true` 时生效，但未校验 `app.js:1950` `onTranscript(role="assistant")` 是否真的把 `aiSpeaking` 置为 `true`；完全未审上行 `Kit.VoiceCall.on("transcript")` |
| 九期（`#1096`） | `VA1~VA6` | 三通道下行音频路由（点播直出、拼音不走 AI、进关协调） | 仅关注**下行发声路由**，未覆盖上行 ASR 触发游戏自动操作（`#1144`），且未锁死语速基线防降速（`#1146`） |
| 十期（`#1125`） | `VB1~VB6` | 关麦禁绕大模型、MP3 压缩与 >=1MB 缓存、下载期看门狗、反假绿灯 E2E | 聚焦下行 TTS 性能与可靠性 SLA，未覆盖 PR `#149`（`#1134`）重构后新增的 3 处高频 `scheduleSilentSync` 并发同步冲突及连麦态本地直出与 AI 下行语音的实时互斥闭环 |

### 五大结构性根因总结
1. **单向安全护栏 vs 双向状态机闭环缺位**：`#1010` 封堵了“关麦不能切”，却没锁住“关了再开必须立刻能切”。
2. **三路状态同步分裂（SDK Push / `/bridge/sync` / `/frontend/state`）无版本契约**：任一路丢包、迟到或黏滞就会出现“助手看到已开麦、后端坚持已关麦、状态停在家长区”的脑裂。
3. **只验接口 200 下发，不验前台视觉留驻**：切关时未把冲突弹层关闭与异步抽屉防倒灌纳入不变量。
4. **只守下行 TTS 发声，盲视上行 ASR 自动改写游戏状态**：自 `#698` 起 20 个模板埋入裸 `Kit.VoiceCall.on("transcript")`，其中 `count_bond` / `flash_card` / `pattern_strip` 直接听数字/词自动操作与提交，在 `#1134` 改变音频形态后全面引爆。
5. **音频焦点信号源不全 + 缺少语速红线锁死**：`AudioArbiter` 依赖 `onVoiceState(speaking)` 单一信号，忽略了 `onTranscript(assistant)` / 下行播放窗口；且无自动化守卫防止后续修打架时误把语速调慢。

---

## 4. 状态机核心不变量与第十一期护栏（`VS1~VS7`）

为彻底终结“修一处、炸三处”的循环，落地第十一期护栏 `tools/check_voice_state_sync_nav_guardrails.py`（声明式契约 `tools/voice_state_sync_nav_contract.json` + 棘轮基线 `tools/voice_state_sync_nav_baseline.json`）：

| 规则 | 守卫核心不变量 | 覆盖故障 | 债务模式 |
|---|---|---|---|
| **`VS1`** | 声明式契约完整性与阈值不可退化（`min_zh_speech_rate >= 0.92`, `min_en_speech_rate >= 0.86`, 禁降速 `< 0.95` 等） | 全局红线 | **严格零债务** |
| **`VS2`** | 前端语音状态同步防丢包与三源一致：`bridge.js` `syncNow` 遇 `_syncInFlight` 必入 pending 排队补发（禁静默丢 `{force:true}`）；`app.js` 切换通话态必双通道强刷；`sdk-actions.js` 切关前对齐语音态 | `#1142-A` | 棘轮锁定 `#1142` 在途债务 |
| **`VS3`** | 后端双仓单调防回写、`open_layer` 按时间合并（禁 `sb or hub` 黏滞 `parent_private`）、409 与 `parent_private` 结构化 `correction_hint` 提示 | `#1142-A` | 棘轮锁定 `#1142` 在途债务 |
| **`VS4`** | 切关留驻与弹层防冲刷：`applyCommand("stage.show")` 切非 `companion` 必关 `lessons-layer` 等冲突层；`openLessonDrawer()` 异步后校验导航代际禁倒灌 | `#1142-B` | 棘轮锁定 `#1142` 在途债务 |
| **`VS5`** | 反流式语音与算式复述误触：`count_bond` / `flash_card` / `pattern_strip` 禁听单数字直接放东西/自动点 `bond-check` 提交；`Kit.VoiceCall.on` 须防重复叠加；壳层禁把流式分片硬编码 `isFinal: true`；算式/复述句必排斥 | `#1144` | 棘轮锁定 `#1144` 在途债务 |
| **`VS6`** | 单音频焦点互斥（`onTranscript(assistant)` 须同步 `aiSpeaking` 护栏防与 `hanzi_grade` 等本地读题打架）+ **严禁调慢语速红线（严格零债务：`zh >= 0.92`, `en >= 0.86`, 禁 `<0.95` 降速）** + **安全底线（严格零债务：关麦 409 禁削弱、家长私密零泄露、禁借 `test.simishu.ai`）** | `#1146` + 安全红线 | 安全与语速**严格零债务**；`onTranscript` 同步棘轮锁定 `#1146` 在途债务 |
| **`VS7`** | 自完备文件清单、CI 门禁接线、复盘/设计/验收/铁律文档、新增 E2E 严格 0 处未标注固定等待 | 工程自完备 | **严格零债务** |

---

## 5. 与 `#1142` / `#1144` / `#1146` 的零冲突隔离与清债路线

1. **严格零运行时文件冲突**：本目标 `#1143` 绝不修改 `backend/app/*`、`frontend/app.js`、`frontend/js/*`、`frontend/dist/*`、`templates_src/*`、`templates/*`，全部契约、守卫脚本、单测、E2E 与复盘文档为全新独立文件，仅在 `.github/workflows/backend-tests.yml` 追加 1 个 CI 步骤并在 `docs/design/voice-audio-wakeup-invariants.md` 追加第 9 节。
2. **自动清债与锁死零债务**：随着 `#1142`（Task `#3427`）、`#1144`（Task `#3429`）、`#1146` 依次合入 `master`，`tools/voice_state_sync_nav_baseline.json` 中对应的在途债务项将逐条自动转为 `RETIRED DEBT`；全部合入后清空基线并将 CI 切换为 `python tools/check_voice_state_sync_nav_guardrails.py --strict-no-debt` 永久锁死零债务。
