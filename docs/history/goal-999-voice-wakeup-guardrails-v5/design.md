# 目标 #999：小小AI启蒙岛语音通话与唤醒链路五期深度反思与防复发护栏设计

## 1. 触发背景与复盘范围
- **触发来源**：平台 `master_check_plan` 重复故障告警（`repeated_fault_alerts`）——项目「小小AI启蒙岛」`voice_site_wakeup` 域近 14 天累计 **9 次故障**，在完成四期反思与护栏（`#878` / `#944` / `#949` / `#953`，规则 `V1~V17`）后，近两日再发 **#987**（纯语音代点交互桥缺失与只读 eval 误判 AI 注入不计分）与 **#989**（`frontend_eval` 在游戏结算后回执超时 `ack:false,timed_out:true` 导致语音卡顿）。
- **上线背景与并行落地风险**：正式永久站 `https://kids-island.tonglu.ai/`（`site_id: c6a10e8f-ff03-465b-94ca-3adf9a3e682a`）已密集上线 **v75**（对应 `master@ab49ef05`），连续合入 6 个跨模块大 PR：`#986`（护眼冷启动 `sleepy` 修复）、`#987`（通用交互桥与只读零污点）、`#988`（通关三关推荐与首页推荐修复）、`#989`（摘除重叠 `frontend_eval` 与活跃 tab 路由加固）、`#992`（默认开启语音通话与进站唤醒保护）、`#993`（日常用户操作静默同步）。

## 2. 五期反思对照表：为何四期护栏（`V1~V17`）未能提前拦住 `#987 / #989` 与并行叠加盲区？

| 维度 / 故障 | 真实引入 Commit 与链路 | 旧护栏（`#878/#944/#949/#953`）为何没拦住 | 五期防复发护栏与顺手封堵 |
|---|---|---|---|
| **#989 结算后 `frontend_eval` 回执超时**（`ack:false, timed_out:true`） | `0dc5f34`（#961）在已有平台直连 `stage_eval` 后仍于 `site.json` 暴露慢速后端队列 `frontend_eval`（2s 等待）；叠加 `1dcefa89`（#712）SSE 降级退避 3–5s 与 `00d68ff`（#698）30 分钟旧 tab 劫持 | `V1~V17` 仅守音频 WS/唤醒/字幕，未约束 `site.json` API 通道重复暴露，也未守 `FrontendBridgeHub` 活跃优先仲裁与切关快退；**本次审计还新检出 `stage.js:157` `_cleanup()` 静默丢弃 `_pendingEvals` 导致切关悬空硬等 3–5s 超时** | **`V18`**：锁死 `site.json` 禁回流 `frontend_eval/get_frontend_eval`、后端 `CLIENT_ALIVE_SEC`/`asyncio.Event`/离线快退诊断，并顺手修复 `StageManager._cleanup()` 经 `onEvalCancelled` 实现 0ms 快退 |
| **#987 / #988 只读 eval & 代点与污点计分/三关推荐耦合误伤** | `0a61982`（#962）把 `not js_injected` 误绑进通关 `next_choices`；`b0af8f8`（#714）模板切关未清 `gameSession` 致旧关污点跨关连坐；纯探查 eval 缺少分类器被一刀切标脏 | `V1~V17` 无任何规则守卫只读/写操作分类器、跨关 `gameSession` 污点隔离与 `next_choices` 解耦；**本次审计还新检出 `stage-eval-action.js:65-72` 捕获运行时 `ev.dom_mutated` 时漏掉向后端 `/game-sessions/taint` 同步落库** | **`V19`**：锁死前后端双层只读分类器、运行时 `ev.dom_mutated` 必同步后端 `/game-sessions/taint`（本次顺手修复）、`next_choices` 与 `js_injected` 解耦、跨关 `stale_session_ignored` 及免审批 `click_stage_action` |
| **#992 / #993 / #972 默认开麦 + 进站唤醒 + 本地提示 + 静默同步 + 主动关麦四态叠加** | 四个跨期 PR 叠加作用于 `app.js` / `supai-sdk-bridge.js` / `voice-call-client.js` / `action-sync.js` / `sdk-context.js` 同一状态机 | 各 PR 单点 E2E 仅测各自局部路径，缺乏把“默认开麦自愈 + 慢唤醒禁用与本地提示 + 静默同步不强触发说话 + 主动关麦零外发”四态串在同一条链路上的联合契约 | **`V20` + 联合 E2E**：静态锁死双默认开关、`/voice-pref` 自愈、`awaiting_gesture`、`taskWaking` 保护、`interruptLocalSpeech`、静默同步 `notifyAgent:false`/`force_speech:false`、家长 `parent_private` 脱敏与关麦 `_canOutboundToAgent()`，并落地四态联合 E2E |
| **并行冲突与资源预算临界逼近**（`site.json` / `app.js` / 160 KB 外壳） | 6 个并行 PR 集中修改 `app.js`（已达 154.7 KB raw / 39.8 KB wire）、`site.json` 与 `main.py`；实测 `system_prompt` **3966/4000 字（99.15%）**、`api` **20/20（100%）**、`hint` **441/500 字（88.2%）** | `V9` 仅监控 5 个早期懒加载文件，漏掉了新拆出的 `voice-stage-bridge.js`（30.2 KB）、`lesson-result.js`（13.1 KB）、`action-sync.js`、`eyecare-rest.js`、`stage-eval-action.js` 等 10 个懒加载模块；且缺少针对 `site.json` 字数与 API 数的统一预算预警 | **`V21` + 强化 `V9`**：将全部 15 个按需懒加载模块纳入禁止首屏静态 import 清单，建立 4 项硬红线（4000 字 / 500 字 / 20 API / 154 KB）+ 预警线（3850 / 460 / 18 / 148 KB）结构化体检输出 |
| **CI 与跨仓知识沉淀防断层** | 新增护栏若未接入 CI 或未更新跨仓规范，容易在后续重构中静默失效 | 需确保五期规则与前四期一样在每次 PR 的 `backend-tests.yml` 强制执行 | **`V22`**：锁定五期复盘/验收文档、跨仓规范第十一章与 `.github/workflows/backend-tests.yml` 强制门禁接线 |

## 3. 本次顺手封堵的 3 处新发现边缘漏洞
1. **运行时 `dom_mutated` 后端会话污点同步封堵（`frontend/js/stage-eval-action.js`）**：
   - 当 `stage_eval` 静态只读放行、但沙箱运行时 `MutationObserver` 捕获绕过 DOM 变更（`ev.dom_mutated === true`）时，同步向后端 `POST /api/profiles/${state.profile.id}/game-sessions/taint`（`detail: "stage.eval:readonly_dom_mutated"`）补标污点，消除前后端防作弊态失同步窗口。
2. **切关/回首页时 `_pendingEvals` 0ms 快退（`frontend/js/stage.js` + `frontend/app.js` + `frontend/js/stage-eval-action.js`）**：
   - `StageManager._cleanup()` 清空 `_pendingEvals` 前逐条回调 `onEvalCancelled(requestId, "stage_changed_before_eval")`；`app.js` 立即唤醒 `pendingEvalWaiters`；`stage-eval-action.js` 精准返回 `timed_out: false, failure_reason: "stage_changed"`，彻底消除切关悬空等 3–5 秒超时的残余盲区。
3. **慢唤醒经 `standby`/`connecting` 中转至 `connected` 时漏打断本地启动提示防叠音（`frontend/app.js`）**：
   - 原 `app.js:1756` 仅在 `nextVc.status === "connected" && prevStatus === "waking"` 时调用 `interruptLocalSpeech("voice_call_woke")`；真实唤醒链路中常先 `waking -> standby/connecting` 再 `-> connected`，导致该条件恒为假、本地启动提示未被打断产生叠音风险。现修正为 `prevStatus !== "connected"` 且打断后消费 `state.bootWakeSpoken = false`，并纳入 `V20` 静态门禁锁定。

## 4. 预算临界治理建议（供后续演进）
1. `site.json` `system_prompt`（3966/4000 字，仅余 34 字）与 `api[]`（20/20 个，0 余量）已触及预警线：建议后续新增动作优先复用现有 `stage_command` / `click_stage_action` / `site_agent_control(action=...)` 而不再新增顶层 `api[]`，并考虑将 `system_prompt` 中静态枚举压紧至 `<= 3700` 字恢复安全缓冲。
2. `frontend/app.js`（154.7 KB raw / 39.8 KB wire）仍是首屏最大单文件与最高频并发冲突热点：后续新增功能应严格按“懒加载子模块 + `app.js` 薄接线”模式拆解，避免首屏外壳突破 148 KB 预警线。
