# 目标 #1153 验收文档：理清启蒙岛声音按钮语义（AI 通话开关 vs 关卡本地收音）

## 1. 用户原话（最高权威）
1. 「汉字闯关，有两个问题，……」（2027-01-01 13:23Z，Web）
2. 「第二个问题是，现在的声音按钮语义有点奇怪，我理解应该表示的是是否开启AI通话。但现在一关了它，就所有声音都不收了，这完全不对」（2027-01-01 13:26Z，Web）
3. 「不是，不是说发音，是收声音」（2027-01-01 13:27Z，Web）
4. 「话筒关了，你也不能连普通语音收声音的关也不收音了，那个话筒不表示关话筒，只表示不开AI通话而已」（2027-01-01 13:28Z，Web）
5. 「就是刚才那个，你要去看一下这个语音麦克风这个图标，一定要理解正确。它只表示是否开启 AI 通话，不表示关麦克风。所有的整体要去看一下，所有的把它理解成关麦克风的地方全部都，那个全部都那个，那要修正掉。」（2027-01-01 13:29Z，语音）

## 2. 根因与引入 Commit 溯源
- `00d68ff`（PR #10，#698）：顶栏 `#btn-call` 使用裸麦克风 SVG 与 `已关麦 / 麦已开 / 麦离线 / 轻触开麦` 标签，在移动端（≤640px `.btn-label` 隐藏）仅露出麦克风图标，且 `speak_quest` / `kit.js` 将关闭通话态映射为 `点此开麦`、`已关麦·重开`、`语音已关闭` 并用 `requestStart()` 强行重开 AI 通话。
- `d818aef`（PR #56，#863）：`assistant-status.js` 将 `vcStatus === "disabled"` 映射为 `micState = "muted"`、`micLabel = "麦克风已关闭"`。
- `ef53530`（PR #131，#1074）：`ai_tutor_bot` 沿用 `已关麦·点此重开` 与 `requestStart()`。
- 同时 `hanzi_grade` 的 `read_aloud` 跟读题未接入本地 `SpeakVoiceRouter` 与 `transcript` 监听，`english_reader` 的 `speak_echo` 未订阅 `Kit.VoiceCall.on("transcript")`，`SpeakVoiceRouter` 硬编码 `zh-CN` 导致英语跟读识别语言错误。

## 3. 改造方案与全仓逐处清查
- **顶栏图标与文案**：`frontend/index.html` 将 `#btn-call` 替换为 `data-icon="ai-call"` 听筒+声波 SVG、`aria-label="AI 语音通话开关"`；`frontend/app.js` 改标签为 `通话已关 / 点开通话 / 通话受限 / 通话待连 / 通话中`，`btnVcallToggle` 改为 `开启 AI 通话 / 关闭 AI 通话`。
- **助手状态栏**：`frontend/js/assistant-status.js` 引入 `voiceRoute`，本地收音活跃时显式展示 `micState="listening"` / `micLabel="关卡正在收音"`；AI 通话关闭且无本地收音时展示 `micState="call_off"` / `micLabel="AI 通话已关（关卡可正常收音）"`，保留 `assistantLabel="自动语音播报"`（E8 守卫）。
- **独立本地收音通道**：`templates_src/kit.js` 新增 `Kit.VoiceCall.requestLocalCapture()`（派发 `voice.request_local_capture`）和 `mountCue({ localCapture: true })`，AI 辅助胶囊关态改 `"AI通话已关"`（6 字满足 E10）；`frontend/app.js` 处理 `voice.request_local_capture` 仅启动/重试 `SpeakVoiceRouter` 本地收音，严禁写入 `kids-island:call-enabled` 或触发 AI 通话。
- **全站 7 类语音收音关卡全覆盖**：`speak_quest`、`hanzi_grade`（`read_aloud` 新增本地跟读收音与匹配过关）、`pinyin_magic`（`confusable_lab`）、`english_phonics_lab`（`sight_words`，`en-US`）、`english_reader`（`speak_echo`，`en-US` + 订阅 `transcript`）、`ai_tutor_bot`（`localOnly`）、`ai_brain_teaser`（`localOnly`）。
- **护栏兼容**：完整保留 `#972` 零外发、`#1010` 409 远端切课拦截、`#1142` 重开 AI 通话即时同步、`#1146` 单焦点互斥（零语速改动）。

## 4. 验收测试矩阵
- 后端单测与全仓静态审计：`backend/tests/test_goal1153_ai_call_vs_local_mic_semantics.py`
- 双视口（`1024×768` & `390×844`）Playwright E2E：`frontend_tests/test_goal1153_ai_call_vs_local_mic_e2e.py`
- 全套 `tools/check_*.py` 守卫、`build_frontend.py --check`、`build_templates.py --check`、`verify_site_release.py --strict-proxy`
- 线上正式站 `https://kids-island.tonglu.ai/` 发布后实测与双视口截图。
