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
| 1 | `backend/app/stage.py` (`StageShow`, `StageHub.publish/since/state/event_visible_to`) | `StageShow` 无 `target_client_id`；`since()`/`state()` 全局共享且曾保留单端无定向放行 | 同账号任意第二端/巡检/后台任务调 `navigate`/`command`/`interact` | **高（本次 04:31Z 直接元凶）** | 补齐 `target_client_id`、分端 `stage_by_client`/`subtitle_by_client`；**彻底移除 `allow_untargeted_show`/`allow_untargeted_stage` 单端放行豁免**，`event_visible_to()` 对 `stage.show` 与 `stage.interact` 严格要求 `target == client_id` |
| 2 | `backend/app/main.py` (`stage_stream`, `stage_events`, `stage_state`, `agent_navigate`, `agent_command`, `agent_stage_interact`, `agent_remix`, `dynamic_lesson.upsert`, `navigate`, `push_command`, `signal`) | SSE 剥离目标字段；`/api/agent/stage/interact` 与 `/api/agent/command(stage.interact)` 缺关语音 409；`/api/stage/navigate` 盲标 `user_nav`；旧接口 `/api/stage/command` 缺 `client_id`/关语音/密钥门禁；`signal()` 关语音未过滤 `director.py` `stage.show` | 跨端切关、关语音下调 `interact`/`shell:home`/`stage/command`/`child.speak` 或远端调用 `/api/stage/navigate` | **高（直接元凶 & G1/G2/G3-1 旁路）** | 全接口校验 `client_id`（非法 422）；关语音态对 `agent/navigate`、`agent/stage/interact`、`agent/command(stage.show\|stage.interact)`、`agent/remix`、`dynamic/lessons(navigate_now=true)`、`stage/command(stage.show\|stage.interact)` 一律返回 **409 `target_voice_call_off`**；`/api/stage/navigate` 与 `/api/stage/command` 均强制每 Tab `client_secret`（JSON 请求体 + 请求头双传兼容反代）校验，未授权伪造分别返回 **409 `remote_stage_navigate_blocked` / `remote_stage_command_blocked`**；`signal()` 在 `_voice_call_off` 或目标端关语音时过滤所有 `stage.show`/`stage.interact` 并记 `signal.stage_switch.blocked_voice_off` |
| 3 | `backend/app/bridge.py` (`ClientSession`, `sync_state`, `bind_client_secret`, `verify_client_secret`) | 仅记录 `voice_active`，无本机 Tab 密钥绑定 | 远端窃取 `active_client_id` 伪造 `/api/stage/navigate` 或 `/api/stage/command` | **高（G2/G3-1）** | 新增 `voice_explicit_off` 与不对外暴露的 `client_secret` 绑定及 `hmac.compare_digest` 校验（`to_dict()` 永不回显） |
| 4 | `backend/app/ai.py` (`MockProvider.on_signal("eyecare.reached")`) | 护眼到点发出 `{"op":"stage.show","kind":"companion","scene":"sleepy"}` | 游玩时长到达上限 | **高（局中强切睡眠态）** | **彻底删除 `stage.show(sleepy)`**，仅发 `subtitle.speak(mood="sleepy", advisory=True, event_kind="eyecare_reached")` |
| 5 | `backend/app/director.py` (`DirectorEngine.handle_signal("eyecare.reached" / "child.speak")`) | 护眼到点发 `stage.show(sleepy)`；`child.speak` 未检查 `_voice_call_off` | 游玩时长达上限或关语音下触发 `child.speak` | **高（G3-1）** | **彻底删除 `stage.show(sleepy)`**；`child.speak` 在 `context.get("_voice_call_off") is True` 时过滤所有 `stage.show`/`stage.interact`；复核 `stage.wrong` / `stage.idle` 均零 `stage.show` |
| 6 | `frontend/app.js` (`applyCommand` `stage.show` & `stage.interact`) | 曾对 `user_nav` 豁免关语音/TTL 门禁，且 `stage.interact` 缺关语音拦截 | 跨端广播、关语音下服务端推 `stage.show`/`stage.interact`、远端 `/api/stage/navigate` 或过期重放 | **高（G1/G2 前端防线）** | **彻底移除 `src !== "user_nav"` 豁免**；所有非 `localUserInitiated` 的 `stage.show` 强制校验 `target === myCid` + 拒绝 stream/poll 来的 `user_nav`/`local_nav`/`remote_nav` + 关语音硬拒 + 30s TTL（仅本页同 Tab `stage_source==="local_nav"` 刷新恢复允许放行且仍校验 `target === myCid`）；`stage.interact` 同样强制校验 `target === myCid` + 关语音硬拒 |
| 7 | `frontend/app.js` (`connectSSE`, `pollStageEvents`, `restoreStageState`, `syncHomeToServer`, `navigateToLesson`) | 请求未带 `client_id`/Tab 密钥；`restoreStageState` 曾传 `localUserInitiated:true` 绕过门禁；`syncHomeToServer` 笔误写 `state.appliedEventIds` | 多端并发、刷新重开时远端舞台劫持、切回首页 | **高（G3-1）** | 全链路透传 `client_id` 与 JSON 体/请求头双传 `client_secret`；**`restoreStageState` 彻底移除 `localUserInitiated:true`**，仅当后端 `stage_source==="local_nav"` 才标记 `restoreVerifiedLocal`，其余非本地来源（`agent_nav`/`stage_command`/`signal:*` 等）一律经过 `applyCommand` 关语音与 30s TTL 硬门禁；修复 `state.processedIds.add(id)` 与 SSE/HTTP 竞态去重顺序 |
| 8 | `frontend/app.js` (`sendPlaytime`, `applyCommand(eyecare_reached)`, `showWelcomeCompanion`) | 局中越过护眼上限直接调用 `openRestScreen()` 全屏覆盖游戏 | 游玩中累计时长达上限 | **高（局中打断）** | 局中（`inLessonNow()`）绝不弹全屏 `rest-layer`，仅轻 toast + `pendingEyecareReminder=true`；玩家主动回首页后才温和展示 |
| 9 | `frontend/js/supai-sdk-bridge.js` & `frontend/app.js` & `frontend/js/voice-stage-bridge.js` (`_runAction`, `onNavigate`, `handleSupaiSdkAction`, `runStageInteract`, `execShellEntry`) | 关语音后未拦截 SDK 的 `click_stage_action`/`voice_interact`/`stage_command(stage.interact)` 及 `voice-stage-bridge.js` 的 `shell:home` | 关语音期间远端/巡检通过 SDK 动作或 `shell:home` 点击 `#btn-home` 切回首页 | **高（G1 阻断项）** | 将 `click_stage_action`、`voice_interact`、`stage_command(stage.interact)` 全部纳入关语音硬拒白名单，并在 `runStageInteract` 与 `execShellEntry`（含 `shell:home`/`shell:lessons`/`shell:replay`）入口直接返回 `{ok:false, blocked:true, error:"voice_call_off"}` |
| 10 | `frontend/js/sdk-actions.js` | 调用 `/api/agent/*` 未携带 `client_id` | 多端并发下 SDK 触发切关 | **中** | 全部透传 `client_id: state.clientId` |
| 11 | `frontend/js/bridge.js` | `syncNow` 未上报 `voice_explicit_off` | 关语音态未及时同步后端 | **中** | 补齐 `voice_explicit_off` 上报与去重签名；`syncVoiceCallAudioSuppression` 监听显式关麦立即强制同步 |
| 12 | `site.json`（`agent` / `site_agent`）与 `backend/app/tonglu.py` | 提示词仅笼统写“不主动切关”，未点名禁止“玩久/连错/卡关觉得玩家玩不过去就换关/降难/跳过” | AI 助手好心办坏事主动替玩家换关 | **中** | 三处字节级同步强化红线（3027 字 ≤ 3250 预警线 ≤ 3400 硬线） |
| 13 | 全仓 21 个游戏模板（`templates_src/*.src.html`, `templates_src/kit.js`, `templates/stage_count.html`） | 逐一审计 `setTimeout`/`Kit.later`/连错分支 | 游玩中连错/超时/玩久 | **无**（全部仅在连错时给温和提示高亮，仅在答对通关后切下一小题，零自动换关/降难逻辑） | 纳入永久静态门禁测试 `test_static_guard_no_unsolicited_auto_switch_across_full_repo`，严防未来回归 |
| 14 | `frontend/js/game-finish-bridge.js` | 通关后渲染 3 选 1 推荐横幅（`post_clear_choices`） | 玩家自己通关后 | **无**（仅展示按钮由玩家主动点击，绝无倒计时自动跳转） | 保留现状 |

## 4. 关键架构与预算约束核对

- 首屏静态外壳 gzip 体积：严格控制在 `148.0 KB` 预警线以下（`154.0 KB` 硬线，0 warning）；
- `site.json` & `tonglu.py` 三处提示词完全一致：`3027` 字符（低于 `3250` 预警线、`3400` 硬线）；
- **零单端放行豁免与全仓闭环**：已彻底移除 `allow_untargeted_show`/`allow_untargeted_stage` 与 `alive_client_count <= 1` 无定向放行；全仓 `stage_by_client` 仅有一处写入点（`stage.py:publish`）且均记录 `stage_source`/`stage_ts`，全仓 `localUserInitiated: true` 仅保留在 `navigateToLesson()` 本端用户显式点击的 HTTP 响应中（`restoreStageState()` 已彻底移除无条件绕过）。
