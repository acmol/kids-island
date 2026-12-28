# 目标 #985 验收文档：启蒙岛 v68 巡检 2 项前端边界缺陷修复

## 验收对照清单

| 项 | 验收标准 | 自动化回归用例 |
|---|---|---|
| P1-1a | 冷启动 `sdkStatus="loading"`（`sdk.init()` 异步延迟）期间从「已关麦」单击 `#btn-call` 1 次，即时进入 `connecting` 不闪退回 `standby`，`sdk.init()` 完成后自动补发 1 次真实语音建连直达 `connected`（`startVoiceCalls === 1`） | `frontend_tests/test_goal985_cold_start_call_and_toast_e2e.py::test_goal985_p1_1_cold_start_single_click_auto_connects`（桌面 1280×800 + 手机 390×844） |
| P1-1b/c | 初始化期间再次点击取消能清除 `pendingVoiceStart`、`sdk.init()` 完成后保持 `disabled`（「已关麦 / 自动语音播报」）、`startVoiceCalls === 0` 且守住 `#972` 零外发；`sdk.init()` 失败（500/403）时清除 `pendingVoiceStart` 并复位为 `error`（不卡死），恢复后可单次重试连上 | `frontend_tests/test_goal985_cold_start_call_and_toast_e2e.py::test_goal985_p1_1_cold_start_cancel_and_init_failure_boundaries` |
| P2-2 ① | 双视口（1280×800 / 390×844）家长看板解锁并保存偏好时，`#toast` 完整落于视口与家长层可见安全区内，不骑跨圆角顶边半遮、不遮挡标题栏，与「已保存并生效」几何零重叠（`max_overlap_area=0`），`overflowX=0` | `frontend_tests/test_goal985_cold_start_call_and_toast_e2e.py::test_goal985_p2_2_parent_toast_safe_area_no_clip_no_overlap`、`test_goal977_v66_patrol_five_ux_fixes_e2e.py`、`test_goal979_dual_viewport_and_state_guardrails_e2e.py` |
| P2-2 ② | 双视口首页进入 `slow_connect` 过渡态时，提示条（`#toast`）与波波头顶气泡（`[data-testid="companion-hint"]`）及顶栏/底部字幕轨几何零重叠（`max_overlap_area=0`），`overflowX=0` | `frontend_tests/test_goal985_cold_start_call_and_toast_e2e.py::test_goal985_p2_2_slow_connect_banner_zero_overlap_with_bobo_bubble` |
| 护栏与预算 | 不弱化既有 `#979/#980` E7~E10 与 14 模板覆盖门禁、`#944/#949/#953` 语音护栏、首屏 154KB wire 预算及 `e2e_shards.py --verify --total 4` | `tools/check_experience_quality_v2_guardrails.py`、`tools/check_voice_wakeup_v3_guardrails.py`、`tools/check_voice_wakeup_v4_guardrails.py` |

## 诊断日志与排查指引
- 当再次怀疑冷启动点击 `#btn-call` 异常时，可在浏览器 DevTools Console 过滤关键字 `[kids-island][voice-diag]`：
  - `pending_voice_start_queued`：查看 `sdkStatus` / `voiceOwned` / `epoch`，确认点击意图已入队；
  - `pending_voice_start_auto_dispatch`：确认 `sdk.init()` 成功后自动触发了补发；
  - `pending_voice_start_cancelled`：查看 `reason` 与 `epoch`，确认是否因用户取消或关麦清除；
  - `sdk_init_failed` / `pending_voice_start_cleared_on_init_fail`：查看 `httpStatus` / `status` / `hadPendingVoiceStart`，确认初始化失败后已复位。

## 测试环境说明
- 本项目（小小AI启蒙岛）严禁借用同路测试环境 `test.simishu.ai` 或调用 `acquire_test_env`；
- 本阶段完成本地真实 `uvicorn + SQLite + Playwright` 双视口全量实测与脱敏截图，走 PR 至 `acmol/kids-island` `master` 且云端 CI 全绿，待独立验收通过后再收口合并并发布上线至正式永久站 `https://kids-island.tonglu.ai/`。
