# Goal #947 验收标准与实测说明

1. 静态防线 `python tools/check_voice_wakeup_guardrails.py` 全量 V1–V7 通过（`--strict-no-debt --rules V7_MIDCALL_UPLINK_STALL_AND_TRACK_ENDED_GUARD` 零债务通过），且变异退回 `uplinkFrames === 0` 必红；
2. `pytest backend/tests/test_goal947_voice_midcall_guardrails.py backend/tests/test_goal944_voice_wakeup_guardrails_v2.py` 全绿；
3. `pytest frontend_tests/test_goal947_midcall_uplink_stall_and_resume_e2e.py frontend_tests/test_goal847_webview_tts_and_voice_diag.py` 全绿；
4. 启蒙岛专属正式/测试站 `https://kids-island.tonglu.ai/` 执行主平台 `scripts/site_voice_e2e_probe.py` 真端到端活体实证（含音频能量、Task #2100 唤醒态、档案完整性与双视口脱敏截图），主平台与 APK 改动显式标注「待部署生效」。
