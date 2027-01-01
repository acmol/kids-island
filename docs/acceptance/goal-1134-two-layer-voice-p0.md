# 目标 #1134 验收与架构设计文档：启蒙岛两层语音架构重构 P0（站点侧）

## 1. 背景与最高红线
基于用户两层人机接口共识（Task #3398）与启蒙岛语音重思考报告（Task #3400，`report_id: owc7kq7j5nhfbbbg2ecjg773d2qm6spa`），本次 P0 改造在不改变任何用户可见界面与交互概念的前提下，落地站点侧两层语音分工底座：
- **用户界面零变化红线**：不新增任何“全双工 / 连麦开关 / 单轮求助”等 UI 按钮、模式切换或技术术语；iPad 横屏（1024×768）与手机竖屏（390×844）首页 14 个可见控件与顶栏 5 钮完全不变。

## 2. 核心改造清单
1. **彻底废除 `#1064` 方案 A（常规关自动读题转大模型）**
   - `frontend/app.js`（`handleUserDemoSpeak`）与 `frontend/js/action-sync.js`（`forwardTemplateSpeechToAgent`）引入开放式 AI 创意剧场白名单 `AI_HOSTED_INTRO_TEMPLATES = Set(["ai_theater", "ai_roleplay_world", "ai_magic_studio"])`；
   - 所有常规关卡（识字/拼音/数学/科学/逻辑/编程/英语/古诗/故事剧场等）的进关/切题自动读题、主动点击播音（读题/重听/听示范/听发音/短点波波）、拼音/英语标准音及轻音效，一律走 **Layer 1 行动层原生语音**极速直出（严格 0 大模型推理，连麦/非连麦一致）；
   - 仅 `ai_theater` / `ai_roleplay_world` / `ai_magic_studio` 在连麦自动开场时保留 `forwardTemplateSpeechToAgent`。
2. **移除前端 165ms 裸 RMS 音量硬杀 + P1 高保护让权**
   - 移除 `frontend/app.js` `onLevel` 中 `rms >= 0.075` 连续 3 帧触发 `interruptLocalSpeech("local_mic_barge_in", { pulseUserMs: 1200 })` 的粗暴逻辑，防止儿童跟读、咳嗽、叹气或环境声误杀本地读题；
   - 保留 `AudioArbiter` 单发声源零叠音不变量（I1~I8）：当 AI 正在说话且孩子主动点击播音/拼音音（P1）时，调用 `SupaiSdkBridge.requestAiYieldForLocalSpeech()`（特性检测 `stopPlayback`/`interruptPlayback`/`interrupt`）并清除 `aiSpeaking`，确保 Layer 1 立刻出声且 `overlapViolations === 0`。
3. **双轨静默上下文同步与跨通道回声/跟读词表上报（与平台侧 `#1135` 对齐）**
   - 常规关自动读题写入 `lastReadPrompt`（遵守盲听与家长私密层脱敏），普通点击与单次答错（`consecutive_wrong < 2`）仅走静默上下文同步（0 唤醒大模型），显式求助与连错卡壳（`consecutive_wrong >= 2`）保持白名单通知；
   - `AudioArbiter`、`StateBridgeClient`、`sdk-context.js` 与 `FrontendStateReport` 扩展结构化 `localSpeech: { speaking, text, ts, currentText, lastSpokenText, endedAt, source }`、`shadowProtectTerms: [...]` 与 `last_read_prompt`；
   - `SupaiSdkBridge` 在起播与结束时优先特性检测调用 `sdk.reportLocalSpeech({ speaking, text, ts, protectTerms })`（同步兼容旧 `reportLocalSpeechStart/End` 与 `pushState({ notifyAgent: false })`），平台 `#1135` 未部署时优雅降级零报错。
4. **护栏与提示词同步**
   - 更新 `tools/voice_audio_routing_contract.json`、`tools/check_voice_audio_routing_guardrails.py`（VA4 新增防回退方案 A、防恢复 165ms RMS 硬杀、防丢 `reportLocalSpeech` 守卫）与 `tools/check_voice_broadcast_guardrails.py`（VB2）；
   - 同步更新 `site.json` 与 `backend/app/tonglu.py` 三处 `system_prompt`（字节级一致，3243/3400 字零预警），首屏外壳 `shell_wire = 147.96KB / 154KB`（零预警）。

## 3. 自动化验证覆盖
- 后端单测与反向变异：`backend/tests/test_goal1134_two_layer_voice_p0.py`
- Playwright 真浏览器端到端：`frontend_tests/test_goal1134_two_layer_voice_p0_e2e.py`
- 既有语音回归同步更新：`test_goal1064_auto_read_aloud_e2e.py`、`test_goal1094_pinyin_and_user_read_aloud_e2e.py`、`test_goal745_hanzi_guide_and_voice_gate.py`、`test_goal821_audio_arbiter.py`、`test_goal1125_voice_broadcast_e2e_guardrails.py`
