# 目标 #1010：彻底根治关语音后自动切关与全仓自动/被动切换逻辑审计设计

## 1. 背景与用户原话（最高权威）

- **目标**：#1010（彻底定位并禁止启蒙岛关语音后玩着玩着自动切换，全面审视所有自动/被动切换逻辑并落硬护栏）
- **用户原话（2026-12-29 12:33–12:34 CST / 04:33–04:34 UTC，Web Task #17）**：
  1. 「启蒙岛，关了语音通话，为啥玩着玩着自动切换了！！！严格禁止正在玩无故自动切换的逻辑」
  2. 「看看所有相关逻辑，整体审视一下」
  3. 「之前就报过一次，怎么现在还有」
  4. 「包括玩久了之后觉得玩家玩不过去就换关之类的逻辑」
  5. 「简直在羞辱玩家」

## 2. 2026-12-29 04:28–04:33 UTC 线上真实取证与引入 Commit 时间线（#662 / #669）

### 2.1 真实线上日志时间线（`supai-site-c6a10e8f-ff0` + `supai-web-1` + Task #2963 交差印证）

| UTC 时间 | CST 时间 | 端/来源 | 真实请求 / 事件 | 影响 |
|---|---|---|---|---|
| `04:28:59.960Z` | `12:28:59` | 属主手机（`223.104.41.0`，Android `0.6.44-call`） | `GET /_site/_supai/enter` → `GET /api/profiles/1/stage/state` → `GET /api/profiles/1/stage/stream?after=40` | 进入启蒙岛并建立事件流 |
| `04:29:18.077Z` | `12:29:18` | 属主手机（`223.104.41.0`） | 最后一次语音通话相关请求，随后关闭语音通话 | 语音已明确关闭 |
| `04:29:21.419Z` | `12:29:21` | 属主手机（`223.104.41.0`） | `POST /api/stage/navigate` 进入《四两拨千斤：省力杠杆》（`phys-g5-lever-02`，事件 #41/#42），后续稳定轮询 `stage/events?after=42` | 玩家正常手动游玩中 |
| `04:31:32.449Z` | `12:31:32` | 活体巡检 Task #2963（`180.184.139.0` via `cf_tunnel`） | 同属主 `profile_id=1` 调用 `POST /api/agent/navigate` 切入 `w08-coding-classify`（事件 #43+） | **后端 `StageHub` 未按 `client_id` 隔离，全局写入共享事件队列** |
| `04:32:01–04:32:02Z` | `12:32:01` | 巡检 #2963 | `POST /api/agent/frontend/eval` + `POST /api/stage/navigate` | 持续写入同账号全局事件流 |
| `04:32:09.559Z` | `12:32:09` | **属主手机（`223.104.41.0`）** | `GET /api/profiles/1/stage/events?after=42` 返回 **4768 bytes**（含 #43–#50 `stage.show`） | **属主手机被远端巡检的 `stage.show` 当场切走！** |
| `04:32:12.834Z` | `12:32:12` | 巡检 #2963 | `POST /api/agent/navigate` 切回首页（事件 #51） | 再次全局广播 |
| `04:32:37–04:32:40Z` | `12:32:37` | **属主手机（`223.104.41.0`）** | `stage/events?after=39`（4198B）与 `after=50` 再次消费到 `stage.show` | 手机被再次切回首页 |
| `04:33–04:34Z` | `12:33–12:34` | 属主 Web Task #17 | 发出 5 条严厉反馈原话 | 立项最高优先级目标 #1010 |

另查只读 `/data/kids.db` `daily_usage`：2026-12-29 当日已用 `1757s / 1800s`（未越过 30 分钟护眼线），排除本次为护眼触发，但全仓审计证实护眼通道本身亦存在局中发 `stage.show(scene="sleepy")` 与全屏遮挡缺陷，一并根除。

### 2.2 为什么「之前就报过一次，怎么现在还有」与引入 Commit 对照（#662）

| 缺陷路径 | 引入 Commit | 合入时间 | 历史修复漏网原因 |
|---|---|---|---|
| 1. 连错 3 次自动降难换关（`director.py`） | `6b02246` (PR #11 / #621) | 2026-12-19 15:20 CST | 目标 #720（commit `1dcefa8`，2026-12-19 20:53 CST）**仅单点删掉了 `director.py` 中 `wrong_n >= 3` 一处分支**，未审视全仓其它自动/被动切关路径。 |
| 2. `StageHub` / `stage/stream` / `stage/events` / `stage/state` 跨 `client_id` 全局广播 | `a334596` (2026-12-16) / `fb07b7e` (2026-12-16) / `dc00cfd` (2026-12-29 02:54 CST) | 2026-12-16 ~ 2026-12-29 | `dc00cfd` 虽为 `stage.act`/`stage.eval`/`stage.interact` 补了 `target_client_id`，但**唯独漏掉了 `StageShow` 且 SSE `fmt(ev)` 剥离了 `target_client_id`**，使同账号多端/巡检任意一次切关都会广播劫持所有端。 |
| 3. 关语音通话态未硬拒被动切屏指令 | `a334596` / `949` / `972` | 2026-12-16 ~ 2026-12-27 | 目标 #972 仅拦截了前端出站消息（`AGENT_OUTBOUND_RE`），**未在后端 agent 切屏 API 与前端 `applyCommand`/`SupaiSdkBridge._runAction`/`handleSupaiSdkAction`/`handleSupaiSdkNavigate` 设立关语音入站硬门禁**。 |
| 4. 护眼到点在游玩中强发 `stage.show(sleepy)` 与全屏弹窗 | `a334596` (`ai.py`) / `6b02246` (`director.py`) / `986` (`app.js`) | 2026-12-16 ~ 2026-12-28 | 目标 #986 取消了冷启动锁屏，但游玩中越线仍由后端下发 `stage.show(scene="sleepy")` 且前端 `sendPlaytime()` 直接弹 `rest-layer` 打断关卡。 |
| 5. 缺少全仓（含 21 模板 + 前后端 + 提示词）自动切关防复发门禁 | 历史缺失 | — | 无自动化门禁防止后续 PR 再次引入自动换关或跨端裸广播。 |

线上镜像 `ghcr.io/acmol/kids-island-backend:a2957f1fa37c4c72789e379b16e92067e38a2e77`（基于 `a2957f1`，含 `dc00cfd`）合入并部署早于 `2026-12-29 04:31Z` 事故发生时间，时间线完全吻合。

## 3. 全仓自动/被动切换逻辑地毯式审计表

| # | 文件与位置 | 机制说明 | 触发条件 | 游玩中无故切走风险 | 处理动作 |
|---|---|---|---|---|---|
| 1 | `backend/app/stage.py` (`StageShow`, `StageHub.publish/since/state`) | `StageShow` 无 `target_client_id`；`since()`/`state()` 全局共享不分端 | 同账号任意第二端/巡检/后台任务调 `navigate`/`command` | **高（本次 04:31Z 直接元凶）** | 增加 `target_client_id`、`stage_by_client`/`subtitle_by_client`、`source` 与 `event_visible_to()` 严格分端隔离 |
| 2 | `backend/app/main.py` (`stage_stream`, `stage_events`, `stage_state`, `agent_navigate`, `agent_command`, `agent_remix`, `dynamic_lesson.upsert`) | SSE `fmt()` 剥离 `target_client_id`；无 `client_id` 校验与过滤；未校验目标端是否已关语音 | 跨端切关或关语音后 Agent 调用切屏 API | **高（直接元凶）** | 接入 `client_id` 参数校验（非法 422）与分端过滤；目标端显式关语音时 agent 切屏 API 直接返回 **409 `target_voice_call_off`**；SSE 透传 `target_client_id`/`_source`/`_event_ts` |
| 3 | `backend/app/bridge.py` (`ClientSession`, `sync_state`, `is_voice_explicitly_off`) | 仅记录 `voice_active`，未区分「显式关语音」与「本地未建连」 | 关语音状态未能精准传达后端 | **中** | 新增 `voice_explicit_off` 字段与 `alive_client_count()` / `record_client_voice()` |
| 4 | `backend/app/ai.py` (`MockProvider.on_signal("eyecare.reached")`) | 护眼到点发出 `{"op":"stage.show","kind":"companion","scene":"sleepy"}` | 游玩时长到达上限 | **高（局中强切睡眠态）** | **彻底删除 `stage.show(sleepy)`**，仅发 `subtitle.speak(mood="sleepy", advisory=True, event_kind="eyecare_reached")` |
| 5 | `backend/app/director.py` (`DirectorEngine.handle_signal("eyecare.reached")`) | 同上，护眼到点发 `stage.show(sleepy)` | 游玩时长到达上限 | **高** | **彻底删除 `stage.show(sleepy)`**，且复核 `stage.wrong` / `stage.idle` 均零 `stage.show` |
| 6 | `frontend/app.js` (`applyCommand` `stage.show`) | 无条件执行所有 SSE/轮询收到的 `stage.show`，不检 `target_client_id`、关语音状态或过期重放 | 跨端广播、关语音下服务端推指令、重连回放旧事件 | **高（前端直接失守点）** | 建立三重硬门禁：① `target_client_id` 不匹配立拒；② 关语音态（或托管站非通话态）非本地主动切关立拒；③ 超过 `STAGE_SHOW_PASSIVE_TTL_MS(30s)` 过期被动切屏立拒；记录诊断计数与 `console.warn` |
| 7 | `frontend/app.js` (`connectSSE`, `pollStageEvents`, `restoreStageState`, `syncHomeToServer`) | 请求未带 `client_id`；`restoreStageState` 拉全局舞台；`syncHomeToServer` 误写 `state.appliedEventIds` | 多端并发、新开标签页、切回首页 | **高** | 全链路透传 `client_id`；`restoreStageState` 仅恢复本 Tab 舞台；修复 `state.processedIds.add(id)` |
| 8 | `frontend/app.js` (`sendPlaytime`, `applyCommand(eyecare_reached)`, `showWelcomeCompanion`) | 局中越过护眼上限直接调用 `openRestScreen()` 全屏覆盖游戏 | 游玩中累计时长达上限 | **高（局中打断）** | 局中（`inLessonNow()`）绝不弹全屏 `rest-layer`，仅轻 toast + `pendingEyecareReminder=true`；玩家主动回首页后才温和展示 |
| 9 | `frontend/js/supai-sdk-bridge.js` & `frontend/app.js` (`_runAction`, `onNavigate`, `handleSupaiSdkAction`, `handleSupaiSdkNavigate`) | 关语音后未拦截平台 SDK 下发的 `open_lesson`/`navigate_stage`/`stage_command(stage.show)`/`remix_lesson`/`add_level`/`onNavigate` | 关语音期间平台 SDK 轮询消费远端指令 | **高** | 关语音态全部硬拒返回 `{ok:false, blocked:true, error:"voice_call_off"}` |
| 10 | `frontend/js/sdk-actions.js` | 调用 `/api/agent/*` 未携带 `client_id` | 多端并发下 SDK 触发切关 | **中** | 全部透传 `client_id: state.clientId` |
| 11 | `frontend/js/bridge.js` | `syncNow` 未上报 `voice_explicit_off` | 关语音态未及时同步后端 | **中** | 补齐 `voice_explicit_off` 上报与去重签名；`syncVoiceCallAudioSuppression` 监听显式关麦立即强制同步 |
| 12 | `site.json`（`agent` / `site_agent`）与 `backend/app/tonglu.py` | 提示词仅笼统写“不主动切关”，未点名禁止“玩久/连错/卡关觉得玩家玩不过去就换关/降难/跳过” | AI 助手好心办坏事主动替玩家换关 | **中** | 三处字节级同步强化红线（3027 字 ≤ 3250 预警线 ≤ 3400 硬线） |
| 13 | 全仓 21 个游戏模板（`templates_src/*.src.html`, `templates_src/kit.js`, `templates/stage_count.html`） | 逐一审计 `setTimeout`/`Kit.later`/连错分支 | 游玩中连错/超时/玩久 | **无**（全部仅在连错时给温和提示高亮，仅在答对通关后切下一小题，零自动换关/降难逻辑） | 纳入永久静态门禁测试 `test_static_guard_no_unsolicited_auto_switch_across_full_repo`，严防未来回归 |
| 14 | `frontend/js/game-finish-bridge.js` | 通关后渲染 3 选 1 推荐横幅（`post_clear_choices`） | 玩家自己通关后 | **无**（仅展示按钮由玩家主动点击，绝无倒计时自动跳转） | 保留现状 |

## 4. 关键架构与预算约束核对

- 首屏静态外壳 gzip 体积：`147.98 KB / 154.0 KB`（低于 `148.0 KB` 预警线，0 warning）；
- `site.json` & `tonglu.py` 三处提示词完全一致：`3027` 字符（低于 `3250` 预警线、`3400` 硬线）；
- 兼容单 Tab 存量测试：`alive_client_count <= 1` 时单端本地测试的无 `client_id` 兼容路径不受破坏，多端（`>= 2`）严格按 `client_id` 隔离。
