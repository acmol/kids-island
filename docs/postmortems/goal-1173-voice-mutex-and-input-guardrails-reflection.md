# 目标 #1173 三期深度反思报告：启蒙岛语音交互防误触与单音频焦点互斥十二期护栏（`VM1~VM6`）

> **告警来源**：`master_check_plan` `repeated_fault_alerts` 硬告警——「小小AI启蒙岛」（`acmol/kids-island`）`voice_site_wakeup` 域近 14 天累计爆发 **17 次重复故障**。在上一期专项反思 `#1143`（2027-01-01 09:54Z 启动，PR `#152` 落地十一期 `VS1~VS7` 棘轮基线）之后，线上紧接着爆发 `#1144`（听数字自动放东西/误点提交）与 `#1146`（本地读题语音与 AI 语音双声打架，且属主明确红线：**「我觉得语速太快不是啥问题，就是两个打架是问题。你不要最后把语速给我调慢了。」**）。
> 本期 `#1173` 在 `#1144`（PR `#151`）、`#1143`（PR `#152`）、`#1146`（PR `#153`）、`#1153`（PR `#159`）、`#1157`（PR `#161/#163`）合入后的最新主干 `master@8f447f1` 上开展彻底的全仓深挖，**实锤揪出 4 类既有 11 期护栏仍完全漏网的真实缺陷**，并同步完成修复、清零十一期剩余 5 项在途债务、落地十二期全仓零债务门禁 `VM1~VM6`。

---

## 1. `#1143` 之后新增 `#1144` / `#1146` 引入链与时间线对照（遵循 #662）

| 故障线 | 首次引入 Commit（SHA） | 关联 PR / 目标 | 引入合入时间（UTC） | 触发/放大 Commit | 线上首次发生时间（UTC） | 修复 Commit（已合入） | 本期 `#1173` 挖出的深层残余盲区 |
|---|---|---|---|---|---|---|---|
| **`#1144` 听数字乱放物/误点提交** | `00d68ff`（`#698` 初始语音转写快捷交互） | PR `#10`（`#698`） | `2026-12-19` | `3dbdd39b`（PR `#149` / `#1134`，`2027-01-01T06:55:48Z` 恢复常规关本地播音并移除 165ms RMS 硬杀） | `2027-01-01T09:58Z`（Task `#3194`） | `19b8075`（PR `#151`，`2027-01-01T11:11:50Z`） | ① `Kit.VoiceCall.on` 仍无去重与命名槽替换，10 个实验台模板说 2 次「重玩」即叠加 4 个监听器并发读题；② `science_lab` 仍用松散正则 `/太阳\|下雨\|转.../` 听闲聊自动调 `currentLabCtrl.next()`；③ 全仓 30 模板缺少统一语音输入分类契约 |
| **`#1146` 本地读题 vs AI 语音双声打架** | `3dbdd39b`（PR `#149` 常规读题改本地直出）+ `9c0497f`（PR `#74` `onTranscript(assistant)` 缺保护态） | PR `#149`（`#1134`）/ PR `#74`（`#950`） | `2027-01-01T06:55:48Z` | 同上（上线约 3 小时后实测爆发） | `2027-01-01T10:02–10:03Z`（Task `#3194`） | `a121f3c`（PR `#153`，`2027-01-01T12:29:01Z`） | ① `english_phonics_lab.src.html:317-332` 用局部变量别名 `var s = window.speechSynthesis; s.speak(u)` 完美逃逸八期 `V32` 正则，且暴露可降速的 `opts.rate`；② `frontend/` 与直出模板 `stage_count.html` 缺少全仓白名单音频守卫与全仓语速扫描；③ 十一期 `VS6` 漏认 `noteAssistantTranscript()` 导致基线仍挂 5 项在途债务 |

- **时间线闭合核验**：全部首次引入 commit（`2026-12-19` → `2027-01-01T06:55:48Z`）均严格早于线上首次发生时间（`2027-01-01T09:58Z` / `10:02Z`），因果链完全闭合。

---

## 2. 为何前 11 期护栏（`V1~V35`, `VA1~VA6`, `VB1~VB6`, `VS1~VS7`）未能彻底封堵？

| 盲区维度 | 既有护栏漏洞根因 | 本期在 `master@8f447f1` 实测先红实锤 |
|---|---|---|
| **盲区 1：字面量正则被局部变量别名轻易绕过** | 八期 `V32`（`check_voice_wakeup_v8_guardrails.py:331`）仅搜索 `r"\bspeechSynthesis\.speak\s*\("`，未拦截 `var s = window.speechSynthesis; s.speak(u)` 或 `new SpeechSynthesisUtterance`，且完全不扫描 `frontend/` 与直出 `templates/*.html` | `english_phonics_lab.src.html:317-332` 公然裸调 `s.speak(u)` 且允许 `opts.rate` 降速，但 `check_voice_wakeup_v8_guardrails.py` 返回 `V32: blocking=0`！ |
| **盲区 2：只治理点状已出事模板，未建立全仓 30 模板语音输入契约** | `#1144` 与十一期 `VS5` 仅锁定 `count_bond`/`flash_card`/`pattern_strip` 三模板，未对全仓 30 模板（尤其 10 个理科/语文交互实验台）做统一分类与行为边界约束 | 在 `master@8f447f1` 真浏览器打开 `science_lab`（造雨小实验），注入闲聊 `"今天太阳好大呀"`，实验状态立刻被误推进（`EXP_E3_SCIENCE_LAB_CHANGED_ON_CASUAL_SUN: True`） |
| **盲区 3：监听器重复叠加泄漏未从共享库根治** | `templates_src/kit.js:1023` 的 `Kit.VoiceCall.on` 仅 `push(fn)` 无去重也无命名槽替换，10 个实验台模板在 `init()` 里听到「重玩」直接重调 `init()`，监听器按 `2^N` 指数级暴涨 | 在 `master@8f447f1` 真浏览器打开 `math_lab_g35`，注入 2 次 `"重玩"` 后再发 1 次 `"朗读"`，单句竟并发触发 **4 次** `Kit.speak`（`readCallsAfterTwoReplays: 4`） |
| **盲区 4：棘轮基线长期挂账 + 语速检查覆盖面不全** | 十一期 `VS1~VS7` 仍有 5 项在途债务滞留 `voice_state_sync_nav_baseline.json`（未能开启 `--strict-no-debt`）；语速检查仅扫 `audio.js`/`kit.js`/`main.py`，漏扫全仓模板与 `stage_count.html` | `check_voice_state_sync_nav_guardrails.py --strict-no-debt` FAIL（5 项阻断：`VS2/VS3/VS4/VS5/VS6`） |

---

## 3. 全仓盘点全景矩阵（30 个模板 + 27 个前端模块 + 后端）

### 3.1 全仓音频播放入口白名单（严格 5 处受控入口，其余全仓零容忍）
| 文件路径 | 允许能力 | 强制安全不变量 |
|---|---|---|
| `frontend/js/audio.js` | `speechSynthesis` + `new Audio` | 100% 过 `AudioArbiter` + `_prePlayYielded` 硬件门禁；语速锁死 `zh=0.92 / en=0.86` |
| `frontend/js/platform-tts.js` | 单一复用 `_sharedAudioEl = new Audio()` | 100% 过 `_prePlayYielded` 硬件门禁；无降速参数 |
| `frontend/js/voice-stage-bridge.js` | 仅 `speechSynthesis.cancel()` | 严禁构造 `SpeechSynthesisUtterance` 或调用 `.speak()` |
| `templates_src/kit.js` | 独立态（`!isHostedFrame()`）`speechSynthesis` 回退 | 托管态必先委托 `stage.demo_speak` 交给父窗口 `AudioArbiter`；独立态语速锁死 `zh=0.88 / en=0.86` |
| `templates/stage_count.html` | 独立态（`!isHosted()`）`speechSynthesis` 回退 | 托管态必先委托 `stage.demo_speak`；必须响应 `voice.tts_stop`/`voice.tts_mute`/`voice.call_state` 停播；语速锁死 `0.88` |

> **本次彻底清除的违规点**：移除 `templates_src/english_phonics_lab.src.html` 内部 30+ 行裸 `window.speechSynthesis` 与 `opts.rate` 动态语速口子，统一收口至 `Kit.speak(spoken, "en-US", ...)`。全仓 28 个 `templates_src/*.src.html` 与非白名单 `frontend/` 模块现已达成 **0 处裸 `speechSynthesis` / 0 处裸 `new Audio` / 0 处 `<audio>`**。

### 3.2 全仓 30 模板语音输入能力分类契约（`tools/voice_mutex_input_contract.json`）
| 分类 | 数量 | 模板清单 | 强制契约 |
|---|---|---|---|
| `none`（纯触控零监听） | 6 | `block_maze`, `classify_lab`, `hanzi_magic`, `story_theater`, `sample_tap`, `stage_count` | 严禁注册 `Kit.VoiceCall.on("transcript", ...)` |
| `passive_reject_only`（被动拒识） | 3 | `count_bond`, `flash_card`（测验态）, `pattern_strip` | 被动 `transcript` 严禁调 `parseNumber` / `submitVoice*` / `.click()` |
| `strict_nav_helper`（精确整句辅助口令） | 10 | `data_chart_lab`, `geometry_sandbox`, `idiom_vocab_arena`, `life_math_studio`, `math_lab_g35`, `poetry_garden`, `reading_detective`, `science_lab`, `sentence_builder`, `word_problem_atelier` | 必须使用 `{ key }` 防重复注册叠加 + `Kit.VoiceCall.matchExactCommand` 精确整句匹配，严禁调用 `.next()` / `.click()` / `parseNumber` / `submit*` 推进答题或实验进度 |
| `controlled_voice_interactive`（受控口语/AI互动） | 11 | `speak_quest`, `pinyin_magic`, `english_phonics_lab`, `english_reader`, `hanzi_grade`, `ai_theater`, `ai_detective`, `ai_magic_studio`, `ai_roleplay_world`, `ai_brain_teaser`, `ai_tutor_bot` | 必须通过壳层与 `Kit.VoiceCall` 受控路由（禁裸 `SpeechRecognition`），并经双层 `isFinal=false` 流式中间态过滤 |

---

## 4. 十二期全仓零债务门禁（`VM1~VM6`）与十一期清债闭环

1. **十二期门禁 `tools/check_voice_mutex_and_input_guardrails.py`（严格 `--strict-no-debt`）**：
   - `VM1`：声明式契约阈值不可退化 + 全仓 30 模板 100% 穷举登记；
   - `VM2`：全仓白名单封杀裸 `speechSynthesis` / `SpeechSynthesisUtterance` / `new Audio` / `<audio>`（免疫别名绕过）+ 单音频焦点互斥核心链校验；
   - `VM3`：全仓 30 模板语音输入防误触契约 + `Kit.VoiceCall.on` 去重/key 替换 + 精确整句指令 + 算式拒识 + 双层 `isFinal=false` 过滤；
   - `VM4`：全仓语速防调慢硬红线（`audio.js zh>=0.92/en>=0.86`, `kit.js zh>=0.88/en>=0.86`, `stage_count>=0.88`, 全模板禁动态 `rate`, 全仓禁 `<0.95` `speed_ratio/playbackRate`）；
   - `VM5`：关麦 409（含 `correction_hint`）、家长私密防护、三处 `system_prompt` 一致性与禁碰 `test.simishu.ai`；
   - `VM6`：CI 接线、十一期 `--strict-no-debt`、复盘/设计/验收文档齐全与新增 E2E 零未标注固定等待。
2. **十一期 `VS1~VS7` 彻底清零锁死**：
   - 补齐 `sdk-actions.js` `navigate_stage` 语音态对齐（`VS2`）、`backend/app/main.py` 409 结构化 `correction_hint`（`VS3`）、`frontend/app.js` `openLessonDrawer` 导航代际防倒灌（`VS4`）、`templates_src/kit.js` `VoiceCall.on` 去重与命名槽替换（`VS5`），并让 `VS6` 识别 `noteAssistantTranscript()`；清空 `tools/voice_state_sync_nav_baseline.json`，CI 升级为 `check_voice_state_sync_nav_guardrails.py --strict-no-debt`。
