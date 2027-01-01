# 目标 #1144 设计与根因复盘：禁止语音通话听到数字/词自动乱放东西与误点答案

## 1. 事故现场与根因（2027-01-01 09:57–10:01 UTC）
- **用户原话**（Task #3194，2027-01-01 09:58 & 10:01 UTC）：
  1. 「你跟主控说一声，这个有问题的。你是听到一个数字，你就直接往里面放，那肯定不对的。人家小朋友可能自己在念那个公式呢。」
  2. 「不是配音的问题，人家小朋友念了一个3+几=5，结果你就把那个直接放了三个那东西进去。」
  3. 「你就乱往里面放东西。」
  4. 「不是。刚才刚才已经说过了，就是那个语音，你这个，人家说一个数字，你就直接往里填到那题目里面了，这不对。」
- **引入 commit**：`00d68ffcb8241cad9564473a17eee0804094c295`（PR #10，2026-12-19 14:43:58 +0800）。
- **根因链路**：
  1. 常开通话下，父窗口 `VoiceCallClient.onTranscript`（未过滤 `is_final: false`）与 `SupaiSiteSDK.onTranscript` 将用户语音转写持续下发到舞台 iframe 的 `voice.transcript`。
  2. `templates_src/count_bond.src.html` 直接订阅 `Kit.VoiceCall.on("transcript", submitVoiceNumber)`，且 `Kit.voiceMatch.parseNumber` 对任意长句/算式（如「3+几=5」「人家小朋友念了一个3+几=5…」）硬抠第一个数字 `3`，随后在 `bond` 题型中直接清空右盘、塞入 3 颗物品并自动调用 `checkBtn.click()`（「凑好啦」），导致连续答错、反复触发 `cw >= 2` 语音报数提示（「四」「六」「七」）与 `recentOps` 连续记录「点选项:凑好啦」。
  3. 同步排查站点助手 Task #3194 完整日志：事发全程 0 次调用 `click_stage_action` / `stage_command(voice_answer)`，确证问题 100% 源自前端被动转写自动作答链路。

## 2. 全仓 28 模板盘点与三层根治方案
- **第一层（流式非终态双层拦截）**：`frontend/app.js`（`VoiceCallClient.onTranscript`）与 `templates_src/kit.js`（`Kit.VoiceCall._onParent`）双层丢弃 `isFinal === false` / `is_final === false` / `final === false` 的流式中间态碎片，覆及全部 28 个模板。
- **第二层（非语音动手互动模板移除被动 ASR 自动填答）**：
  - `count_bond`、`flash_card`（测验态）、`pattern_strip` 彻底移除被动 `Kit.VoiceCall.on("transcript")` 自动放东西、点选项、填图与自动点提交行为，改为脱敏诊断日志；保留显式 AI 助手命令 `stage.act("voice_answer", ...)` 供孩子明确请求波波代选时调用；
  - 统一更新上述三模板 `.voice-cue` 胶囊文案为紧凑「问波波」并同步更新 `reportState.hint_for_agent`；三处 `system_prompt` 补强「闲聊/念算式/数数勿代点」约束（字节级一致、3249/3400 字，零预算告警）。
- **第三层（共享数字解析器纵深防御）**：
  - `templates_src/kit.js` 新增 `Kit.voiceMatch.isFormulaOrNonAnswer`，在 `parseNumber` 中拒识含运算符（`+`/`-`/`×`/`÷`/`=`/`加`/`减`/`乘`/`除`）、疑问词（`?`/`？`/`几`/`多少`/`什么`/`怎么`/`不知道`）、多独立数字/连数串（如「一二三四五」「已有 3 颗变成 5 颗」）及剥离口语词头尾后仍非纯数字的长句；
  - 移除 `FUZZY_DIGIT` 中「是」「吧」「把」「就」「起」「气」等高频日常虚词误映射；
  - `count_bond` 的 `submitVoiceNumber` 亦在收到算式文本时拒识并打脱敏日志，在显式 `voice_answer` 放置 `bond` 物品时同步刷新等式区。

## 3. 可观测性与诊断排查指引
- 若未来再出现疑似语音误触，在浏览器控制台按 `[kids-island][voice-guard]` / `[kids-island][count_bond]` / `[kids-island][flash_card]` / `[kids-island][pattern_strip]` 检索以下脱敏事件（仅含 `source` / `roundType` / `reason` / `textLen`，不含儿童原话或凭据）：
  - `skipped_interim_stage_transcript` / `kit_dropped_interim_transcript`：流式非终态已被拦截；
  - `passive_transcript_ignored` / `passive_transcript_ignored_in_quiz`：被动语音转写已被动手模板静默忽略；
  - `voice_answer_rejected`：显式 `voice_answer` 携带算式/非数字文本被拒识。
