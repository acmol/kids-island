# 目标 #949 设计记录：启蒙岛语音通话与唤醒链路三期反思与防复发护栏（V8~V12）

## 1. 背景与三期反思焦点
近 14 天「小小AI启蒙岛」`voice_site_wakeup` 域累计出现 6 次故障（`#707/#812/#837/#847/#939/#947`）。在 `#878`（一期）与 `#944`（二期，2026-12-26 16:04Z 完成）落地且 `#865` 探针 7/7 全绿的背景下，仍于 `2026-12-26 22:03Z` 爆发 `#947`（真机 Android APK WebView 切后台 1 秒导致原生麦永久停流 67.3 秒且无任何告警，同时 `AudioContext suspended` 下误报 `client_timing`）。

本目标 `#949` 与并行故障修复 `#947`（主平台 PR `acmol/supai#1529`、启蒙岛 PR `acmol/kids-island#72`）严格分工：
- `#947` 负责修复具体故障链路（APK `activity_resumed`、`site-sdk.js` 原生麦恢复与中段断流看门狗、启蒙岛 `_pollVoiceHealth()` `trackReadyState === "ended"` 与 `V7` 守卫）；
- `#949` 负责系统性三维度深度复盘、收口 `#944` 遗留同构盲区（`frontend/js/voice.js` 与 `tools/voice_wakeup_baseline.json`）、落地独立三期静态与浏览器契约防线（`V8~V12`）与首屏 160 KB 静态预算门禁，并保持与 `#72` **零文件冲突**。

## 2. 架构与协同隔离决策（Decision Record）
- **决策 1（独立三期守卫文件，与 PR #72 零冲突）**：新增 `tools/check_voice_wakeup_v3_guardrails.py` 承载规则 `V8~V12`，不触碰 PR `#72` 正在修改的 `tools/check_voice_wakeup_guardrails.py`、`frontend/app.js`、`frontend/js/audio-arbiter.js`、`frontend/js/supai-sdk-bridge.js`，确保两 PR 任意顺序合入均 `mergeable_state=clean`。
- **决策 2（清零历史基线债表并升级 CI 为 `--strict-no-debt`）**：修复 `frontend/js/voice.js` 后，二期 `V1~V6` 历史 9 项基线债务全部清零，将 `tools/voice_wakeup_baseline.json` 归零并将 `.github/workflows/backend-tests.yml` 中的二期检查升级为 `--strict-no-debt`，防止债表长期挂账削弱门禁威力。
- **决策 3（首屏 160 KB 静态前置预算选型）**：采用基于真实文件闭包与 gzip level 6 的确定性静态测量（硬上限 `154 KB`、预警线 `148 KB`），1 秒内即可在 `backend-tests` CI 暴露膨胀，与 15 分钟 Playwright 1 Mbps E2E（`< 160 KB`）形成双层防线。

## 3. 核心约束核对（docs/core-constraints.md）
- **§8 手机端不新增常驻占空间行/条/横幅**：本次不新增任何常驻 DOM 元素或横幅，全部 UI 验证维持既有顶栏按钮与底部字幕胶囊。
- **§9 正常会话无多余二次确认**：不引入任何多余弹窗或拦截。
- **§12 禁止业务层 sleep 轮询**：静态守卫与前端代码均采用事件驱动 / 确定性断言。
- **测试环境与零污染边界**：严禁使用 `test.simishu.ai` 或 `acquire_test_env`，严禁重启主平台，严禁修改 `supai/engine/`，严禁删改 `/mnt/data/debug-logs/kids-voice-20261226-2203Z/`，确保 `/data/kids.db` 属主档案零污染。

## 4. 再出现无声/断收音时怎么查（Runbook 补充）
1. 本地/CI 1 秒速查：`python tools/check_voice_wakeup_guardrails.py --strict-no-debt && python tools/check_voice_wakeup_v3_guardrails.py --json`；
2. 线上故障现场查 3 处脱敏日志关键字：
   - 前端：`[kids-island][voice-diag]`（`voice_info_401` / `voice_info_403` / `voice_uplink_track_ended` / `voice_uplink_stalled_midcall`）、`[kids-island][uplink-gate]`（`paused` / `resumed`）、`[kids-island][audio-arbiter]`（`watchdog rescued stuck local speech`）；
   - 主平台：`site_vcall.client_event`（`native_mic_stopped` / `native_mic_resumed` / `uplink_stalled_midcall` / `playback_diag`）与 `vcall.uplink_stalled` / `vcall.uplink_resumed`；
   - APK：`SupaiSiteMic` 的 `AudioManager` 音频路由与音量只读快照。
