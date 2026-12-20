# 目标 #745 设计说明：「活画魔法剧场」视觉步骤引导、语音通话防回声治本协调器与 `speak_quest` 单通道上行门控修复

## 1. 背景与全部 9 条用户原话（2026-12-20 UTC）
1. （11:12:48）“我没懂这关在干什么呀？为什么我怎么知道要按顺序拖到四个框里面呢？”
2. （11:13:54）“发给他吧。”
3. （11:14:24）“我觉得好像是那个语音声音，你把它禁用了。 就他们完全听不到那个声音，我点那个再播一遍，他也没有声音。”
4. （11:14:31）“就是这个语音变字，我完全听不到任何声音。”
5. （11:16:37）“自动播报关了，完全关了好像也很奇怪呀。”
6. （11:16:59）“没有更好的办法了吗？这个自动播报要么开要么关。嗯，那个你开的时候呢有回声。 关了的话，那觉得是嗯 这很重要的提示都没有了。 这不行啊。”
7. （11:17:16）“得设计一些好的办法。 方法”
8. （11:18:03）“而且我之前说过，就这类的那个，这类的念出一些什么东西的，这个时候。 只有出错了的时候 才会送，才应该送给 agent 对不对？ 你现在 全都送给 a 金了，明明我说的是对的，他也一直在给给 a 金的。 我觉得这就很不合理。”
9. （11:18:10）“这之前不是讲过这个处理方法吗？怎么现在还没修好呀？”

> **与旧目标 #707 的显式冲突说明**：#707 曾采用“语音通话期间一刀切全关常规自动播报”的权宜方案；用户最新原话 5-7 明确否定“全开有回声 / 全关丢重要提示”的二选一，要求设计治本方案。本次以最新原话为准，全面升级为“去除定时催促噪声 + 核心教学与点按发音全放行 + 与 AI 语音通话错峰 + 播报期间上行麦门控防回声”。

## 2. 根因定位与引入 Commit 时间线
- `114975e`（PR #14，`2026-12-19T11:20:07Z`）引入通话静音常规 TTS；
- `fd1a8bf`（PR #16，`2026-12-19T11:57:23Z`）仅放行 `speak_quest`「听波波示范」顶层播报；
- `5f8fe40`（PR #26，`2026-12-20T03:52:23Z`）新增 `hanzi_magic` 与 `w01-literacy-magic`：
  1. `generator/build_course.py:234` 将全部 12 周 64 字硬编码为 `"spell_cue": "施展魔法唤醒宝贝"`；`w01-literacy-magic` 前 4 字为「日、月、山、水」，未命中仅匹配「日水火木」的专用山谷场景，落入通用绘本世界，渲染出 4 个全一样的 `?` 空框，无图画剪影与步骤指引；
  2. `hanzi_magic.src.html`（及 `flash_card.src.html`）所有「再播一遍 / 听读音」及盲听出题均未走顶层示范通道，在通话静音期（及沙箱 iframe 内）彻底无声；
- `52cff95`（PR #24，`2026-12-20T03:56:46Z`）将 `SpeakVoiceRouter` 改为异步懒加载，与原有 `SpeakVoiceRouter._lastAppliedPaused` 假锁死（回退 `voiceCallClient` 返回 `ok: true` 后跳过真实 `supaiSdk.setUplinkPaused(true)`）、`sw.js` `stale-while-revalidate` 缓存旧版 JS 叠加，导致 `speak-word-05` 单通道分流失效。

## 3. 核心方案
1. **课程内容与校验门禁（`generator/build_course.py` + `generator/validator.py` + `courses/`）**：
   - 为全 64 字编写唯一、童趣、零泄字的 `HANZI_SPELL_CUES`，重建 `courses/age-4-5/course-pack.json`，顺手修复体验包 `hanzi-theater-nature` / `hanzi-theater-garden` 中两处含目标字的 `spell_cue`；
   - `validator.py` 新增 `hanzi_magic theater` 门禁：拒绝重复 `spell_cue`、拒绝占位词堆积、拒绝 `spell_cue` 泄出目标字。
2. **`hanzi_magic` 视觉步骤引导重构（`templates_src/hanzi_magic.src.html`）**：
   - 阶段①活画教学：顶部步骤引导卡 `learn-guide` + 大图画脉冲边框与步骤角标（`点我变魔法 ①/2` / `再点变汉字 ②/2`）；
   - 阶段②用字施魔法：顶部任务引导卡 `world-guide` +「听提示」按钮；通用绘本世界机关框内置经 `Kit.cleanSvg` 净化的低饱和度图画剪影线索 + 序号角标 ①②③④ + 当前活跃目标框脉冲光环与 `▼ 放这里` 指向标签（零位移避免抖动）；首次操作提供手势引导条，支持顺滑拖拽与点击双操作；
   - 阶段③语音辨字闯关：脉冲大喇叭球「点我再播一遍」+ 零泄字操作指引 + 严守父子双层零泄题红线；
   - 造字工坊与手电筒同步增加步骤引导条与主动「听提示」按钮。
3. **三层协同防回声播报架构 + 统一 `UplinkGate`（`frontend/js/supai-sdk-bridge.js`、`audio.js`、`bridge.js`、`speak-voice-router.js`、`app.js`、`backend/app/director.py`、`templates_src/kit.js`、`flash_card.src.html`、`sw.js`）**：
   - **去定时催促噪声**：`bridge.js` 停用 20s/30s 自动循环 `idleTimer`；`director.py` 对 `stage.idle` 标注 `category: "idle_nag", silent: true`，`SubtitleTrack` 永久静默（0 发声，仅文字与视觉高亮）；
   - **常驻轻量 `UplinkGate`**：以多原因引用计数统一管理 `"speak_quest"` 与 `"web_tts"`；进入 `speak_quest` 同步立即 `acquire("speak_quest")`（0ms 空窗），每次 `sdk.init()` / `onVoiceState` 均对照真实 `sdk.isUplinkPaused()` 校准补齐，彻底根除 `_lastAppliedPaused` 假锁死；
   - **AI 错峰 + 播报期上行麦门控 + 盲听保护**：`Kit.speak` 新增 `essentialPrompt` / `keepSubtitle`，与 `userInitiated` 统一委托顶层父窗口播报；AI 说话时非手势核心读题进入单槽错峰队列，AI 说完延迟 250ms 自动开播；出声前 `UplinkGate.acquire("web_tts")` 调 `site-sdk.js` `setUplinkPaused(true)`（无则回退 `setMuted(true)`），播完延迟 350ms 释放；盲听期 `keepSubtitle: true` 不覆写底部安全字幕；
   - **`sw.js` 升级至 `v13`**：对 `/app.js` 与 `/js/*.js` 改用 network-first（离线回退缓存），防止部署后旧 JS 滞留；同步修复 `app.js:2235` `navigateToLesson` 未定义变量 `targetPack`。

## 4. 诊断日志与“再出现时怎么查”
- 控制台过滤 `[kids-island][uplink-gate]`、`[kids-island][voice-demo]`、`[kids-island][voice-route]`；
- 查看 `window.__kidsIsland.getState()` 中的 `uplinkGate`（`paused / sdkApplied / sdkActuallyPaused / method / reasons / reconcileFixes`）、`subtitle`（`demoCalls / essentialCalls / deferredCalls / suppressedCalls`）与 `voiceRoute`（`active / asrActive / asrError / localMatchedCount / forwardedToAiCount`）；
- 若在真实浏览器上发现 `speak_quest` 仍无本地识别响应，检查 `voiceRoute.asrError`（如大陆 Chrome 无代理时 Web Speech API 可能报 `network`）。

## 5. 平台侧 `site-sdk.js` 核查备注（供主控评估）
- 实拉线上 `https://kids-island.tonglu.ai/_supai/sdk.js`（1524 行）确认 `setUplinkPaused(paused)`（L1438）与 `voiceWs.send` 拦截（L1081）均已在线运行；
- 客观局限记录：① `setUplinkPaused(true)` 未向服务端发控制帧刷新切关瞬间的在途音频缓冲；② 未像 `setMuted(true)` 那样停用 `MediaStream` 音轨，部分 Safari/iOS 上 AudioWorklet 与 `webkitSpeechRecognition` 可能争用麦克风。本次不越权改动 `acmol/supai`，交主控评估是否单开平台侧优化目标。
