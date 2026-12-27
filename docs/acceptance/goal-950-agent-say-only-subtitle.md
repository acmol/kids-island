# 目标 #950 验收对照文档

## 验收项核对

| 验收项 | 覆盖测试与验证手段 |
|---|---|
| 开启通话/站点 Agent 时 `#subtitle-text` 严格只显示 Agent `say`，未收到前不残留静态欢迎语/初始占位语 | `frontend_tests/test_goal950_agent_say_only_subtitle_e2e.py`（桌面 1024×768 & 手机 390×844 双视口） |
| 开启通话时切关导语、通关/连错/护眼/家长叮嘱、非 advisory 提示、`idle_nag`、点读示范、工具 `open_lesson.subtitle`、盲听提示均不覆写 `#subtitle-text` 并转交 Agent | `test_goal950_agent_say_only_subtitle_e2e.py`、`test_goal917_agent_context_push_pull_e2e.py`、`test_voice_call_mute_regular_tts.py`、`test_goal745_hanzi_guide_and_voice_gate.py` |
| Agent 多句切句、16-bit `epoch` 乱序丢弃、`stop_playback` 打断同步、零 XSS 与凭据脱敏 | `test_goal950_agent_say_only_subtitle_e2e.py`、`test_goal720_emergency_e2e.py` |
| 关闭通话后恢复机器/本地提示逻辑，再次开启通话清空旧机器提示无残留 | `test_goal950_agent_say_only_subtitle_e2e.py`（真实点击 `#btn-call` 往返切换） |
| 三处 `system_prompt` 字节级一致且 ≤4000 字符、发布包权限与首屏 160 KB 预算、全量静态守卫 | `backend/tests/`、`tools/verify_site_release.py`、`tools/check_experience_quality_guardrails.py`、`tools/check_voice_wakeup_guardrails.py --strict-no-debt`、`tools/check_voice_wakeup_v3_guardrails.py`、`frontend_tests/test_lazy_loading_1mbps_e2e.py` |
