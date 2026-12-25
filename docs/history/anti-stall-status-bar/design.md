# 目标 #863 设计文档：启蒙岛交互防哑火与可观测加固

## 1. 背景与根因

基于用户对正式站 `https://kids-island.tonglu.ai/` 的多次真实反馈（目标 `#863`）与改前基线复现实验，定位到三类核心痛点：

1. **首屏被助手唤醒同步阻塞**：`frontend/app.js` 的 `boot()` 在隐藏 `#boot-overlay` 之前同步执行 `await state.supaiSdk.init()`，当站点助手 Task 冷启动耗时 3–15 秒时，首页长时间卡在加载遮罩，无法点击选关游玩。
2. **面向用户的技术黑话造成困惑**：`frontend/js/audio.js` 在语音活跃态向 `#audio-status` 写入「智能语音协调中」，`voice-call-client.js` / `supai-sdk-bridge.js` / `app.js` / `speak_quest` 存在「同路平台 SDK」「Permissions-Policy」「HTTP 403」「0帧」「待平台 #699」「音频引擎」等技术黑话。
3. **黑盒交互与静默吞错**：用户开口说话或打字后缺乏实时麦克风音量波纹与「你说 / 波波说」双人字幕回显；部分 `catch {}` 静默吞错；发送文字前若助手未唤醒，未主动触发唤醒与状态反馈。

## 2. 核心设计方案

### 2.1 统一状态机与人话翻译层（`frontend/js/assistant-status.js`）
- 集中维护 4 大可观测状态：助手唤醒态（`waking / ready / standby / disconnected / offline`）、麦克风态与 5 柱实时音量电平（`micLevel / micBars`）、双人字幕回显（`userEcho / assistantEcho`）及最近 12 条脱敏诊断事件（`events`）。
- 统一通过 `stripJargonForUser()` 与 `toFriendlyVoiceReason()` 把底层异常码与英文报错翻译为儿童/家长秒懂的大白话，并严格剥离 `Bearer` / `x-supai-token` / `supai_session` / `parent_token` 等敏感凭证与尖括号。

### 2.2 紧凑状态条、实时音量波纹与人话诊断浮层
- 遵循手机端不新增常驻占用主内容区横幅原则：状态胶囊 `#assistant-status-pill`、5 柱实时音量指示 `#mic-level-meter`、异常一键重试 `#btn-quick-wake` 与紧凑用户回显 `#user-echo-chip` 均融入底部已有 `#subtitle-rail`，保持主舞台占比 75%–85%、双视口（1024×768 & 390×844）0 横向溢出。
- 点击状态胶囊展开浮层 `#assistant-diag-panel`（不挤压画布），展示人话原因、排查建议、实时音量条、双人字幕回显、最近事件记录及「重新叫醒小助手」「打字和波波说」两个大触控热区（≥48px）按钮。

### 2.3 永不哑火的文字 + 高频快捷兜底
- `#talk-layer` 顶部展示大白话状态 + 「重新叫醒小助手」按钮；快捷按钮区首排新增「换一关」「读一遍」「给我提示」「重新叫醒小助手」，并完整保留原有快捷按钮。
- `sendChildSpeak()` 立即回显 `你说：<文本>`；若助手未唤醒则自动后台触发 `wakeAssistant({ reason: "text_fallback" })`；若助手在线同步 `pushState({ notifyAgent: true })`；「读一遍」同步触发本地 `subtitle.replay()` 零延迟响应。

### 2.4 打开即玩（非阻塞预热）与首屏预算守卫
- `boot()` 在 `/api/courses` 与 `/api/profiles` 就绪、欢迎波波渲染后立即 `showBoot(false)` 并设 `data-ready="true"`，后台调用 `startAssistantWarmup()` 异步完成 `supaiSdk.init()` / `voice.start()` / `voiceCall.init()`，并修复了 `voiceCall.init()` 在 SDK 报错后用 `disabled` 覆盖真实错误态的竞态。
- 将次级家长看板渲染（972 行）按需抽离至 `frontend/js/parent-report.js` 动态 `import()`，保持 1 Mbps 弱网首屏总传输稳低于 160 KB 预算，且状态胶囊采用清晰系统无衬线字体避免触发非首屏字体分片下载。

## 3. 决策记录

- **状态胶囊布局选择**：选择融入 `#subtitle-rail` + 浮层展开诊断面板，否决“在顶栏下方新增常驻提示横幅”方案，原因是避免挤压手机端主画布并严格满足主舞台 75%–85% 占比约束。
- **首屏预算优化选择**：将仅家长锁解锁后才使用的家长看板渲染器抽离为按需模块 `frontend/js/parent-report.js`，既不削弱任何交互可见性，又让 1 Mbps 首屏传输预算反降。
- **既有契约兼容**：保留 `#call-label`、`#audio-status`（非黑话态）与「开启/关闭常开通话」等既有回归断言；仅彻底清除「智能语音协调中」等技术黑话并新增自动化静态+浏览器双守卫。
