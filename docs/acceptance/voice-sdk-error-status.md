# 目标 #812 验收文档：修复前端语音开关在 SDK 建连/麦克风失败时误显“实时通话中”

## 验收范围
1. **`frontend/js/supai-sdk-bridge.js`**：
   - `setVoiceEnabled(true)` 不再静默 `.catch(() => {})` 吞掉 `sdk.startVoice` 异常，而是按错误类型归类（`denied` / `policy-blocked` / `no-device` / `mic-error` / `connect-failed`），更新状态为 `voiceState: "error"`、`voiceActive: false`，发出结构化 `onVoiceState` 错误事件与 `[kids-island][voice-sdk]` 诊断日志，并返回 `{ ok: false, error, errorCode, micError, detail, ... }`。
   - `sdk.startVoice` 未抛异常但返回 `{ ok: false }`、内部发出 `state: "error"` 或未进入真实活跃态时，同样返回失败结果，绝不假报成功。
2. **`frontend/js/voice-call-client.js` & `frontend/js/voice.js`**：
   - 在 `window.__kidsSupaiSdkVoiceOwned === true` 接管模式下，`setEnabled(true)` 与 `connect()` 均通过 `mapSdkVoiceStateToCallState` / `applySdkVoiceState` 对照 SDK 真实状态；仅在 SDK 真实进入 `listening` / `connected` / `speaking` / `thinking` / `muted` 时才显示 `connected` 与“与波波实时通话中（同路平台 SDK）”。
   - 在启动失败或 SDK 发出 `error`（含 `micError: true` / `NotAllowedError`）时，如实呈现 `denied` 或 `error` 状态、`active: false` 与可读中文提示；点击开关处于 `denied` / `error` / `standby` 时直接重试开启，不误触发“已关闭”。
   - `VoiceCompanion.probeAndConnect` 同步读取 SDK 真实状态，避免失败时误置 `tonglu_vcall` 导致错误静音常规旁白。
3. **`frontend/app.js` & `frontend/styles.css`**：
   - `SupaiSdkBridge` 的 `onVoiceState` 回调将 `vs.state === "error"`（区分 `micError`/`NotAllowedError` 与通用建连错误）准确映射为 `denied` / `error` 态，不再降级为 `standby`。
   - 既有右上角「波波语音通话开关」按钮区分 `denied`（“麦离线”）、`error`（“已离线”）、`connecting`（“准备中”）、`connected`（“通话中”）、`disabled`（“已关麦”）与对应红/绿/灰视觉状态（全部复用首屏字体分片 `kids-shell.woff2` 字符，零首屏弱网额外字节开销），不新增手机端常驻占屏条。
   - 点击通话开关与对话层常开通话开关失败时，toast 与 `title` 如实展示失败/拒权提示，绝不误显“与波波实时通话中”。
4. **安全与 XSS 校验**：
   - SDK 错误文案与 `vs.detail` 均仅通过 `textContent` 与属性（`title`）渲染，注入 `<img src=x onerror=...>` / `<svg onload=...>` 零脚本执行、零凭据泄露。
5. **双视口真实浏览器回归与零回归门禁**：
   - 无头 Chromium 双视口（`390×844` 手机端 + `1024×768` iPad 横屏）验证 `getUserMedia` 抛 `NotAllowedError`、SDK 异步 `state: "error"` 与正常建连/关麦/重连，均满足 `0 console error`、`0 pageerror`、`0 横向溢出`。
   - 全量后端测试、前端测试与 `tools/build_templates.py --check` 零回归；不触碰 `/data/kids.db`。

## 自动化测试
- `frontend_tests/test_goal812_voice_sdk_error_status.py`
- `python3 tools/build_templates.py --check`
- `python3 -m pytest backend/tests`
- `python3 -m pytest frontend_tests`
