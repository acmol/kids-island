# 目标 #992 验收文档：首页语音通话默认开启与进站默认唤醒常驻 Task

| 验收项 | 验收标准 | 自动化验证用例 |
|---|---|---|
| **R1 默认开启语音通话** | 默认进站（含服务端残留 `voice_enabled_pref=false` 自愈）自动发起语音建连直达 `connected`（「通话中」）；无手势拦截进入 `awaiting_gesture`（「轻触开麦」）并在首次页面轻触时无感续连；无麦设备优雅降级不卡死选课 | `frontend_tests/test_goal992_default_voice_and_task_wakeup_e2e.py::test_goal992_default_voice_on_fast_wake_and_972_hangup`<br>`test_goal992_gesture_blocked_seamless_resume_and_no_device_degrade`（桌面 1280×800 + 手机 390×844） |
| **R2 进站唤醒、短等待与不可用保护** | 进站并行唤醒 Task；热态短等待直达已唤醒可用态；慢唤醒超过短等待窗自动解除遮罩不死卡，`#btn-call` 置 `waking` 不可用态（`aria-disabled="true"` / `data-call-unavailable="true"` / 「唤醒中」），误点不触发 `startVoice`；Task 就绪自动解锁并建连；唤醒失败解除不可用态并支持一键重试 | `frontend_tests/test_goal992_default_voice_and_task_wakeup_e2e.py::test_goal992_slow_wake_unavailable_speech_and_auto_unlock`<br>`test_goal992_speech_gesture_retry_and_wake_failure_xss_security` |
| **R3 本地语音提示「站点正在启动中」** | 慢唤醒未就绪时通过前端本地语音播报且仅播报 1 次包含「站点正在启动中」的提示（热态快启 0 播报）；无手势被拦截时点击置灰 `#btn-call` 立即补播；通话就绪立即中止本地语音，满足 `#821` 零叠音 | `frontend_tests/test_goal992_default_voice_and_task_wakeup_e2e.py::test_goal992_slow_wake_unavailable_speech_and_auto_unlock`<br>`test_goal992_speech_gesture_retry_and_wake_failure_xss_security` |
| **R5 安全、#972 红线与静态门禁** | 主动点击 `#btn-call` 关闭通话后 0 外发站点助手并切回本地自动语音；唤醒失败含 XSS/Bearer 载荷 0 执行 0 泄露；单测+反向变异全绿；V1~V17、E1~E10、154KB 静态壳预算与全量后端/前端 CI 全绿 | `backend/tests/test_goal992_default_voice_and_task_wakeup.py` + 全部 CI 静态守卫 + `frontend_tests` 4 分片 |
