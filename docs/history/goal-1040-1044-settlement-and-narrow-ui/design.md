# 设计说明：目标 #1040 + #1044（启蒙岛通关字幕修正、窄屏关麦防遮挡与结算保分体验升级）

## 1. 背景与目标
- **#1040**：修复 v88 午间全链路巡检捕获的 2 项 P2 缺陷：
  1. 未保分 JS 注入局与示范局通关时，`director.py` / `ai.py` 误读理论 `stars` 而播报「拿到 N 颗星星！」，与界面不计星自相矛盾；
  2. `speak_quest` 在 `352×626` 极窄矮屏显式关麦态下，黄条 `#voice-fallback` 向下溢出压盖 `.dock` / `#hint` 10px，且上方 `#heard-bubble` 仍显示「波波实时听着呢～」自相矛盾；三期窄屏 E2E 仅检查按钮与 `.dock` 重叠，漏检非按钮块级提示元素。
- **#1044**：落实 Task 2100 实测反馈的用户原话 3 项体验升级：
  1. 结算角标、Toast、结算提示条与 `finishNote` 全面童语化，彻底移除 `JS 注入` / `JS注入` / `sid=` / `AI 画面/题目调整且未开启保分` 等工程黑话（技术 `game_session_id` 仅进日志与结构化字段）；
  2. 严格区分「只读探查」「纯样式 CSS 调整」与「非纯样式改题/代答/demo」，纯样式调整经后端 `eval_safety.py` 白名单独立复验后自动预开启保分（孩子沉默通关直接拿星，保留家长审计留痕；二次非纯样式注入或 demo 切入自动撤销）；同时优化 `site.json` 与 `tonglu.py` 提示词；
  3. 保分因冷却、重复衰减、总/AI 每日配额满、家长暂停或反水局门槛被拒时，无论是预保分通关结算还是事后调用 `/api/agent/stars/keep-score`，均返回结构化原因码与温和童语并经响应或 `stars.sync` 实时展示到结算区。

## 2. 关键技术架构与安全边界
- **后端纯样式严格分类器（`backend/app/eval_safety.py`）**：
  - `classify_eval_code` 扩展返回 `is_pure_style: bool`，严格白名单放行 `el.style.*`、`el.style.setProperty/removeProperty` 与 `document.head` 纯 `<style>` 注入；严禁事件触发、DOM 结构/文本/属性/`dataset`/`classList` 修改、游戏桥接调用、通信、存储、定时器及危险 CSS 载荷。
  - **防绕过**：前端仅上传源码 `code`，绝不信任前端自报布尔标志；后端独立复验通过后才调用 `star_policy.arm_auto_pure_style_keep_score`；若本局后续再发生非纯样式写操作或切入 `demo`，`mark_session_taint` 立即清除 `preauth_keep_score`。
- **结构化拒绝与实时同步（`backend/app/star_policy.py` + `stage.py` + `main.py`）**：
  - 新增 `format_keep_score_reject_user_message(status_code, detail)` 统一生成童语短角标与结算说明；
  - `settle_preauth_keep_score` 在被拒时写入审计流水并返回结构化拒绝对象（不再静默 `return None`）；
  - `keep_score_after_js_inject` 被拒时随 `stars.sync` 推送 `decision_status` / `rejected_reason` / `rejected_badge`，前端调用 `daily-quest-overlay.markKeepScoreRejected` 原地刷新结算卡。
- **零首屏预算回归**：将 `reportHostJsInjected` 下沉到按需懒加载模块 `frontend/js/voice-stage-bridge.js`，首屏静态外壳 gzip 体积由 148.21 KB 降至 147.94 KB（低于 148.0 KB 预警线，零告警）。
- **`speak_quest` 窄屏与状态同步（`templates_src/speak_quest.src.html`）**：
  - 竖屏启用 `.sq-stage { overflow-y: auto; justify-content: flex-start; }` 并在 `max-height: 540px` 紧凑化排版，确保 `352×626` 下默认一屏容纳且滚动兜底，与 `.dock`/`#hint` 零重叠；
  - `syncCallUi` 经 `data-status-mode` 守卫同步更新 `#heard-bubble` 文案，彻底消除关麦态矛盾。
