# 目标 #1035 设计说明：修正「魔法改题未获得星星」提示不全与纯样式修改保分引导

## 一、背景与用户原话（最高权威）
来源：小小AI启蒙岛站点助手 Task #2100 于 2026-12-30（2026-12-29T23:49Z）转达用户语音通话转写原文：
1. 「而且你这个嗯还是显示那个嗯你魔法改题完成，然后没有获得星星。这个你还是，这个提示是不是不全呀？你像这种修改，为什么你会，你不去邀，不去让用户继续能获得星星呢？」
2. 「所以相关的提示我觉得需要去修正一下。」

## 二、根因与引入 Commit 时间线
- `b0af8f8`（PR #21，目标 #714）：引入 JS 注入默认清 0 与 `keep_score_after_js_inject`，`400 session_not_js_injected` 仅返通用报错，且仅支持通关后补发（通关前调用因 `valid_questions=0` 被 `rejected_trivial` 拒绝）；
- `0dc5f34`（#961）、`a00e956`（#989）、`dc00cfd`（#987，2026-12-29T02:54+08:00）：落地 `stage-eval-action.js` 与 `波波魔法改题中 · 自由玩耍模式`，但 `stage_eval` 返回值未携带 `score_tainted` / `game_session_id` / `keep_score_hint`；
- `ec09e5a`（#992，2026-12-29T04:11+08:00）：拆分 `lesson-result.js`，未保分通关仅展示简略角标 `波波魔法改题完成啦 · 独立重玩可赢星星`，3 选 1 结算面板未解释未得星原因与纯样式保分途径，且 `stars.sync` 事后保分不会清理/翻转已有污点提示；
- 线上版本 v85（`a76734f`）于 2026-12-29T23:10:48Z 上线，问题于 2026-12-29T23:49Z 首次上报，时间线完全吻合。

## 三、关键设计决策与方案权衡
1. **严守防刷星红线，不自动豁免纯 CSS 写操作污点**：
   - 任意 CSS/DOM 写操作均可能隐藏干扰项或高亮正确答案，静态规则无法保证语义公平。因此继续保持「一切写操作 `stage_eval` 必标 `tainted_by_ai=true, js_injected=true`、默认清 0、保留必须逐字填 `JS_INJECT_ACK` + `reason>=6` 并在家长看板标红留痕」的 `#714/#987` 安全底线。
2. **治本：AI 侧强引导（返回值 + 提示词 + 工具描述）**：
   - `frontend/js/stage-eval-action.js` 及后端 `/api/agent/frontend/eval`、`/api/profiles/{pid}/frontend/eval`、`/api/profiles/{pid}/game-sessions/taint` 统一返回 `score_tainted`、`tainted_by_ai`、`game_session_id`、`keep_score_available`、`keep_score_tool` 与醒目 `keep_score_hint`；
   - `lesson.completed` 事件在未保分 JS 注入通关时同步附带 `game_session_id` 与 `keep_score_hint` 做二次提醒；
   - 同步更新 `site.json`（`agent` / `site_agent`）与 `backend/app/tonglu.py` 三处一致的系统提示词（3132 字 ≤ 3250 零告警预算）与 `keep_score_after_js_inject` 工具描述/`input_schema`（补充 `game_session_id` / `difficulty_tier` 等字段）。
3. **后端双时机保分闭环与清晰错误提示**：
   - **通关前预开启保分资格（`keep_score_armed`）**：当会话处于 `active` 且尚未通关时，助手做完纯样式/排版调整后即可立即调用 `keep_score_after_js_inject`（仍强校验 `JS_INJECT_ACK`、`reason>=6`、非 `demo`、家长未暂停），后端暂不发星而是写入 `evidence_json.preauth_keep_score` 并推送 `stage.demo_mode(keep_score_armed=true)`；若中途发生二次写操作注入立即自动撤销预授权（防先保后作弊）；孩子独立通关时自动按成绩、冷却、重复衰减与双池限额结算并写入标红审计流水（`decision_status="awarded_js_keep_score"`）；
   - **通关后补保与切关报错清晰化**：切关后若未传 `game_session_id` 调用 `keep_score_after_js_inject`，仍返回 `400 session_not_js_injected` 并在 `detail` 中写清当前会话干净的原因、正确调用时机，且当存在最近一局已完成未保分的被注入会话时附带 `recent_js_injected_session` 指针供显式传 `game_session_id` 合规补保。
4. **前端界面与结算文案补全**：
   - 游玩中未保分角标明确提示 `波波魔法改题中 · 暂未开启保分（纯调画面可让波波保留星星）`；
   - 未保分通关时角标、Toast 与 3 选 1 结算面板（`[data-testid="post-clear-star-notice"]`）完整解释因 AI 画面/题目调整且未开启保分暂未计星，并引导可让波波保留星星或点「轮到我来试试！」独立赢星；
   - 预保分通关或事后 `stars.sync` 保分入账后，即时切换为绿色正向状态（`.keep-scored` / `.pc-star-notice.ok`），不残留任何「魔法改题」「未获得星星」误导文案；新增样式与翻转逻辑主要放进按需懒加载模块，首屏外壳稳定 ≤ 148.0 KB 零预算告警。
