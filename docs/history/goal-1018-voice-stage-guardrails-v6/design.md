# 目标 #1018：小小AI启蒙岛语音通话与舞台控制链路六期深度反思与防复发护栏设计（V23~V26）

## 1. 触发背景与复盘范围

- **告警来源**：平台 `master_check_plan` `repeated_fault_alerts` 告警——项目「小小AI启蒙岛」（`acmol/kids-island`）在 `voice_site_wakeup`（语音通话 / 托管站点唤醒与音频/舞台控制）域近 14 天内反复发生 **10 次故障**（含 `#939`、`#947`、`#950`、`#987`、`#989`、`#1010`）。
- **导火索事件**：五期专项反思 `#999`（规则 `V18~V22`，PR #92）于 `2026-12-28 22:53Z` 刚刚完成闭环，仅过去 **5.5 小时**，于 `2026-12-29 04:29–04:34 UTC`（12:29–12:34 CST）在属主真机上爆发严重事故 **#1010**（用户明确关闭语音通话正在游玩《四两拨千斤：省力杠杆》，却被后台活体巡检 Task #2963 复用同账号下发的舞台指令跨端串台强行切走）。
- **暴露出的深层机制危机**：
  1. `#1010` 修复本身历经 **3 轮（PR #94 → PR #97/#98 → PR #99）** 才堵齐前后端多条残余入口；
  2. 更具讽刺意味的是：本次六期（`#1018`）落地后端 AST 全仓调用图扫描的**第 1 秒**，立刻又自动捕获了连 `#1010` 三轮修复与两轮独立验收都漏掉的**第 4 个真实安全旁路**：`POST /api/profiles/{pid}/bridge/remix`（`backend/app/main.py:2421`）直接构造 `build_remix_commands()`（含 `stage.show`）并 `emit(..., source="agent_remix")`，却完全没有调用 `_guard_agent_stage_switch_voice_on`！
  3. 同时，近 5 次 `master` push 中有 3 次因前端 E2E 脆弱短等待/DOM 渲染竞态假红（`test_game_finish_notify_e2e.py:495`、`test_math_lab_g35_e2e.py`、`test_goal1012_boot_tts_and_esm_bundle_e2e.py`），严重削弱 CI 红灯的信噪比。

## 2. 一期到六期连续引入链复盘（#878 → #944 → #949 → #953 → #999 → #1010）

| 期次 / 目标 | 核心关注域 | 已落地护栏 | 为何仍未能拦截后续 `#1010` 与多轮漏网？ |
|---|---|---|---|
| **一期 `#878`** | 托管站点打包发布丢权、跨仓唤醒 SOP | `verify_site_release.py`、发版权检 | 仅守发布权限与站点配置，未涉及多端舞台通道隔离 |
| **二期 `#944`** | WS 协议帧格式、麦克风权与顶栏按钮状态 | `V1~V7`（`check_voice_wakeup_guardrails.py`） | 仅守出站语音 WS 建连与按钮状态，未约束后端舞台广播与入站切屏门禁 |
| **三期 `#949`** | Android WebView 中途断流、半双工死锁、首屏预算 | `V8~V12`（`check_voice_wakeup_v3_guardrails.py`） | 守音频采集/播放与首屏字节，未审计 `StageHub` 跨 `client_id` 队列 |
| **四期 `#953`** | 通话态字幕纯净化、双通道写字幕隔离 | `V13~V17`（`check_voice_wakeup_v4_guardrails.py`） | 仅给**字幕 DOM 写入**建了单一受控写入契约，未给**舞台切屏/交互写入**建立同等级 AST 单一收口门禁 |
| **五期 `#999`** | `frontend_eval` 去重、只读污点、默认开麦四态、预算红线 | `V18~V22`（`check_voice_wakeup_v5_guardrails.py`） | 聚焦于“语音开着时如何顺畅交互 + 关麦时**出站**零外发（`#972`）”，却存在**入站反向盲区**：未检查“关麦后远端/巡检**入站**强切舞台”，更未规范五期本身执行的“活体巡检”必须物理隔离会话，导致次日午间巡检 Task #2963 复用同账号触发 `StageShow` 跨端广播直接炸出 `#1010`！ |
| **事故 `#1010`（3 轮修复）** | PR #94（基础隔离与 agent 切关 409）→ PR #97/#98（`stage.interact`/`shell:home`/`navigate` `client_secret`）→ PR #99（`/api/stage/command`、`child.speak`→`signal()`、`restoreStageState()`） | `test_goal1010_no_unsolicited_stage_switch.py`（针对已知入口的定向正则/单测） | **人工列审计矩阵天然不可持续**：开发者与审查者按“已知命名空间（`/api/agent/*` → `/api/stage/*`）”逐轮排查，天然漏掉挂在 `/api/profiles/{pid}/bridge/remix` 下的旧改题直连路由！ |

## 3. 四大架构级根因剖析

1. **分散多入口 vs 缺少机器可验证的 AST 全覆盖收口**：
   - `backend/app/main.py` 经多期迭代累计演化出 4 套平行舞台入口（`/api/agent/*`、`/api/stage/*`、`/api/profiles/{pid}/bridge/*`、`/api/courses/dynamic/lessons` + `signal()`），前端也有 `applyCommand`、`restoreStageState`、`navigateToLesson`、`SupaiSdkBridge._runAction`、`voice-stage-bridge` 等多条消费通道。
   - 任何基于“人工记忆 + 手工白名单正则”的审计都会漏掉边缘旧入口（如 `POST /api/profiles/{pid}/bridge/remix`），且无法阻止后续 PR 新增第 N+1 个裸切屏路由。
2. **活体巡检/测试与真实用户会话未物理隔离**：
   - 线上站 `https://kids-island.tonglu.ai/` 属主正式档（`profile_id=1`）同时承载真机游玩与自动化巡检。
   - 缺少统一的会话隔离原语与静态门禁：巡检脚本省略 `client_id` 时，后端默认 `active_client(pid)` 会隐式命中属主正在游玩的手机端，即便有单端关语音门禁，当属主开麦游玩时仍存在串台劫持风险。
3. **出站隔离≠入站隔离的对称性缺失**：
   - 四期与五期将注意力集中在“关麦后前端不再主动给助手发消息（出站）”，忽略了“关麦后任何外部来源推送给前端的舞台变更/交互动作（入站）”必须与出站对称封死。
4. **全仓脆弱固定短等待（598 处 `wait_for_timeout`）污染 CI 信号**：
   - 诸如 `test_game_finish_notify_e2e.py:397/495`、`test_math_lab_g35_e2e.py:182/192/270/276/282`、`test_goal949`、`test_goal988`、`test_goal989`、`test_goal999` 等用例采用固定 300–950ms 等待异步回包或 DOM 重渲染。在 GitHub Actions 4 分片并行负载波动时频发假红，不仅浪费算力重跑，更会麻痹团队对 CI 红灯的警觉，掩盖真正的回归问题。

## 4. 六期三类自动化硬护栏设计（V23~V26）与本次顺手封堵

### 4.1 顺手封堵的真实第 4 轮漏网漏洞
- **`backend/app/main.py` (`bridge_remix`, `POST /api/profiles/{pid}/bridge/remix`)**：
  - 在 `star_policy.start_game_session()` 与 `emit(pid, cmds, target_client_id=target_cid, source="agent_remix")` 之前，补齐 `_guard_agent_stage_switch_voice_on(pid, target_cid, now_ts=now_ts, action="bridge_remix")`。
  - 修复前实测：玩家关语音态下直接 POST `/api/profiles/{pid}/bridge/remix` 返回 **HTTP 200** 且推送 `stage.show` 覆盖舞台；
  - 修复后实测：返回 **HTTP 409 `target_voice_call_off`** 且 0 事件入队。

### 4.2 护栏 A（`V23_STAGE_MUTATION_ENTRYPOINTS_AST_COVERAGE_GUARD`）
- **实现文件**：`tools/check_voice_wakeup_v6_guardrails.py`（`check_v23_stage_mutation_entrypoints`）。
- **核心机制**：
  1. 用 Python `ast` 完整解析 `backend/app/main.py` 全部 FastAPI 路由与内部 helper 调用图（传递闭包追踪 `emit` / `hub.publish` / `parse_command` / `build_remix_commands` / `lesson_command` / `signal` / `StageShow` / `StageInteract`）；
  2. 任何触及舞台写入的路由必须在四类登记表中显式归类，**未登记路由直接红灯拦截**；
  3. 切屏/交互路由 AST 强检 `_guard_agent_stage_switch_voice_on` + `_validate_optional_client_id`；本地直写路由强检 `_read_client_secret` + `verify_client_secret`；非切屏受控路由 AST 强检函数体**严禁**出现 `stage.show` / `stage.interact` / `StageShow` / `StageInteract`；`stage_by_client` 写入锁定唯一收口 `stage.py` 且严禁恢复 `allow_untargeted_*`；
  4. 前端全仓扫描 `frontend/app.js` 与 `frontend/js/*.js`：`localUserInitiated: true` 全仓唯一锁定 `frontend/app.js:navigateToLesson()`；`restoreStageState()` 严禁绕过 `applyCommand()`；`applyCommand()` 保留全套 7 类 `blockStageSwitch(...)` 门禁；SDK 桥与 `voice-stage-bridge.js` 保留 `voice_call_off` 硬拒；未登记前端文件严禁直调舞台写 API。

### 4.3 护栏 B（`V24_PROBE_AND_LIVE_TEST_SESSION_ISOLATION_GUARD` + `tools/probe_session_guard.py`）
- **实现文件**：`tools/probe_session_guard.py` + `tools/check_voice_wakeup_v6_guardrails.py`（`check_v24_probe_and_live_isolation`）+ `frontend_tests/test_stage5_live.py`（补齐 L155 缺失的 `client_id`）+ `docs/deploy-testenv.md` & `docs/voice-wakeup-cross-repo-guide.md`。
- **核心机制**：
  1. 提供 `new_isolated_client_id(prefix)`（强制 `probe-`/`patrol-`/`test-`/`e2e-` 前缀）、`new_isolated_client_secret()`、`ensure_isolated_stage_payload()`（拦截无定向广播、跨端活跃客户端 ID 碰撞、本地接口缺 `client_secret`、非隔离前缀）；
  2. V24 静态 AST 门禁扫描全仓线上/测试环境脚本（`*_live.py` / `*_testenv.py` 及含 `kids-island.tonglu.ai` / `os.environ.get("KIDS_E2E_BASE_URL")` 的文件），强制每次调用舞台/代理写端点必须显式传递 `client_id` / `target_client_id`；
  3. 真实后端并发测试验证：隔离巡检会话同时跑完导航、改题、互动、命令全套流程，另一并行真实用户端（无论开麦还是关麦）事件流 0 串台、舞台 0 篡改。

### 4.4 护栏 C（`V25_E2E_FLAKY_FIXED_WAIT_GOVERNANCE_GUARD` + 高危脆弱 E2E 治理）
- **实现文件**：`frontend_tests/conftest.py`（新增统一 `wait_eval` / `wait_until`）、`tools/e2e_wait_guard_baseline.json`、`tools/check_voice_wakeup_v6_guardrails.py`（`check_v25_e2e_flaky_wait_governance`）、以及 7 个核心高危 E2E 治理（`test_game_finish_notify_e2e.py`、`test_math_lab_g35_e2e.py`、`test_goal949_voice_wakeup_contract_v3_e2e.py`、`test_goal988_post_clear_choices_e2e.py`、`test_goal989_eval_post_clear_and_fallback_e2e.py`、`test_goal999_voice_v5_joint_contract_e2e.py`、`test_goal1010_no_unsolicited_switch_e2e.py`）。
- **核心机制**：
  1. 将 `test_game_finish_notify_e2e.py:397`、`test_math_lab_g35_e2e.py:182/192/225/238/252/270/276/282`（直接根治 `run 52475088465` `Element is not attached to the DOM` 抖动）、`test_goal949`、`test_goal988`、`test_goal989`、`test_goal999` 中的正向脆弱短等待全部升级为确定性条件轮询（零削弱任何安全与业务断言）；
  2. 为 `test_game_finish_notify_e2e.py`、`test_goal999`、`test_goal1010`、`test_math_lab_g35` 中真正的“负向防误触发观察窗口”显式标注 `# negative-window:`；
  3. Python AST 门禁锁定 `tools/e2e_wait_guard_baseline.json`（总未标注固定等待从 `555` 降至 `521` 且只减不增），**任何新增 E2E 文件未标注固定等待上限严格为 0**。

### 4.5 CI 与零削弱验证（`V26`）
- `.github/workflows/backend-tests.yml` 强制运行 `python tools/check_voice_wakeup_v6_guardrails.py`；
- 严禁修改、削弱或回退 `#1010` 与 `V1~V22` 任何既有护栏；首屏 `frontend/app.js` 零字节增加（保持 `147.9 KB / 154 KB` 安全水位），`site.json` 零改动（保持 `3027/3400` 字、`16/17` API）。

## 5. 先红后绿与反向变异击杀验证摘要

- **先红后绿**：
  - 修复前运行 `pytest backend/tests/test_goal1018_voice_stage_guardrails_v6.py`：`test_bridge_remix_direct_route_blocked_when_voice_explicitly_off` 失败（实际返回 `HTTP 200` 推入 `stage.show`），`V23` 精准报 `POST /api/profiles/{pid}/bridge/remix 缺少 _guard_agent_stage_switch_voice_on`，`V24` 精准报 `test_stage5_live.py:155` 缺失 `client_id`，`V25` 精准报 7 个未治理高危 E2E 文件超基线（`555 > 521`）；
  - 修复后 `tools/check_voice_wakeup_v6_guardrails.py` 与 `test_goal1018_voice_stage_guardrails_v6.py` 全绿（`ok=True blocking=0`）。
- **反向变异击杀**（内建于 `backend/tests/test_goal1018_voice_stage_guardrails_v6.py` 每次 CI 自动跑）：
  - 护栏 A：注入未登记裸切屏路由 `/api/sneaky/autoswitch`、在 `agent_award_stars` 偷插 `"stage.show"`、删除 `bridge_remix` 关语音门禁、前端 `restoreStageState` 回流 `localUserInitiated: true` → 4/4 均被 `V23` 精准击杀；
  - 护栏 B：缺少 `client_id`、碰撞在线真实端 `client_id`、本地路由缺 `client_secret`、非隔离前缀 → 4/4 均抛 `ProbeIsolationViolation`；向临时副本注入无 `client_id` 的 `test_bad_patrol_live.py` → 被 `V24` 精准击杀；
  - 护栏 C：向临时副本注入含未标注 `page.wait_for_timeout(300)` 的 `test_new_flaky_e2e.py` → 被 `V25` 精准击杀（同时验证显式 `# negative-window:` 合法放行）。
