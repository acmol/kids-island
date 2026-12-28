# 目标 #977 设计记录：修复启蒙岛 v66 活体巡检 5 项体验缺陷

## 1. 背景与来源
- 目标 `#975` / Task `#2858`（2026-12-28 午间 v66 `f1505544` 正式站活体巡检报告 `awxxy7kumkpdtrwzvoevvu2lpcem5j6u`）捕获了 1 项 P1 语音重开交互缺陷与 4 项 P2 体验瑕疵。
- 属主已授权常规交互、视觉与文案细节由执行 Agent 自行拍板落地；严格遵守不新增手机端常驻行（核心约束 §8）、不破坏 `#962/#971/#972` 防线与首屏 154KB 预算红线。

## 2. 5 项修复设计决策

1. **P1-2（`#btn-call` 从 `disabled` 单击一次建连 + 双键同步）**
   - `frontend/js/voice-call-client.js`：`readPreference()` / `savePreference()` 原子读写 `kids-island:call-enabled` 与 `kids-island:vcall-disabled` 双键；`disconnect("disabled")` 同步置 `enabled=false`；`toggle()` 将 `"disabled"` 纳入强制开启集合；`connect()` 在 `delegated_to_sdk` 且 `this.enabled` 为真时直接调用 `window.__kidsSupaiSdk.setVoiceEnabled(true)`，消除卡在 `standby` 的二次点击根因。
   - `frontend/js/supai-sdk-bridge.js`：`setVoiceEnabled(true)` 在调用 `sdk.startVoice({ explicit: true })` 前立即清零 `voiceExplicitOff = false`，并尊重同步返回的 `res.state` / `res.pending`。
   - `frontend/app.js`：`#btn-call` 点击处理器先判断 `wantEnable`，仅当用户显式关麦（`!wantEnable`）才调用 `state.voice.setUserCallEnabled(false)`，绝不在用户开启通话时把 `kids-island:vcall-disabled` 写回 `"1"`；模板内 `voice.request_call` 同步清除双标记；挂断与 `#972` 零站点助手消息外发防线 100% 保持。

2. **P2-2（手机端 `w01-science-lab` 右下胶囊零遮挡）**
   - `templates_src/kit.js`：关麦态胶囊文案精简为 `"已关麦·重开"`（宽 ~82px，保留完整 `title`/`aria-label`）。
   - `templates_src/science_lab.src.html`：对非 `phys-mode` 窄屏允许 `.lab-bar` / `.lab-actions` 在超出宽度时安全换行，并略收紧 440px 以下 `.lbtn` 横向内边距，使 4 键刷牙实验在 390×844 保持单行（高 ~28px ≤ 44px）且与胶囊零重叠，同时保持 `body.phys-mode`（`#960` 契约）单行不退化。

3. **P2-3（关麦态底部字幕语义一致）**
   - `frontend/js/assistant-status.js`：`syncFromSources()` 新增显式关麦态优先分支，状态胶囊展示 `"自动语音播报"` 及清晰的本地自动语音说明，不再在关麦态展示 `"正在叫醒小助手…"` 或 `"小助手准备好了"`。
   - `frontend/app.js`：`startAssistantWarmup()` 在显式关麦态跳过 `markWaking("正在叫醒小助手…")`。
   - `frontend/js/platform-tts.js`：加载态文案由 `"正在准备语音…"` 调整为 `"自动语音加载中…"`。

4. **P2-4（课程舞台顶栏返回首页入口，零新增常驻行）**
   - 复用现有顶栏 `.brand` 升级为语义化 `<button id="btn-home" class="brand brand-home-btn" data-testid="btn-home">`（遵守核心约束 §8），进课态（`data-stage-kind !== "companion"`）自动展示高辨识度「← 首页」徽标，桌面与手机端热区均 ≥44×44px，点击直达首页每日三关与错题小怪兽。

5. **P2-5（无麦错误 toast 避让家长看板保存状态 + `parent_token` Cookie 兼容）**
   - 弹层状态同步到 `body.dataset.openLayer` 与 `body.parent-open`；将 `#toast` 固定至顶部安全区（`top: max(12px, env(safe-area-inset-top)); z-index: 82; pointer-events: none`）；家长看板打开时将平台 SDK 注入的右下角语音错误浮层压低于 `.layer`（`z-index: 50 !important; pointer-events: none !important`）并为 `.parent-body` 增加底部安全留白，保证保存状态零遮挡。
   - `backend/app/main.py`：`POST /api/parent/unlock` 额外下发 `HttpOnly` + `SameSite=Lax` + `Path=/api/parent` 的 `kids_parent_token` Cookie；`parent_guard` 支持 `X-Parent-Token Header → HttpOnly Cookie → parent_token Query` 三级兼容；前端保留现有 Header + Query 兜底，确保反向代理下零回归且兼容未来网关收紧 query 令牌。
