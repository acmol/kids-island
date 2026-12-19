# 目标 #720：启蒙岛急修、下线旧版/能量关与契约轮询治理

## 1. 背景与用户原话
2026-12-19 10:15–11:26 UTC 线上实测及 #712 四维巡检暴露出 9 项高优体验与契约问题：
1. **P0 连错 3 次自动强切关卡**：属主在 `maze-stage-6` 触发 `consecutive_wrong=3` 后 1 秒，程序自动下发 `stage.show(kind="html")`（`remix-dino-3`）强行切走当前关卡，属主明确痛批“用户未主动要求切走就是嘲讽用户，极其反感”。
2. **P0 旧版「汉字找朋友」未下线**：`island-hanzi` / `island-hanzi-2`（题面直接露出汉字再让选字）仍在选课列表，属主追问为何未删除。
3. **P0 全部魔法能量/吹气/大声喊声控能量关无法游玩**：`speak-energy-01~05` 及 `speak-mix-02/03/05` 强依赖吹气或音量能量条，多设备无响应，属主明确要求全站彻底清零所有魔法能量/吹气/大声喊关卡与回合，仅保留普通开口读字词闯关（`speak-word-*`、`speak-mix-01/04`）。
4. **P0 `stage.show(kind="html")` 疑似触发语音断连排查**：核查前端在切换 `kind="html"` 舞台时是否触发整页刷新、卸载宿主容器或断开 `SupaiSiteSDK` 语音连接。
5. **P0 `open_lesson` 切关错记账**：11:11:35 经 `open_lesson(speak-word-03)` 切关后，前端 `app.lesson_id` 与 `lesson_title` 仍停留在 `speak-word-02`，致后续 `stage_wrong` 和 `lesson_result` 全部错记账。
6. **P1 #712 N-03 `add_level` 契约缺陷**：`frontend/app.js` 漏传 `lesson_id`、错写 `open_now` 替代 `navigate_now`、默认 `domain="logic"` 致 422。
7. **P1 #712 N-04 `navigate_stage` 静默回退**：`backend/app/main.py` 丢弃 `kind`/`template`/`query` 参数，未知模板静默回退 `companion/default`。
8. **P1 #712 N-10 字幕 `[say]` 泄漏**：字幕与状态出口未防御性剥离 `[say]` / `【say】` 前缀。
9. **P1 #712 N-08 600ms 轮询风暴**：SSE 连通下仍每 600ms 轮询 `/stage/events`（53 分钟 1,238 次请求）且状态上报无去重。

## 2. 核心设计决策与实现
- **严禁自动强切关卡**：移除 `backend/app/director.py` 中 `wrong_n >= 3` 调用 `build_remix_commands()` 强切 `stage.show` 的逻辑，改为温和的局部 `subtitle.speak` + `stage.act("show_hint")`；同步在 `site.json` 助手系统提示词写入禁令。
- **彻底下线旧课并保护 `/data/kids.db`**：
  - 从 `courses/island/course-pack.json` 删除 `island-hanzi` / `island-hanzi-2`，从 `courses/island/weeks/speak_quest.json` 删除 W32 整组 `speak-energy-01~05` 及 W33 含 `energy` 回合的 `speak-mix-02/03/05`；并将 `templates_src/speak_quest.src.html` 的 `DEFAULT_ROUNDS` 替换为纯 `say` 回合。
  - `backend/app/courses.py` 新增 `is_retired_lesson_spec()`；`backend/app/main.py` 启动时仅清理 `dynamic_lessons` 中已下线的旧课，绝不删除 `profiles`/`results`/`wrong_items`/`known_hanzi`，完整保留用户既有星星和统计；同时禁止动态创建已下线类型关卡（返回 422）。
- **彻底解决跨关错记账**：
  - `backend/app/stage.py` `StageShow` 新增可选元信息 `lesson_id`/`lesson_title`/`domain`/`pack_id`，`lesson_command()` 自动填充；
  - `frontend/app.js` 修正 `state.lessonMap` 拼写错误为 `state.lessonsById`，且在 `applyCommand("stage.show")` 和 `syncLessonMetaFromResponse()` 中保证任意切关途径均同步刷新 `state.currentLesson`，无 `lesson_id` 时绝不沿用上一关。
- **动作契约与路由修复**：
  - `add_level`：前端透传 `lesson_id`（缺省自动生成合法 ID）、`navigate_now`（兼容 `open_now`）、`domain`（默认 `math`，兼容 `logic`）、`pack_id`/`week`/`subtitle`/`hanzi`；后端 `DynamicLessonCreate` 双向兼容 `open_now`。
  - `navigate_stage`：后端 `AgentNavigateBody` 完整支持 `lesson_id`/`kind`/`template`/`query`/`args`/`scene`/`subtitle`（兼容 `speak`），未知模板返回 422 及 `available_templates`，未知 query 返回 404，绝不静默回退 `companion/default`；前端结构化透传后端错误详情。
- **字幕 `[say]` 防御清洗**：`frontend/js/audio.js` 导出 `stripSayPrefix()`，覆盖 `SubtitleTrack.speak`、`speakUserDemo`、`onAgentSay`、`onTranscript`、`toast` 与前后端状态快照。
- **轮询收敛与去重**：`connectSSE()` 在 `onopen` 时停止短轮询（SSE 连通期间 0 次短轮询）；仅在 `onerror` / 未连通且页面可见时以 3s → 4s → 5s 退避轮询，后台隐藏自动暂停；`scheduleStateReport`（30s 窗）和 `StateBridgeClient.syncNow`（60s 窗）增加 JSON 签名去重。
- **`stage.show(kind="html")` 语音断连排查结论**：全仓前端审计与 Playwright 实证确认启蒙岛侧执行 `stage.show(kind="html")` 仅局部替换 `#stage-view` 为隔离 `iframe[sandbox="allow-scripts"]`，无整页 reload、无卸载宿主容器/SDK、无调用 `stopVoice`/`disconnect`。收敛 600ms 轮询与重复状态同步可同步缓解 1 Mbps 带宽拥塞，并新增回归 E2E 固化保护。
