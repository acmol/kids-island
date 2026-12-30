# 目标 #1052 设计与根因说明：冷启动弹层穿模（F1）、speak_quest 关麦重复写反（F4）与底部状态条/保分角标冲突遮挡（F7）

## 1. 背景与来源
源自目标 #1048（启蒙岛 2026-12-30 午后 v92 真用户视角活体巡检）实测发现的三项前端体验与状态一致性缺陷（F1 P1、F4 P2、F7 P2），依据属主对启蒙岛的长期自治与直接上线授权立项推进。

## 2. 引入提交与根因
1. **F1（`ec09e5a`，PR #90，2026-12-29）**：拆分 `frontend/js/overlay-styles.js` 守住 160KB 首屏预算时，`frontend/app.js` 的 `showLayer(id)` 与 `toggleDiagPanel()` 采用 fire-and-forget `import("./js/overlay-styles.js").catch(() => {})` 未等待样式注入即取消 `hidden`，且 `openDailyQuestChest()` 未加载 `overlay-styles.js`，导致冷启动首点「换装」等弹层穿模、关闭钮缩成 `16×20px`。
2. **F4（`4955a28`，PR #111，2026-12-30；旧文案追溯至 `17e1304`）**：`templates_src/speak_quest.src.html` 的 `syncCallUi()` 在关麦/禁麦态同时可见 `#heard-bubble` 与 `#voice-fallback` 两段重复提示，且 `#voice-fallback` DOM 位于 `.sq-aux` 辅助按钮下方却提示“使用下方辅助按钮”，方位写反。
3. **F7（`d818aef` / `b0af8f8b` / `ab49ef05` / `4955a28`）**：
   - `.subtitle-meta` 内 `#audio-status`（「准备就绪」/「当前没联网」）与 `#assistant-status-pill`（「正在叫醒小助手…」/「自动语音播报」/「当前没联网」）并排无收敛，唤醒/关麦/断连/离线态冲突或重复；
   - 后端 `/api/agent/frontend/eval` 下发 `stage.eval` 后紧跟 `stage.demo_mode(keep_score_armed=true)`，前端 `dispatchStageEvalCommand` 异步执行晚于同步 `stage.demo_mode`，直接覆写角标为红框未保分文案；
   - `#stage-taint-badge` 原为左下角 `position: absolute` 并由 `syncTaintBadgeOffset` 在结算面板弹起时上推至舞台中部，遮挡波波头像与结算大字。

## 3. 核心改动与自主决策留痕
1. **F1 零穿模与首屏预算守恒**：
   - `frontend/app.js` 引入单飞缓存 `ensureOverlayStylesLoaded()` 与单调令牌 `_layerOpenSeq` / `_diagToggleSeq`：热启动同步显示零延迟，冷启动首点先 `await ensureOverlayStylesLoaded()` 注入 `#kids-overlay-css` 后再取消 `hidden`，且关闭/返回首页递增令牌取消慢网挂起打开；
   - `ensureSecondaryPanels()`、`ensureLessonDrawer()`、`openDailyQuestChest()` 并行 `Promise.all([import(...), ensureOverlayStylesLoaded()])`；
   - `frontend/js/eyecare-rest.js` 自包含 `@keyframes restFadeIn`，`frontend/js/overlay-styles.js` 为 `.round-close` 增补 `min-width: 48px; min-height: 48px;`；
   - 将非首屏样式（`.lesson-search-*`、`.flying-star`、弹层/护眼响应式规则）与每日任务按需动作（`rerollDailyQuestSlotAction`、`openDailyQuestChestAction`）归位至对应懒加载模块，使首屏静态外壳 gzip 稳守 `147.79 KB / 154 KB`（低于 `148 KB` 预警线、零告警）。
2. **F4 单条清晰提示与方位一致**：
   - `templates_src/speak_quest.src.html` 将 `#voice-fallback` 调整至 `.sq-aux` 辅助按钮正上方（`say` 与 `energy` 题型统一）；
   - 关麦/禁麦且无答题结果时收敛隐藏 `#heard-bubble`（仍写入非冲突关麦文本满足 E16 守卫），屏幕仅保留单条清晰童语提示「语音已关闭，点麦克风重新打开，或点下方按钮继续玩～」，切回开麦或产生答题结果时恢复展示 `#heard-bubble`。
3. **F7 状态条收敛与角标零遮挡**：
   - `frontend/js/audio.js` 增加 `onStatusChange` 回调，`frontend/app.js` `syncSubtitleMetaVisibility()` 自动隐藏闲置/重复/过期的 `#audio-status` 与无意义静态灰音量条，主动播报/视频静音/实时说话态保持正常显示；
   - `backend/app/stage.py` 与 `backend/app/main.py` 在 `stage.eval` 命令透传 `keep_score_armed`/`auto_pure_style`，`frontend/js/voice-stage-bridge.js` `dispatchStageEvalCommand` 尊重已预保分态绝不覆写红框，`frontend/js/stage-eval-action.js` 对纯样式预判避免先闪红框；
   - `frontend/index.html` 将 `#stage-taint-badge` 移至 `.stage-top` 与 `#stage-view` 之间的非覆盖流式槽位（平时 `hidden` 0px 占用），`frontend/styles.css` 采用柔和浅绿 `keep-scored` 样式，`frontend/js/daily-quest-overlay.js` 移除上推角标逻辑并将可见角标底边纳入 `positionAboveRail` 的 `topLimit`，从几何布局根治遮挡波波头像、结算大字与结算面板。
