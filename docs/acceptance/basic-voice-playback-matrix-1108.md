# 验收标准：启蒙岛连麦发声组合矩阵与点波波直发声（Goal #1108）

## 1. 验收用例矩阵

| 用例 | 操作 | 预期结果 | 自动化覆盖 |
|---|---|---|---|
| C1 连麦下行音频能量 | 语音连麦中下行播放音频帧 | `rms > 0`、`peak > 0`，不静默 | `frontend_tests/test_basic_voice_playback_matrix_e2e.py` |
| C2 连麦中点首页波波 | `in_voice_call=true` 时点击 `[data-testid="companion-bobo"]` | 触发 `/api/tts` 真实 WAV 播放且解码 `rms > 0`，同时保留 `#950` `agent_say` 字幕不被抢写 | `frontend_tests/test_basic_voice_playback_matrix_e2e.py` + `VA2` 静态门禁 |
| C3 连麦中 `template_read_aloud` | 连麦下触发用户朗读事件 | `AudioArbiter` `overlapViolations === 0`，结束后正常释放锁无死锁 | `frontend_tests/test_basic_voice_playback_matrix_e2e.py` |
| C4 `site_agent_inject_js` 只读探测 | 连麦中发起只读页面探测 | `< 2s` 内返回有效 JSON 结果，不卡 `pending` | `frontend_tests/test_basic_voice_playback_matrix_e2e.py` |
| C5 移动端 `AudioContext suspended` 与静音边界 | 390×844 窄屏、`AudioContext` 初始 `suspended`、开关静音切换 | 首次手势解锁 `ctxState === "running"`，开启音效发声、静音关闭拦截无泄漏 | `frontend_tests/test_basic_voice_playback_matrix_e2e.py` |

## 2. 运行命令

```bash
cd /workspace/kids-island
python tools/check_voice_audio_routing_guardrails.py
pytest -q frontend_tests/test_basic_voice_playback_matrix_e2e.py frontend_tests/test_voice_call_mute_regular_tts.py frontend_tests/test_goal1094_pinyin_and_user_read_aloud_e2e.py
```
