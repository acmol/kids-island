# 目标 #707 验收文档：语音通话期间站点常规语音自动静音

## 验收范围
1. 进入 #699 语音通话（`SupaiSiteSDK` / `VoiceCompanion` / `VoiceCallClient`）时，立即打断正在播报的父页面 `SubtitleTrack`（`speechSynthesis` + `<audio>`）与沙箱 iframe `Kit.speak`（`speechSynthesis`）。
2. 通话活跃期间（`connecting` / `listening` / `speaking` / `thinking`）：
   - `story_theater` 自动朗读、关键词点读、听故事按钮、重开绘本以及 20s 卡壳黄金触发节点下，父窗口与 iframe 常规 TTS / `<audio>` 播放次数严格为 0；
   - 20s 自动 `idleTimer` 不在通话期间自动上报 `stage.idle`；
   - 下发 `subtitle.speak` 时字幕文字仍静默更新；
   - `#audio-status` 显示“语音通话中 · 已静音常规播报”，`#btn-voice` 呈自动静音态且点击不泄漏播报。
3. 退出语音通话后，平滑恢复通话前用户原本的 `userMuted` 状态（原开→恢复开，原关→保持关），并恢复 iframe 朗读能力。
4. 后端 `/api/agent/lessons` 与 `/api/agent/state` 在高并发读写下毫秒级响应无 SQLite 锁死。
5. `speak_quest`（含 `speak-word-04` 目标“五”）中，自动念题（260ms）在语音通话期间仍保持 0 次发声；用户主动点击「听波波示范」按钮时，经顶层父窗口清晰播报含目标字词的示范音（如“跟着波波念：五，五”）并弹出视觉提示，同时通话中临时静音麦克风（`setMuted(true)`）并在播完自动恢复（`setMuted(false)`），播报保护窗内回采的被动 ASR 转录不触发自激过关。
6. 走 PR 合入 `acmol/kids-island` `master` 且 CI 全绿，以 `full` 模式发布上线 `https://kids-island.tonglu.ai/`，保留 `/data/kids.db` 与已批 `#699` 权限。

## 自动化测试
- `backend/tests/test_agent_api_performance.py`
- `frontend_tests/test_voice_call_mute_regular_tts.py`
- `python3 tools/build_templates.py --check`
