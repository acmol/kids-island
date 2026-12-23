# 目标 #821 设计说明：移除「网站播报开关」，落地轻音效保留与单一音频仲裁（AudioArbiter）

## 1. 背景与用户原话（核心诉求）
2026-12-23 用户在语音反馈中明确指出当前站点音频交互的根本矛盾：
- 站点底部左下角存在手动二选一的「网站播报开关」（`#btn-voice` / `data-testid="voice-toggle"`）与语音通话粗暴一刀切静音；
- 关掉后（或通话待命一刀切封杀后），进关与交互完全没有声音提示；开启后又与 AI 助手语音通话冲突打架；
- 要求**彻底移除「网站播报开关」**，不要偷懒甩给用户手动切换，并系统重构为**进关可自然播报、AI 助手可知晓播报态、绝不叠音、且由自动化测试守护**的音频交互体系。

## 2. 架构重构方案

### 2.1 彻底移除「网站播报开关」
- 从 `frontend/index.html`、`frontend/styles.css`、`frontend/app.js`、`frontend/js/audio.js` 彻底删除 `#btn-voice` / `data-testid="voice-toggle"` 按钮、`.voice-orb` 样式、`userMuted` 状态与 `toggleVoice()` 切换逻辑；
- 保留右上角必要的「波波语音通话」控制（`#btn-call`）与「和波波说话」入口（`#btn-bobo-talk`）；
- 复用底部字幕栏已有 `#audio-status` 芯片展示当前仲裁态（`准备就绪` / `智能语音协调中` / `正在播报题目 · 智能防叠音` / `波波说话中` / `正在听你说` / `视频声音播放中 · 旁白静音`），不新增任何手机端常驻占空间的行或横幅（符合 `docs/core-constraints.md` §8）。

### 2.2 两层音频拆分与单一音频仲裁器（`frontend/js/audio-arbiter.js`）
1. **第一层：非人声轻提示音效（SFX）独立保留**
   - `Sfx` 始终保持 `enabled = true`，按键点击、答对叮咚、答错轻提示、得星星与解锁等短促非人声音效永不因开启语音通话而封杀；
   - 由 `AudioArbiter` 的 `onMixDuckChange` 动态调节混音闪避增益：空闲 `1.0`、本地播报 `0.52`、通话待命 `0.44`、AI/用户说话 `0.36`、视频播放 `0.32`。
2. **第二层：人声通道单一仲裁（硬不变式 `activeSpeakerCount <= 1`）**
   - 严格优先级：**用户开口打断（user, 3） > AI 助手波波说话（ai, 2） > 站点本地非 AI 播报（local, 1） > 空闲（none, 0）**；
   - **进关与小喇叭即时发声**：通话待命（`listening` 且 AI/用户未说话）下，站点进关导语、读题与小喇叭均可即时发声，同时通过 `UplinkGate.acquire("web_tts")` 短暂避让麦克风回采；
   - **毫秒级零叠音打断**：监听 SDK `onVoiceState`（`speaking` / `user_speaking` / `userSpeaking` / `vadActive`）、`onLocalSpeechInterrupt`（向后兼容 `#820`）、用户转录以及未避让时的本地麦克风连续高能量语音检测；一旦 AI 开口或用户开口，立即取消 `<audio>` + `speechSynthesis` + 沙箱 iframe `voice.tts_stop`，清空排队队列，并在被打断时 0ms 释放 `web_tts` 上行门控；
   - **AI 说话期间不抢声**：自动导语静默让路更新字幕；仅盲听等 `essentialPrompt` 核心教学读题进入单槽错峰队列，待 AI 说完且用户未打断时自动补播；
   - **看门狗强超时自愈**：任何本地播报均强制挂载最大时长看门狗，即使浏览器 `speechSynthesis` 或 `<audio>` 不回调 `onend`/`onerror`，到期自动终止、复位 `localSpeech.speaking = false`、记录 `watchdogRescues` 并 0ms 释放 `web_tts` 门控，绝不锁死收音；
   - **沙箱模板统一收口**：`templates_src/kit.js` 在托管于父窗口（`isHostedFrame()`）时将全部 `Kit.speak()` 统一委托父窗口 `stage.demo_speak` 经 `AudioArbiter` 仲裁，消除 iframe 与父窗口双声源及 iOS/Chrome 沙箱 `speechSynthesis` 静默失效，同时在 `speak_quest` 开口答题单通道收音活跃期自动让路给孩子本地 ASR。

### 2.3 `localSpeech` 状态同步给 AI 助手波波
- `AudioArbiter` 维护精简脱敏字段：
  ```json
  {
    "speaking": true,
    "currentText": "小熊早起喝牛奶",
    "lastSpokenText": "故事马上开始啦",
    "endedAt": null,
    "source": "template_auto"
  }
  ```
- 盲听模式（`keepSubtitle=true` / `blindMode.active`）下 `currentText` 与 `lastSpokenText` 自动脱敏为 `"（盲听题目播报中）"`，严守 `#702` 双层零泄题红线；并过滤 `Bearer` / `parent_token` / `supai_session` 等敏感模式；
- 同步路径全覆盖：
  1. `StateBridgeClient.buildSnapshot()`（供 SDK `pushState` 与 `/api/profiles/{pid}/bridge/sync`）；
  2. `buildFrontendStatePayload()` → `POST/GET /api/profiles/{pid}/frontend/state`（后端 `FrontendStateReport` 新增 `localSpeech` 字段）；
  3. `SupaiSdkBridge.reportLocalSpeechStart/End`（向后兼容探测调用 SDK 同名方法并静默 `pushState`）；
  4. `site.json`（`agent` / `site_agent`）与 `backend/app/tonglu.py`（`SITE_AGENT_SYSTEM_PROMPT`）三处同步追加 `localSpeech` 协同规范（总长 3158 字，严格 `<= 4000` 字守卫）。

## 3. 诊断日志与可观测性
- 控制台统一前缀 `[kids-island][audio-arbiter]` 输出脱敏日志：`voiceCallActive`、`local speech start`、`local speech end`、`interrupted local speech`、`deferred essential local speech`、`watchdog rescued stuck local speech`（不含正文与密钥，仅记 `source`、`textLen`、`reason`、`inVoiceCall`、`micDucking`、`uplinkMethod`）；
- 运行时可在 DevTools 查看 `window.__kidsIsland.getState().audioArbiter`（含 `activeChannel`、`activeSpeakerCount`、`metrics.overlapViolations`、`metrics.maxConcurrentSpeakers`、`metrics.interruptCount`、`metrics.watchdogRescues`）与 `window.__kidsIsland.getState().localSpeech`；
- Service Worker 缓存版本升级至 `kids-island-shell-v14` 并将 `/js/audio-arbiter.js` 纳入预缓存外壳。

## 4. 回滚策略
- 纯前后端增量重构，无数据库 Schema 破坏性变更；如需回滚，直接 `git revert` 本次 PR 提交并重新运行 `python3 tools/build_templates.py` 与重新部署容器即可。
