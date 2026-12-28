# 目标 #977 验收文档：启蒙岛 v66 活体巡检 5 项体验缺陷修复

## 验收对照清单

| 项 | 验收标准 | 自动化回归用例 |
|---|---|---|
| P1-2 | 从 `disabled` 态单击一次 `#btn-call` 立即清 `lsVcallDisabled` 并一次发起连接；挂断后单击重开同样一次生效；不破坏 `#972` 关麦零消息防线 | `frontend_tests/test_goal977_v66_patrol_five_ux_fixes_e2e.py::test_goal977_p1_2_and_p2_3_single_click_reconnect_and_disabled_subtitle`、`test_goal972_voice_off_stop_assistant_e2e.py` |
| P2-2 | 桌面 1280×800 与手机 390×844 下 `w01-science-lab` 通话胶囊与所有按钮零遮挡、0 溢出，且 `phys-g3-thermal-05` 仍满足 `#960` 契约 | `test_goal977_p2_2_and_p2_4_science_lab_zero_overlap_and_home_entry`、`test_goal960_voice_compact_and_subject_ratio_e2e.py` |
| P2-3 | 关麦态底部字幕栏清晰对应本地自动语音（「自动语音播报」），不再误导显示「正在叫醒小助手 / 小助手准备好了 / 正在准备语音…」 | `test_goal977_p1_2_and_p2_3_single_click_reconnect_and_disabled_subtitle`、`test_goal863_anti_stall_and_status_e2e.py` |
| P2-4 | 进课后顶栏提供清晰回首页入口（`#btn-home` + `← 首页`），桌面+手机热区 ≥44×44px，点击直达首页每日三关与错题小怪兽 | `test_goal977_p2_2_and_p2_4_science_lab_zero_overlap_and_home_entry` |
| P2-5 | toast 与 SDK 右下红色无麦浮层均不遮挡家长看板保存状态；后端支持 `Header → HttpOnly Cookie → Query` 三级鉴权且严防伪造/跨用户/过期绕过 | `test_goal977_p2_5_toast_does_not_occlude_parent_save_status`、`backend/tests/test_goal977_parent_token_cookie.py`、`backend/tests/test_goal971_parent_learning_prefs.py` |

## 测试环境说明
- 本项目（小小AI启蒙岛）严禁使用同路测试环境 `test.simishu.ai` 或调用 `acquire_test_env`；
- 本地真实 `uvicorn + SQLite + Playwright` 双视口全量实测并附脱敏截图，待独立验收通过后直接合并并发布上线至正式永久站 `https://kids-island.tonglu.ai/`。
