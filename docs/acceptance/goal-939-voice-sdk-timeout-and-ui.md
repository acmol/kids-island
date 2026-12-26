# 目标 #939 验收文档：修复启蒙岛前端语音 8s 超时回退旧握手致 WS 1008 哑火及语音 UI 细节

- **目标编号**：`#939`（源自 `#934` / Task `#2700` 活体巡检与 Task `#2713` 独立验收实测捕获的线上 Bug：P1-1、P2-1、P2-3、P2-4，无用户原话）
- **仓库**：`acmol/kids-island`
- **对照红线**：
  - `docs/voice-wakeup-cross-repo-guide.md`（6 条硬契约：合并初始化防并发双开 WS、活跃态集合一致、零假绿灯、非阻塞冷启动、递增 `sw.js` 版本至 `v21`、严禁借用 `test.simishu.ai`）
  - `docs/core-constraints.md`（§8 手机端不新增常驻占高横幅；不加二次确认；零黑话与零凭据泄露）

## 1. 引入问题的 Commit 与时间线

| 问题 | 引入 Commit SHA | PR / 目标 | 合入时间 (UTC) | 线上首次捕获时间 (UTC) | 时间线核对 |
|---|---|---|---|---|---|
| P1-1a (`supai-sdk-bridge.js:332` 8s 硬超时永不恢复) | `17e1304b5bdd6f751453132b98e9dc45f6a250ad` | PR #57 / `#864` | `2026-12-25T02:44:02Z` | `2026-12-26T13:14Z`（#934 Task #2700 `patrol_hot_voice.py` 复测） | 合入早于首次发现 ~34.5 小时，完全吻合 |
| P1-1b (`voice-call-client.js:525` 缺 `audio`/`tts` 旧握手帧 + `voice.js:185` 缺 `tts` 并发 WS) | `00d68ffcb8241cad9564473a17eee0804094c295` | PR #10 / `#698` | `2026-12-19T06:43:58Z` | `2026-12-26T13:14Z`（与 8s 硬超时叠加暴露） | 合入早于发现 7 天，与 P1-1a 叠加触发 `bad_frame` (1008) |
| P2-1 (`styles.css:1895` 手机报错态 `#subtitle-rail` 5 胶囊截断) | `d818aeffcf59fd7f3303d64b6da273295358147c` | PR #56 / `#863` | `2026-12-25T01:31:42Z` | `2026-12-26T13:11Z`（#934 截图 06/07） | 合入早于首次发现 ~35.7 小时，完全吻合 |
| P2-3 (`index.html:250,258` `#talk-layer` 重复「重新叫醒小助手」) | `d818aeffcf59fd7f3303d64b6da273295358147c` | PR #56 / `#863` | `2026-12-25T01:31:42Z` | `2026-12-26T13:11Z`（#934 截图 09） | 合入早于首次发现 ~35.7 小时，完全吻合 |
| P2-4 (`index.html:48` / `app.js:522` `#btn-call` `standby` 误亮绿灯「通话开」) | `00d68ffcb8241cad9564473a17eee0804094c295`（经 `#812`/`#837`/`#847` 未覆盖 `standby`） | PR #10 / `#698` | `2026-12-19T06:43:58Z` | `2026-12-26T13:11Z`（#934 截图 01/02） | 合入早于首次发现 7 天，完全吻合 |

## 2. 变更摘要

1. **`frontend/js/supai-sdk-bridge.js`**：
   - 将默认脚本加载超时 `DEFAULT_SDK_SCRIPT_TIMEOUT_MS` 从 `8000ms` 提升至 `25000ms`（支持 `window.__kidsVoiceDiagConfig.sdkLoadTimeoutMs` 覆盖）；
   - 引入模块级 `_sdkLoader` 状态机：超时后保留 `<script data-supai-sdk="1">` 的 `load` 监听，待 `/_supai/sdk.js` 晚加载（`onload`）到达时自动触发 `onLateLoad` → `init()` 恢复 SDK 接管并通知 `onLateRecovered`；`onerror` 清理损坏的 `<script>` 节点以支持重试；
   - 新增可观测日志 `[kids-island][voice-diag] sdk_script_timeout`、`sdk_late_loaded`、`sdk_late_recovered` 及诊断字段 `sdkScriptPending`、`sdkLateRecovered`、`sdkLoadMs`。
2. **`frontend/js/voice-call-client.js` & `frontend/js/voice.js`**：
   - 导出并统一使用 `buildVoiceCallHelloFrame()`，强制包含主平台 `site_call_socket` 校验必需的 `audio: { format: "pcm_s16le", rate: 16000 }` 与 `tts: { formats: ["pcm_s16le"] }`；`voice.js` 同步补齐 `tts.formats`；
   - 在真实托管站（无测试 mock 时）SDK 慢加载或未接管期，禁止 `voice-call-client.js` 与 `voice.js` 绕过官方 `SupaiSiteSDK` 私自直连 `/_supai/voice-call/ws` 撞 `1008 bad_frame`（输出 `[kids-island][voice-diag] legacy_ws_blocked_wait_sdk`）；
   - 显式处理服务端 `{"type": "error", ...}` 与 `closeCode === 1008`，输出 `[kids-island][voice-diag] voice_ws_error` 并转入 `error` 态，不再静默卡死 `mic_only`。
3. **`frontend/app.js`、`frontend/index.html`、`frontend/styles.css`、`frontend/sw.js`**：
   - P1-1：`SupaiSdkBridge` 接入 `onLateRecovered` 回调，晚加载恢复接管后清理本地降级连接并同步 SDK 状态与 `uplinkGate`；
   - P2-1：在 `renderAssistantStatus` 给 `#subtitle-rail` 同步 `data-assistant-state` 与 `.is-voice-alert`，手机 `<=640px` 报错态自动隐藏次要胶囊（`.mood-chip`、`.mic-level-meter`）并放宽 `.assistant-pill` 宽度，彻底消除「未找到麦克风」被截断为 `● 未..`；
   - P2-3：移除 `#talk-quick` 重复的 `quick-wake-assistant` 按钮，仅保留顶部蓝色状态卡中的 `#btn-talk-wake`；
   - P2-4：静态 HTML 与 `renderCallButton` 改为中性浅琥珀 `.standby` 态（`aria-pressed="false"`、「准备中」，全字形命中 `kids-shell.woff2`），仅真实连上 `connected` 才亮绿灯 `.on.live`「通话中」；
   - 同步递增 `frontend/sw.js` 缓存版本 `kids-island-shell-v20` → `kids-island-shell-v21`。
4. **回归测试**：
   - 新增 `frontend_tests/test_goal939_voice_sdk_timeout_and_ui_e2e.py`（9 项用例覆盖 P1-1、P2-1、P2-3、P2-4 与安全脱敏）；
   - 同步更新 `backend/tests/test_goal863_no_jargon_and_manifest_guard.py` 与 `frontend_tests/test_goal863_anti_stall_and_status_e2e.py`（因 P2-3 移除重复的 `quick-wake-assistant`）。

## 3. 诊断日志与再出现时排查方法
- 检索 `[kids-island][voice-diag]`：
  - `sdk_script_timeout`：检查 `timeoutMs`、`loadMs`，排查外网/代理加载 `/_supai/sdk.js` 慢的原因；
  - `sdk_late_loaded` / `sdk_late_recovered`：确认慢加载脚本最终到达并已自动切换回 SDK 接管；
  - `legacy_ws_blocked_wait_sdk`：确认托管站已拦截旧 WS 绕路，未产生 1008；
  - `voice_ws_error`：若仍见服务端拒绝，检查 `code` 与 `closeCode`。
- 浏览器控制台查看 `window.__kidsIsland.getState().voiceDiag`（核对 `sdkStatus`、`voiceOwned`、`sdkScriptPending`、`sdkLateRecovered`、`sdkLoadMs`、`voiceCallStatus`）。
