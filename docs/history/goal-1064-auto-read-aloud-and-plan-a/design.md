# 目标 #1064 设计说明：全模板自动读题、通话态方案 A 转交波波、毫秒级打断与 `stage.act read_aloud` 打通

## 1. 背景与设计退化溯源
1. **#745（PR #29，`061e882`，2026-12-20）**：原本在 `templates_src/kit.js` 中对语音通话态静默普通模板自动播报。
2. **#821（`df08cdc`，2026-12-24）**：去掉网站播报开关并引入 `AudioArbiter`，但同时将 `templates_src/kit.js` 托管 iframe 中**全部 `Kit.speak()`** 改为 `Kit.emit("stage.demo_speak", ...)` 交顶层父窗口直接播放本地 TTS；且播报启动时通过 `uplinkGate.acquire("web_tts")` 静默上行麦、开启 9000ms `demoEchoGuardUntil` 回声窗口，并要求 `onLevel` 满足 `!uplinkPaused` 才允许打断，导致通话中页面绕过波波直放野播报且用户完全打不断。
3. **#950（PR #74，`9c0497f`，2026-12-27）**：仅拦截了 `subtitle.speak` 转交站点助手，漏掉了 `stage.demo_speak` 旁路。
4. **模板侧遗漏**：`science_lab`（含 `body-g3-life-02`）、`data_chart_lab`、`geometry_sandbox`、`english_reader`、`hanzi_grade`、`hanzi_magic`、`pinyin_magic` 存在进关/切题漏读题；`Kit.say` 丢弃 `opts`；`sdk-actions.js` 与 `supai-sdk-bridge.js` 未注册 `stage.act` / `read_aloud`，导致站点助手下发 `stage.act read_aloud` 返回 `unknown_action:stage.act`。

## 2. 方案 A + 本地毫秒级打断双保险
- **开启通话（波波在线）**：
  - `frontend/app.js` 的 `handleUserDemoSpeak` 与 `frontend/js/audio.js` 的 `speakUserDemo` 实行双重硬闸门：页面本地音频/TTS 播放次数严格为 0；
  - 所有模板自动读题与播报经懒加载 `frontend/js/action-sync.js:forwardTemplateSpeechToAgent` 转为带 `suggestedSpeech` 与 `allowSilence: true` 的 `notifyMajorEvent` 发给波波，由波波决定原样 `[say]`、改说更生动童语、或视语境不说；
  - 同步更新 `backend/app/tonglu.py` 与 `site.json` 三处 `system_prompt`（字节级一致，3247/3400 字，零预算告警）。
- **关闭通话（无 AI 助手）**：
  - 全量 23 个模板进关与切题自动通过本地 TTS 朗读当前题目；
  - `templates_src/kit.js` 修复 `Kit.say` 透传 `opts`，并在 `Kit.chrome` 顶栏统一并入大号「🔊 读题」重读按钮（`data-testid="kit-read-aloud"`）与点击波波头像重读（不新增常驻行，4–5 岁幼儿零盲区）；
  - 补充 4–5 岁幼儿核心模板语音（`block_maze` 积木点击报读积木名及运行/超限提示、`count_bond` 数完提醒选答案、`classify_lab` 播报可选分类与 AI 猜测、`pattern_strip` 与 `flash_card` 步骤提示）；
  - `frontend/js/audio.js` 与 `platform-tts.js` 补齐浏览器 `not-allowed` / `NotAllowedError` 单次手势解锁自动补播。
- **全链路毫秒级可打断双保险**：
  - 开启通话（`setVoiceCallActive(true)`）、AI 开口、`onLocalSpeechInterrupt`、用户语音转录（不再被 `demoEchoGuardUntil` 阻挡打断）、麦克风人声（不再被 `!uplinkPaused` 锁死）、切关/回首页，均毫秒级停止 `speechSynthesis` + `HTMLAudioElement` 并清空队列。
- **`stage.act read_aloud` 全链路打通**：
  - `supai-sdk-bridge.js` 与 `sdk-actions.js` 注册并支持 `stage.act` / `stage_act` / `read_aloud` 及 `stage_command(op='stage.act')`；
  - 全量 23 个模板实现 `read_aloud` + `Kit` 统一兜底与 `stage.act_result` 回执；通话态下 `local_played: false, routed_to_agent: true` 并返回题目全文给波波。
