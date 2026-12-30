# 目标 #1061 设计说明：切关字幕轨清零(F3)与英/拼/科竖屏触控及屏占比优化(F5)

## 1. 背景与来源
源自目标 `#1059`（2026-12-30 晚间 v98 活体巡检报告第四、五节）发现的两项实玩体验短板：
- **P1-F3**：从编程迷宫（`island-tpl-maze`）切入古诗《咏鹅》（`pg-g1-poem-01`）等缺少顶层 `subtitle` 字段的关卡时，底栏独立语音字幕轨 `#subtitle-text` 仍残留上一关文案「拼一拼积木，让小机器人走到旗子那里！」；返回首页大厅后后端 `stage/state` 仍残留旧关字幕。
- **P2-F5**：在 `390×844` 与 `352×626` 竖屏下，`english_phonics_lab`、`pinyin_magic`、`science_lab` 核心互动按钮高度被压至 21–36px（低于 4–6 岁儿童 ≥44–48px 触控标准），同时英语/拼音在 `390×844` 下方空出 31%–36% 留白。

## 2. 方案设计
### 2.1 P1-F3 切关字幕清零与前后端双层防残留
1. **后端 `StageHub.publish`（`backend/app/stage.py`）**：
   - 当发布非 `sleepy` 的 `stage.show` 时，立即清除对应客户端的旧字幕缓存（`ch.subtitle_by_client.pop(target_client_id, None)`）并推进事件水位 `ch.subtitle_by_client_eid[target_client_id] = self._seq`（全局切关同步清 `ch.subtitle = None; ch.subtitle_eid = self._seq`），既杜绝旧关字幕残留，又防止更早的无定向字幕经 `allow_untargeted_subtitle=True` 回流。
2. **后端 `/api/stage/navigate`（`backend/app/main.py`）**：
   - 对 40 节省略顶层 `subtitle` 但已在 `args.intro` 提供引导语的课程（含 `poetry_garden` 20 节、`sentence_builder` 20 节）自动回退读取 `args.intro` 产出 `subtitle.speak` 并写入 `lesson_meta["subtitle"]`。
3. **前端统一生命周期重置（`frontend/app.js`）**：
   - 严格遵守 `V13`（字幕 DOM 仅经 `SubtitleTrack` 受控方法写入）与 `V14`（`agentSayOnly` 通话态严禁机器字幕覆盖）契约：
   - 新增 `resolveStageGuideSubtitle(cmd, meta)` 与 `resetSubtitleForStage(cmd, meta, reason)`，在 `navigateToLesson()`、`applyCommand(stage.show)` 与 `showWelcomeCompanion()` 统一停止上一关本地朗读并调用 `state.subtitle.clearSubtitle()`，非语音通话态同步静默写入当前关引导文案；
   - 引入 `state.lastSubtitleEventId` 竞态保护：当服务端 SSE 推送的本关新 `subtitle.speak`（如 `eventId=8`）早于 `/api/stage/navigate` HTTP 响应携带的 `stage.show`（`eventId=7`）抵达时，避免 `stage.show` 反向覆盖新关字幕。

### 2.2 P2-F5 英/拼/科三模板双层竖屏触控与屏占比优化
- **`templates_src/english_phonics_lab.src.html` & `templates_src/pinyin_magic.src.html`**：
  - 将顶部朗读钮（`.ep-spk-btn` / `.pm-spk-btn`）、操作钮（`.ls-acts .btn` / `.cl-acts .btn`）、词/字母胶囊（`.ls-chip` / `.cl-chip`）及拼读积木（`.tr-tile` / `.bf-tile`）统一提升至 ≥44–48px 儿童友好触控高度；
  - 将 `@media (max-width:480px)` 与 `@media (max-width:480px) and (max-height:680px)` 分层：`390×844` 充裕竖屏采用自然卡片/插画尺寸与 `justify-content: space-between` 合理铺满画布，压缩下方 31%–36% 留白；`352×626` 矮屏紧凑化非按钮间距与装饰元素，同时锁定全部核心互动按钮仍 ≥44px 且保留 `overflow-y:auto` 兜底（严格符合 `E15`）。
- **`templates_src/science_lab.src.html`**：
  - `.lbtn` 统一升级为 `display:inline-flex; align-items:center; justify-content:center; min-height:44px`，保留非 `phys-mode` 窄屏 `.lab-bar`/`.lab-actions` 的 `flex-wrap:wrap` 保护（严格符合 `E10`），在 `max-width:440px and max-height:680px` 放宽 `.lab-canvas-wrap` `min-height:160px` 确保 100dvh 零溢出、零遮挡 `.dock`。

## 3. 边界声明
- 未改动字体切片/Service Worker/轮询防重入（属 `#1060`）。
- 未改动多孩档案切换/删除、家长看板刷新按钮及无麦 Toast 定位（属 `#1062`）。
