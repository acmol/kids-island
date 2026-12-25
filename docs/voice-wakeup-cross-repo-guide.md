# 小小AI启蒙岛 · 语音通话与唤醒跨仓联调防踩坑规范（#707/#812/#837/#847 深度复盘）

> **目标编号**：`#878`（2026-12-25）
> **适用仓库**：`acmol/kids-island`（与同路主平台 `acmol/supai` `site-sdk.js` / 托管站点运行时跨仓联调）
> **性质**：长期有效仓库工程规范（所有涉及语音、音频、SDK 桥接、状态条、发布打包的 PR 必须遵守并受自动化门禁保护）

---

## 一、近 14 天 4 次重复故障全链路复盘矩阵

| 故障目标 | 发生时间 (UTC) | 站点侧引入 Commit & PR | 故障表象 | 真实根因与跨仓契约脱节 | 修复 Commit & 后续加固 |
|---|---|---|---|---|---|
| **#707** | 2026-12-19 10:17Z | `fb07b7eb` (12-16) → `00d68ffc` (PR #10) → `1743d565` (PR #13) | 语音通话中站点自带常规语音与 AI 语音双路打架并回采进 ASR；沙箱 iframe「听波波示范」无声 | `SupaiSiteSDK` 常开通话通道与本地 `SubtitleTrack` / 20s 卡壳播报无统一发言权仲裁；`sandbox="allow-scripts"` iframe 内 `speechSynthesis` 被静音拦截 | PR #14 (`114975ed`)、PR #16 (`fd1a8bf1`)；`#745` (`061e8827`) 引入 `UplinkGate`；`#821` (`df08cdc9`) 落地单一 `AudioArbiter`（用户 > AI > 本地） |
| **#812** | 2026-12-23 04:57Z | `1743d565` (PR #13) + `00d68ffc` (PR #10) | SDK 建连或麦克风拒权失败时，顶部按钮仍误显绿灯「实时通话中」 | `supai-sdk-bridge.js` `.catch(() => {})` 静默吞错；`voice-call-client.js` 在 `window.__kidsSupaiSdkVoiceOwned` 分支无视返回结果硬写 `status="connected"`；`app.js` 漏映射 `state==="error"` | PR #43 (`f31de57b`，上线 v38) |
| **#837** | 2026-12-24 04:18Z | `6b02246a` (PR #11) + `1743d565` (PR #13) + 过期 `docs/deploy-testenv.md` | 手机打开 v39 既没声音也听不到说话（双 403 + `Permissions-Policy: microphone=()`） | Task #2408 发布 v39 时误用 `--mode compat` 剥空 4 permissions / 4 `platform_scopes` / `agent`（5,093B vs v38 18,341B）；前端遇到 403 / `policy-blocked` 仍保留绿灯「通话开」 | PR #45 (`3624e206`，上线 v40)，引入 `validate_release_manifest()` 与 `tools/verify_site_release.py` |
| **#847** | 2026-12-24 15:20Z | `fb07b7eb` (12-16) + `df08cdc9` (`#821`) + 跨仓 Android WebView 链路 | v41 权限正常但 Android App WebView 真机仍无声且收不到说话 | 站点侧：`audio.js` 依赖 `speechSynthesis` 在 WebView 缺失/0 语音包时跑假定时器并经 `uplinkGate` 锁死上行麦；WS 慢连（16.2s）与 0 帧收音（`bytes_in=0`）时顶部按钮仍绿灯「通话中」。主平台侧：WebView 无 WS 直连桥、丢手势、`audio_diag` 漏报（另立 `#861`/`#867`） | PR #50 (`ef6c8804`，上线 v42) 补齐 `/api/tts` 兜底与慢连/0帧诊断；`#863` (`d818aeff`) / `#864` (`17e1304b`) 去黑话、非阻塞冷启动与防哑火状态条 |

### 4 次重复故障暴露的 4 类共性系统问题

1. **假绿灯与静默吞错反复回潮**：每引入一条新链路（SDK 接管、403/策略拦截、WebView 空壳 TTS、慢连/0 帧），只要存在 `.catch(() => {})` 或回退静默分支，界面就会把“失败/哑火”伪装成“通话中/准备就绪”。
2. **双模块状态机契约容易漂移**：`SupaiSdkBridge`、`VoiceCallClient`、`VoiceCompanion`、`AudioArbiter`、`AssistantStatusStore` 各自维护一套状态字面量；此前 `CONNECTED_VOICE_STATES`（含 `user_speaking`/`user-speaking`）与 `SDK_CONNECTED_STATES`（缺失二者）已发生真实漂移，且 `init()` 在 `loading` 态直接提前返回导致并发唤醒穿透并双开 WS。
3. **发布打包与上线核验曾只守一半**：`#837` 补齐了 zip 与 `site_permissions_view` 4 项硬件权限校验，但未将 `get_site` 返回的 `platform_scopes` / `approved_platform_scopes` / `has_agent` / `voice_default_on` / `dropped_*` / `tier=private` 与匿名 `HTTP 302` 纳入同一只读硬守卫；且 `docs/deploy-testenv.md` 残留过时的 `test.simishu.ai` / `acquire_test_env` 操作说明。
4. **单仓 mock 通过不等于跨仓真链路打通**：主平台 `acmol/supai`（`site-sdk.js`、站点代理、常驻助手 Task 唤醒、Android WebView 桥）与 `acmol/kids-island` 分属两个仓库和两条发版节奏；主平台侧改动未部署前，站点侧无法单靠本地 mock 验证跨仓唤醒闭环（如线上 `get_binding` 状态须结合主平台 `#861` 部署状态实查并如实标注）。

---

## 二、站点侧必须死守的 6 条硬契约（防复发红线）

### 1. SDK 初始化与唤醒合并契约（严禁并发双开 WS / 抢麦）
- `SupaiSdkBridge.init()` 必须共享在途 `_initPromise`：在冷启动慢加载（`status === "loading"`）期间，用户触发 `wakeAssistant()` 或文字兜底唤醒时，必须等待同一在途 Promise 落地并确定 `window.__kidsSupaiSdkVoiceOwned`，**严禁提前返回导致穿透回退到 `VoiceCallClient` / `VoiceCompanion` 并发抢麦与双开 `/_supai/voice-call/ws`**。
- `SupaiSdkBridge.init()` 从 403 恢复为 200 时必须清零旧 `permission-403` 错误态；发生 403 时必须同步发射 `onVoiceState` 错误事件。
- `setVoiceEnabled(true)` 任意失败分支（返回 `ok: false`、未进入活跃态、抛异常）都必须**立即调用 `_stopHealthMonitor()`** 回收轮询定时器，并通过 `_emitVoiceHealthUpdate()` 统一发射完整状态。

### 2. 语音活跃态集合与打断零叠音契约
- `frontend/js/supai-sdk-bridge.js` 的 `CONNECTED_VOICE_STATES` 与 `frontend/js/voice-call-client.js` 的 `SDK_CONNECTED_STATES` **必须 100% 字节集合一致**（均包含 `listening`、`connected`、`speaking`、`thinking`、`muted`、`user_speaking`、`user-speaking`），由单测 `test_goal878_sdk_and_voice_call_connected_state_sets_strictly_aligned` 强制锁定。
- 收到 `user_speaking` / `user-speaking`（即使省略 `active`）或 `onLocalSpeechInterrupt` 时：顶部按钮必须保持 `connected`（「通话中」），绝不误降级为 `standby`；同时 `AudioArbiter` 必须毫秒级停止全部本地非 AI 播报，满足 `activeSpeakerCount <= 1` 且 `overlapViolations === 0`。

### 3. 零假绿灯、零静默失败与 Android WebView TTS 兜底契约
- 仅在 SDK 真实处于活跃态且无 `error`/`micError`/`audioSuspended`/`uplinkStalled`/`slowConnect` 时，顶部按钮才允许绿灯「通话中」（`aria-pressed="true"`）。
- `frontend/js/audio.js` 在 Android WebView 无 `speechSynthesis` / 0 语音包或 `speechSynthesis.onerror`（非 `canceled`/`interrupted`）时：
  - 若 `platformTtsEnabled=true`，自动走 `POST /api/tts` 播放真实 WAV；
  - 若 `platformTtsEnabled=false` 或 `/api/tts` 失败，**0 延迟调用 `_handleTtsUnavailable()`** 立即释放 `uplinkGate` 并展示「朗读暂不可用（可看字幕）」，严禁静默吞错或跑假定时器锁死麦克风。
- 面向用户的可见文案与错误详情严禁出现技术黑话（`智能语音协调中`、`协调中`、`同路平台 SDK`、`Permissions-Policy`、`HTTP 403`、`待平台 #699`、`目标 #699`、`（0帧）`、`音频引擎` 等），由全站 23 套模板 + `frontend/` 静态门禁与双视口 Playwright 断言双重守护。
- 错误文案严禁以 `innerHTML` 渲染，必须经 `stripJargonForUser()` / `sanitizeDiagText()` 脱敏，严禁泄露 `Bearer`、`x-supai-token`、`supai_session`、`parent_token`、`cookie` 等凭据。

### 4. 非阻塞冷启动与双视口文字兜底契约
- `boot()` 必须在 `/api/courses` 与 `/api/profiles` 就绪后立即解除 `#boot-overlay`（`data-ready="true"`），严禁同步 `await` 站点助手唤醒阻塞首屏选课与游玩；
- 手机端（390×844）不得新增常驻占用主内容区的横幅，状态胶囊融入底部 `#subtitle-rail`，诊断面板采用点击展开浮层；
- 无论语音通道处于 403、拒麦、慢连还是断开态，右下角打字输入（`talk-input` / `talk-send`）与高频快捷按钮在 1024×768 与 390×844 双视口下必须 100% 可用且即时回显 `你说：...`。

### 5. 私有站点发布与防丢权硬门禁
- 打包正式站必须使用默认安全命令（**严禁使用 `--mode compat`**）：
  ```bash
  python3 tools/build_site_zip.py --image ghcr.io/acmol/kids-island-backend:<完整commit_sha> --out /tmp/kids-site.zip
  python3 tools/verify_site_release.py --zip /tmp/kids-site.zip
  ```
- 发布上线后**必须**执行全量只读核查（覆盖 4 permissions、4 `platform_scopes` + `approved_platform_scopes` + `my_scopes`、`has_agent` / `voice_default_on` / `system_prompt_length <= 4000`、`dropped_*` 全空、`tier=private`、`KIDS_DB=/data/kids.db`、`Permissions-Policy: microphone=(self)` 与匿名访问 `HTTP 302`）：
  ```bash
  python3 tools/verify_site_release.py \
    --zip /tmp/kids-site.zip \
    --site-json /tmp/live-get-site.json \
    --scopes-json /tmp/live-my-scopes.json \
    --permissions-json /tmp/live-permissions.json \
    --permissions-policy "camera=(), microphone=(self), geolocation=(), payment=(), usb=(), display-capture=()" \
    --anon-http-status 302
  ```
- 每次修改 `frontend/js/*` 核心语音/SDK 文件必须同步递增 `frontend/sw.js` 缓存版本号，确保 PWA 立即失效旧脚本。

### 6. 测试环境与跨仓操作硬边界
- 本项目（小小AI启蒙岛）测试环境 = 启蒙岛自有永久站 `https://kids-island.tonglu.ai/`（保持 `tier=private`、`/data/kids.db` 完好、永不删除）；
- **严禁使用同路平台测试环境 `test.simishu.ai`，严禁调用 `acquire_test_env`**；
- **严禁重启或擅自修改同路主平台 `acmol/supai`**；如复核发现主平台侧未部署修复（例如 `get_binding` 仍返回 `enabled: false, binding: null` 或需 `#861`/`#865` 主平台发版生效），须在交付报告显式标注「待主平台部署生效」并交主控统筹。

---

## 三、再出现无声/唤醒失败时怎么查（可观测排障顺序）

1. **先查平台只读快照（10 秒排除丢权与私有态回归）**：
   - 调 `get_site` + `site_permissions_view` + `my_scopes` + `curl -sSI https://kids-island.tonglu.ai/`，直接喂给 `tools/verify_site_release.py --site-json ... --scopes-json ... --permissions-json ... --anon-http-status 302`。
   - 同步查 `get_binding` 确认站点助手 Task 是否已绑定且处于活跃态（若返回 `binding: null` 或 `enabled: false`，优先排查主平台侧 `#861` 部署状态与站点打开会话，不要盲改启蒙岛前端）。
2. **再查前端脱敏诊断快照与日志关键字**：
   - 在浏览器控制台读取 `window.__kidsIsland.getState()`（重点看 `supaiSdk`、`voiceCall`、`assistantStatus`、`audioArbiter`、`uplinkGate`、`subtitle`）；
   - 检索日志前缀：
     - `[kids-island][voice-diag]`：`sdk_init_ok` / `sdk_init_failed` / `voice_connect_slow` / `voice_uplink_zero` / `voice_audio_suspended` / `tts_unavailable` / `platform_tts_playing`；
     - `[kids-island][voice-sdk]`：`onVoiceState error` / `startVoice failed result` / `startVoice rejected`；
     - `[kids-island][assistant-diag]`：`assistant_waking` / `error` / `event`；
     - `[kids-island][uplink-gate]`：`paused` / `resumed`；
     - `[kids-island][audio-arbiter]`：`interrupted local speech` / `watchdog rescued stuck local speech`。
3. **跨仓端到端活体回归**：
   - 启蒙岛站点发版后，由主平台侧运行 `scripts/site_voice_e2e_probe.py` 验证真登录态打开 + 站点助手 Task 真唤醒反查 + 真人声 WAV 往返闭环。
