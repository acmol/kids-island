# 目标 #1094 设计与根因复盘：拼音标准普通话本地直放与连麦态用户主动点播直出声

## 1. 引入 Commit 与事故时间线（#662）
- **引入主 commit**：`9cbf98173b5e1971b15737ddaf45a86477d8dd5e`（PR #124，目标 #1064），合入时间 `2026-12-30T20:15:00Z`，首次部署到 `https://kids-island.tonglu.ai` 为 **v103 (`2026-12-30T20:22:23Z`)**。
- **叠加激活 commit**：`de17a5b64a756452c4c8cf75fc29b228c7d15d14`（PR #135，修复 `reportEvent` 非 ASCII `dedupeKey` 400），合入时间 `2026-12-31T01:17:54Z`，部署为 **v110 (`2026-12-31T01:25:45Z`)**，事发前运行版本 **v112 (`2026-12-31T04:08:05Z`)**。
- **现场首次发生时间**：`2026-12-31T04:18:52Z–04:20:45Z`（启蒙岛站点助手 Task #3194 语音通话），紧接 v112 部署后 10 分钟内复现。

## 2. 根因拆解
1. **拼音裸拉丁字母直通 AI TTS**：`courses/pinyin/course-pack.json` 全部 126 条 `speak` 均含裸拉丁字母（如 `a，张大嘴巴 a a a，阿姨的 ā`），且 `9cbf981` 将连麦态全部 `stage.demo_speak` 转发给 AI `[say]`，通用 TTS 把 `a` 念成英文字母 A `/eɪ/`。
2. **连麦态一刀切拦截用户主动点播**：
   - `frontend/app.js:handleUserDemoSpeak` 在 `isVoiceCallSuppressing()` 下未区分自动播报与 `userInitiated === true`，导致点击「听发音」「听示范」「读题」页面完全静音；
   - `frontend/js/action-sync.js` 正则 `btn-.*hear` 过宽，把 `pinyin_magic` 的 `btn-hear`（听示范/听读音）误判为 `user_help_hint`（`wakeAgent: true`）持续唤醒 AI；
   - 23/24 个模板的 `act("read_aloud")` 丢弃了 `payload.userInitiated`，导致顶栏「🔊 读题」和波波头像点击失去 `userInitiated: true`；
   - `pinyin_magic` 的 `act("read_aloud")` 存在 `quizOrder`（应为 `quizList`）与 `cfg.wordRounds`（应为 `cfg.bridgeRounds`）两处未定义缺陷；
   - 大量静默截留的按钮点击持续推送 `template_read_aloud` 与 `user_help_hint` 给正在调用工具的 AI，造成前端无声反馈叠加 AI 事件排队迟滞（体感卡死）。

## 3. 核心修复方案
1. **拼音标准普通话呼读映射与课程包全量清洗**：
   - `backend/app/pinyin_rules.py` 新增权威 `PINYIN_MANDARIN_SPEECH_MAP`、`pinyin_to_mandarin_speech()`、`has_bare_latin_pinyin()` 并在 `validate_pinyin_pack_coverage()` 加入 `speech_clean` 硬守卫；
   - `tools/build_pinyin_pack.py` 将全部 18 课 126 条 `speak` 规范化为纯中文普通话呼读音（零裸拉丁字母），保留四线三格视觉符号不变；
   - `templates_src/pinyin_magic.src.html` 内置运行时 `toMandarinPinyinSpeech()` 与 `speakPinyin(..., { localDirect: true })`，彻底屏蔽裸字母并禁止转发 AI，同时修复 `quizOrder`/`wordRounds` 与 `card_learn` 的 `Kit.setReadAloud`。
2. **连麦态精准分流（方案 A+）**：
   - `templates_src/kit.js` 透传 `localDirect` / `audioUrl`，并在 `StageBridge.onAct("read_aloud", { userInitiated: true })` 中维护 `_actUserInitiatedDepth`，一次性覆盖全部 24 个互动模板的「🔊 读题」与波波头像点击；
   - `frontend/app.js:handleUserDemoSpeak` 在 `inCall` 下仅对 `!userInitiated && !localDirect`（非拼音自动进关读题）走方案 A 转波波；所有 `userInitiated || localDirect` 立即走本地 `AudioArbiter` 直放（不推 `template_read_aloud`、保留 `#950` 底部字幕独占、`#702` 盲听零泄题、`#821` 零叠音与毫秒打断、输出 `[kids-island][audio-route] local_direct_in_call` 诊断日志）；
   - `frontend/js/action-sync.js` 收窄 `HELP_HINT_BTN_RE` 并对 `pinyin_magic` 免发 `user_help_hint`；
   - 同步更新 `backend/app/tonglu.py` 与 `site.json` 三处 `system_prompt`（字节一致，3256/3400 字）。
