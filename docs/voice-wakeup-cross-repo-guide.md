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

---

## 四、二期深度复盘（#944）：为何 #878 之后仍漏出 #939？

> **触发背景**：2026-12-26 晚间启蒙岛核心主路径活体巡检（`#934` / Task `#2700`）在线上正式站 v56（`ed80217`）实测捕获 **#939**（慢网 `/_supai/sdk.js` 8s 超时回退旧 WS `hello` 握手帧致服务端返回 `{"type":"error","code":"bad_frame"}` + `closeCode: 1008` 哑火，并伴随 P2-1/P2-3/P2-4 三项语音 UI 状态与排版缺陷）。近 14 天 `voice_site_wakeup` 域故障累计达 5 次（`#707` / `#812` / `#837` / `#847` / `#939`），触发二期反思目标 `#944`。

### 4.1 #939 引入链与时间线（精确 commit 核验）

| 缺陷项 | 引入 Commit & PR | 引入时间 | 首次实测捕获 | 为何逃过 #878 护栏 |
|---|---|---|---|---|
| **P1-1a：废弃直连 WS `hello` 握手帧**（`voice-call-client.js:525`）与**同构兄弟分支**（`voice.js:185`） | `00d68ffc` (PR #10) & `6b02246a`/`1743d565` (PR #11/#13) | 2026-12-19 14:43~17:29 +08:00 | `#934` (2026-12-26 13:11Z) → `#939` | `#878` 全部 E2E 通过 `page.add_init_script()` 预注入 `window.SupaiSiteSDK`，从未走过真实 `<script src="/_supai/sdk.js">` 慢加载或失败回退路径，且未对全仓旧 `hello` 握手帧立静态禁令 |
| **P1-1b：`loadPlatformSdkScript()` 8000ms 硬超时不可逆降级**（`supai-sdk-bridge.js:332`）及**同构 `existing` 死脚本重试挂起**（`supai-sdk-bridge.js:314-320`） | `17e1304b` (PR #57 `#864`) + `1743d565` (PR #13) | 2026-12-25 10:44 +08:00（早于 `#878` 仅 5 小时） | `#934` (2026-12-26 13:11Z) & `#944` 实验复现 | `#878` 只测试了 `sdk.init()` 内部延迟 750ms 的重入合并，未注入 `/_supai/sdk.js` 网络层慢网/503 故障；`settled=true` 丢弃迟到 `onload` 且失败后未移除 `<script data-supai-sdk="1">` 致二次 `init()` 永久挂起 |
| **P2-4：`standby` 未连上 WS 前顶栏 `#btn-call` 误呈绿色「通话开」** | `00d68ffc` (PR #10) → `ef6c8804` (PR #50 `#847`) | 2026-12-19 14:43 +08:00 | `#934` 截图 01/02 | `#878`/`#837` 只断言了 `error` / `denied` 态不亮绿灯，漏测了默认初始与 `standby` 态（`index.html:48` 静态硬编码 `call-btn on` + `app.js:522,541` 未排除 `standby` 且 `else` 兜底「通话开」） |
| **P2-3：`#talk-layer` 出现两个重复「重新叫醒小助手」按钮** | `d818aeff` (PR #56 `#863`) | 2026-12-25 09:31 +08:00 | `#934` 截图 09 | `#863` 单测只断言了两个 `data-testid` 存在，没有「同一弹窗内可见按钮不得重复文案/重复动作」的 DOM 契约测试 |
| **P2-1：390×844 报错态 `#subtitle-rail` 胶囊被截断成 `● 未..`** | `d818aeff` (PR #56 `#863`) | 2026-12-25 09:31 +08:00 | `#934` 截图 06/07 | 传统 `assert_layout()` 仅检 `documentElement.scrollWidth <= innerWidth`；因 `.subtitle-meta` 设了 `overflow: hidden; flex-wrap: nowrap` 且 `.assistant-pill-label` 设了 `text-overflow: ellipsis`，截断不会产生水平滚动条（实测 `metaScrollWidth == metaClientWidth == 272`，但 `#assistant-status-label` 自身 `scrollWidth 66 > clientWidth 48`） |

### 4.2 全仓同构盲区排查矩阵（#944 地毯式审计结果）

| 序号 | 文件与位置 | 同构隐患详情 | 处理归属 | 自动化守卫规则 |
|---|---|---|---|---|
| 1 | `frontend/js/voice.js:162-229` | 与 `voice-call-client.js:525` 完全同构：残留缺少 `tts.formats` 的旧 `{type:"hello", ticket, audio}` 帧直连 `/_supai/voice-call/ws`，且 `ws.onopen` 不等 `ready` 即硬置 `callActive=true; mode="tonglu_vcall"` 假绿灯；SDK 未接管时双开两条 WS 一起触发 `1008 bad_frame` | `hello` 握手补 `tts.formats` 由 `#939` (PR #70) 并行处理；`ws.onopen` 假绿灯为 PR #70 仍遗漏的同构盲区，由 `#944` `V1` 守卫建档锁定待 PR #70 合入后清零（零文件冲突） | `V1_NO_LEGACY_WS_HELLO_HANDSHAKE` + `test_goal944_voice_wakeup_contract_v2_e2e.py` |
| 2 | `frontend/js/voice-call-client.js:525` | 生产直连 `/_supai/voice-call/ws` 发送旧版 `{type:"hello", ticket, client_id, profile_id, caps}` 握手帧 | `#939` 并行修复（`#944` 仅保留 `window.__kidsCallMock` 隔离校验并建基线记账，避免并行冲突） | `V1_NO_LEGACY_WS_HELLO_HANDSHAKE` |
| 3 | `frontend/js/supai-sdk-bridge.js:314-335` | ① `332` 行 8000ms 硬超时不可逆降级；② `314-320` 行 `if (existing)` 同构盲区：首次 503/失败后未移除死 `<script data-supai-sdk="1">` 且无超时兜底，后续 `init()` 永久挂起 | `#939` 并行修复 `loadPlatformSdkScript`（`#944` 建双项基线追踪并在 `--strict-no-debt` 与 E2E 中固化验证） | `V2_SDK_SCRIPT_LOAD_RESILIENT` |
| 4 | `frontend/index.html:48,54` & `frontend/app.js:522,541` | `standby` 未连上 WS 前即呈现绿色 `on` + `aria-pressed="true"` + 「通话开」 | `#939` 并行修复 P2-4 | `V3_NO_STANDBY_FAKE_GREEN_CALL_BUTTON` + E2E `audit_standby_call_button` |
| 5 | `frontend/index.html:250,258` | `#talk-layer` 同时存在 `#btn-talk-wake` 与 `quick-wake-assistant` 两个「重新叫醒小助手」按钮 | `#939` 并行修复 P2-3 | `V4_NO_DUPLICATE_WAKE_BUTTON_TALK_LAYER` + E2E `audit_talk_layer_unique_buttons` |
| 6 | `frontend/styles.css:784,807,1897` | 640px 手机端 `.subtitle-meta` 单行 `nowrap` + 5 胶囊同行挤压将 `#assistant-status-label` 截断 | `#939` 并行修复 P2-1 | `V5_SUBTITLE_RAIL_MOBILE_NO_CLIP_STATIC` + E2E `audit_subtitle_rail_no_truncation` |

---

## 五、二期新增 3 条防复发硬契约（第 7～9 条）

### 7. 废弃直连 WS `hello` 协议永久禁令与防假绿灯契约
- 托管站点生产环境下，同源实时语音通道 `/_supai/voice-call/ws` 应由官方 `SupaiSiteSDK`（`/_supai/sdk.js`）优先接管。
- 全仓 `frontend/` 严禁在生产直连 `/_supai/voice-call/ws` 路径残留缺少 `audio` 或 `tts.formats` 的废弃旧版 `{ type: "hello", ticket, ... }` 握手帧（仅允许隔离在 `window.__kidsCallMock` 本地测试桩内）；严禁在 `ws.onopen` 未收到服务端 `ready` 确认前将连接标为活跃绿灯（`callActive = true` / `tonglu_vcall`）。
- 由 CI 守卫 `python tools/check_voice_wakeup_guardrails.py`（规则 `V1`）强制拦截。

### 8. SDK 脚本加载可恢复与网络层故障注入契约
- `loadPlatformSdkScript()` 加载 `/_supai/sdk.js` 必须满足：① 即使慢网超过初始等待阈值，脚本迟到 `onload` 后仍可触发恢复接管，绝不可永久锁死 `unavailable`；② 失败或超时后的 `<script data-supai-sdk="1">` 必须清理/标记或复用带超时的在途 Promise，严禁第二次 `init()` 挂在死 `<script>` 节点上永久无响应。
- 涉及 SDK 唤醒的 E2E 测试不得全部依赖 `add_init_script()` 预注入 `window.SupaiSiteSDK`，必须包含经 `page.route("**/_supai/sdk.js*")` 真实延迟与失败故障注入的用例（见 `frontend_tests/test_goal944_voice_wakeup_contract_v2_e2e.py`）。

### 9. 语音 UI 语义真实性与 390×844 胶囊零截断契约
- **顶栏按钮语义**：`standby`（尚未真正连上 WS）态下，`#btn-call` 严禁带 `.on` 类、`aria-pressed="true"` 或显示「通话开」。
- **弹窗动作唯一性**：`#talk-layer` 弹窗内所有可见按钮严禁存在重复 `id` 或重复可见文案（杜绝双「重新叫醒小助手」）。
- **窄屏防胶囊内截断**：390×844 报错态（显示「未找到麦克风」/「需要允许麦克风」与「点我重试」时），不仅要满足整页零横向滚动，还必须逐胶囊校验 `#assistant-status-label` 等文字节点满足 `scrollWidth <= clientWidth + 2`、无越出 `.subtitle-meta` 边界且无胶囊互相重叠。

---

## 六、#865 语音探针（`site_voice_e2e_probe.py`）与冷启动窗口配合规范

针对 `#934` 活体巡检同时暴露的 **P1-1（慢网 8s 超时回退旧 WS `1008 bad_frame`）** 与 **P1-3（站点助手 Task `#2100` 从 `stop` 冷启动首句回复耗时 42.2s 超过 35s 探针窗口）**，跨仓执行 `#865` 真端到端活体探针时必须遵守以下配合规范：

1. **区分「热态探针」与「冷启动预热」**：
   - 在运行 `scripts/site_voice_e2e_probe.py` 注入真实中文 WAV 前，先通过平台只读 API 反查站点助手 Task 状态：若为 `stop`（冷态），应先完成一次打开站点会话并等待助手进入活跃态（或先预留 **≥ 60s** 冷启动预热窗口完成首轮唤醒），再开始 **35s** 音频往返计窗，避免把主平台 Agent 容器冷启动耗时误判为启蒙岛前端无声。
   - 若探针同时检验「冷启动端到端首句延迟」，应单独记录 `cold_start_ms` 与 `hot_roundtrip_ms` 两项指标，严禁混为一谈。
2. **明确区分三类 `tts_chunks=0` 根因的排障决策树**：
   - **看浏览器 WS 帧与 closeCode**：若出现 `{"type":"error","code":"bad_frame"}` + `closeCode: 1008`，属于**站点侧回退旧协议或 SDK 未接管**（排查 `supai-sdk-bridge.js` / `voice-call-client.js` / `voice.js` 与 `check_voice_wakeup_guardrails.py`）；
   - **看 `/_supai/sdk.js` 请求耗时与状态码**：若 `/_supai/sdk.js` 超过 8s 才返回 200 或首包 503，排查 `loadPlatformSdkScript()` 迟到接管与重试清理逻辑；
   - **看站点助手 Task 消息时间戳**：若 WS 正常建连、ASR 文本已投递给站点助手 Task 但模型/容器冷启动 >35s 才回复，属于**主平台侧冷启动性能（如 `#934` P1-3）**，须明确归因并走主平台预唤醒优化，不要盲改启蒙岛前端。
3. **测试环境与数据零污染铁律重申**：
   - 任何时候跑启蒙岛测试或 `#865` 探针，**目标站只能是 `https://kids-island.tonglu.ai/`**；**严禁使用 `test.simishu.ai` 或调用 `acquire_test_env`**，严禁重启同路主平台；任何试玩写入必须使用临时测试档并在测后清理，保证 `/data/kids.db` 属主正式档 `id=1` 零污染。

---

## 七、三期深度复盘（#949）：为何 #878/#944 与 7/7 探针仍漏出 #947？

> **触发背景**：在 `#878`（一期反思）与 `#944`（二期反思，2026-12-26 16:04Z 闭环）均已完成、且 `#865` 语音探针持续 **7/7 全绿**的情况下，2026-12-26 22:03Z（2026-12-27 06:03 CST）在属主真实设备（`HUAWEI SCA-AL00`，Android 16 / `SupaiApp/0.6.40-call` / `apk-v53`）上仍爆发严重故障 **#947**（第 1 轮收到「你好呀。」后，22:04:21.09Z 起持续 67.3 秒后端 0 字节上行收音，且属主完全听不到助手回复声音）。近 14 天 `voice_site_wakeup` 域累计故障达 **6 次**（`#707/#812/#837/#847/#939/#947`），触发三期反思 `#949`。

### 7.1 三维度结构性盲区对比（为何 7/7 探针全绿仍掩盖真实体验归零）

| 维度 | 线上真实设备现场（`#947` 22:03–22:05Z） | `#865` 无头探针（`probe-result.json` 7/7 绿）与 `#878/#944` 已有测试 | 结构性盲区本质 |
|---|---|---|---|
| **维度一：真实设备 / Android WebView 原生桥 vs 无头 Chromium fake media stream** | `HUAWEI SCA-AL00` Android APK WebView 走 `capture_mode="native_audio_record"` + `ws_transport="direct_ws_bridge"` + `tts_format="adpcm_ima"`；切后台时 APK `DirectPostBridge` 触发 `SupaiNativeAudio` `mic_stopped("activity_pause")` 停掉原生 `AudioRecord` | 无头桌面 Chromium 始终走 `androidWebView: false`、`captureMode: "worklet"`、`wsTransport: "native_ws"`、`ttsFormat: "pcm_s16le"`，麦克风为 `--use-fake-device-for-media-stream` 永不断流的合成轨，且 `--autoplay-policy=no-user-gesture-required` 让 `AudioContext` 永远 `running` | 无头探针压根未经过 `SupaiNativeAudio` 原生采音桥、ADPCM 解码路径与严苛 autoplay / `AudioContext suspended` 恢复路径 |
| **维度二：长对话中途断流 / 切后台 / 半双工切换 vs 单轮短探针** | 第 1 轮（`22:04:09–22:04:19Z`）满速 32,000 B/s 正常；`22:04:21.09Z` 短暂 `visibilitychange(hidden -> visible)`（仅 1.005 秒）后 `trackReadyState` 永久变 `"ended"`、上行帧停留在 280 帧不再增长；`site-sdk.js` 仅在开场查 `uplinkFrames === 0`，启蒙岛 `_pollVoiceHealth()` 同样只查 `uplinkFrames === 0`，两者一起把后续 67.3 秒彻底漏掉 | 探针只发单轮 `zh_loopback_turn.wav` 拿回 1 段回复就结束，从未模拟通话中途 `visibilitychange` / `mic_stopped` / `track.onended` / `uplinkFrames` 停涨，也未验证本地播报 `onended` 丢失后半双工 `UplinkGate` 静音门控是否能被看门狗超时释放 | 「开场能通（第 1 轮 OK）」≠「全程在线（第 2..N 轮不死）」；所有既有看门狗只防“开场 0 帧”，不防“中途死亡” |
| **维度三：跨仓契约漂移（主平台 SDK/APK ↔ 启蒙岛桥接与状态机）** | 主平台 `site-sdk.js` 在 `AudioContext.state === "suspended"` 下仍继续调 `source.start(at)` 并上报 `client_timing (play_delay_ms=84, jitter_lead_ms=80)` 误导服务端以为已出声；APK `onPause` 停麦后 `onResume` 未发 `activity_resumed`；启蒙岛 `voice.js` 仍残留 `#944` 遗留的 `ws.onopen` 假绿灯与 `401` 错归 `local_fallback`；同时启蒙岛首屏静态外壳已涨至 149.8 KB 紧逼 160 KB 红线（`#947` PR #72 甚至被迫删注释腾字节） | 两仓各自 mock 对方协议边界：主平台单测不验证启蒙岛状态条消费字段，启蒙岛 E2E 仅用手工 stub 对象；首屏 160 KB 预算只放在 15 分钟 Playwright E2E 里事后报错，缺少 1 秒级静态前置预算守卫 | 跨仓协议字段与状态语义缺少机器可读的契约守卫，导致“前端报绿、服务端收假 timing、用户听不到声音”三方失真 |

### 7.2 `#947` 引入 Commit 与全仓同构盲区收口清单

- **主平台侧引入 Commit（`#662` 核验）**：`51094521f33f41595155b686f4c477d162bf4fd6`（`acmol/supai` **PR #1464**，`feat(#867): Android APK 托管站语音通话接入原生 AudioRecord 16kHz 采音桥`，`2026-12-25 01:42:47Z` 合入，`2026-12-25 05:21:17Z` 随部署 `#178` / `apk-v46` 首次上线，严格早于 `2026-12-26 22:04Z` 案发）。主平台修复落于 `acmol/supai#1529`（APK `activity_resumed` + `site-sdk.js` 原生麦重连与 `midCallWatchdog` + `AudioContext suspended` 禁误报 + 服务端 `vcall.uplink_stalled`），启蒙岛运行时修复落于 `acmol/kids-island#72`（`_pollVoiceHealth()` 监测 `trackReadyState === "ended"` 与 `uplink_stalled_midcall` + `V7` 守卫）。
- **三期 `#949` 排查并收口的站点侧遗留同构盲区（与 PR `#72` 零冲突）**：
  1. **`frontend/js/voice.js` `ws.onopen` 假绿灯与缺少 `ready`/`error`/`bye` 帧处理**：`#944` 唯一遗留债务 `V1:ws_onopen_fake_live:frontend/js/voice.js` 已彻底收口——`ws.onopen` 仅置 `mode="connecting", callActive=false`，收到服务端 `ready` 帧才置 `tonglu_vcall / callActive=true`，收到 `error` 帧立即关连并转 `voice_error`。
  2. **`frontend/js/voice.js` HTTP `401` 鉴权失效错归 `local_fallback`**：`probeAndConnect()` 与 `_connectTongluVcall()` 现显式将 HTTP `401` 分类为 `mode="auth_expired"`（`fallbackReason="platform_http_401"`），将 `403` 分类为 `mode="voice_error"`，与 `supai-sdk-bridge.js` 保持一致。
  3. **`tools/voice_wakeup_baseline.json` 历史债务彻底归零**：9 项二期历史债务（8 项 `#939` + 1 项 `#939-followup`）全部清空归零，CI `backend-tests.yml` 已将二期守卫升级为 `--strict-no-debt` 严格零债务门禁。
  4. **首屏 160 KB 传输预算静态前置预警缺位**：实测首屏静态壳 gzip 已达 ~150 KB（叠加动态 API 仅余 <3 KB 空间），新增 `V9` 静态预算门禁在 1 秒内提前预警并硬拦截超标与违规静态 import。

---

## 八、三期新增 4 条防复发硬契约（第 10～13 条）

### 10. 通话全生命周期保活与中段断流零假绿灯契约
- 语音健康监控（`site-sdk.js` 与 `supai-sdk-bridge.js`）绝不得仅在开场检测 `uplinkFrames === 0`：通话进入 `uplinkFrames > 0` 后，必须持续监测 `trackReadyState === "ended"`、`uplink_stalled_midcall`（帧增量停滞）与 `diag.uplinkStalled`；发生 `activity_pause` 等可恢复暂停切回前台时必须自动恢复采音并同步 `AudioContext.resume()`；无法恢复时顶部按钮必须立即摘掉绿灯并切明确可恢复提示态。
- `frontend/js/voice.js` 必须遵守「先收到服务端 `ready` 再亮绿灯」原则，显式处理 `error`/`bye` 帧与 HTTP `401 -> auth_expired`，由 `tools/check_voice_wakeup_v3_guardrails.py` 规则 `V8` 永久锁定。

### 11. 首屏 160 KB 弱网传输静态前置预算契约
- 任何涉及 `frontend/index.html`、`frontend/styles.css`、`frontend/app.js` 及其顶层静态 import 闭包的改动，必须通过 `tools/check_voice_wakeup_v3_guardrails.py` 规则 `V9`：
  - 静态外壳 gzip 线上传输硬上限 **`154 KB`**（为首屏动态 API 预留 ≥ 6 KB，确保真实 1 Mbps 首屏严格 `< 160 KB`）；
  - 达到 **`148 KB`** 时立即输出 `[WARN]` 预警与 Top 文件体积占比；
  - 严禁首屏静态 import 懒加载按需模块（`speak-voice-router.js`、`game-finish-bridge.js`、`sdk-context.js`、`platform-tts.js`、`parent-report.js`）。

### 12. 半双工静音门控看门狗自愈与配对释放契约
- `AudioArbiter` 必须对每一次本地播报挂接强超时看门狗 `_watchdogTimer`，超时自动触发 `watchdog_timeout` → `_finalizeLocalSpeech` → `onLocalSpeechChange("end", ...)` 释放 `UplinkGate`，确保 `onended` 丢失时绝不永久静音上行麦；
- `UplinkGate.reconcile()` 在 `reasons.size === 0` 且底层 `actual === true` 时必须强制执行 `applyUplinkPause(false)`；`app.js` 对 `web_tts` 门控必须配对 `release` 且在 `pagehide` 兜底释放，由规则 `V10` 锁定。

### 13. 跨仓协议字段对齐与零基线债契约
- `SupaiSdkBridge`、`VoiceCallClient`、`VoiceCompanion` 与主平台 `site-sdk.js` 之间的状态集合（`CONNECTED_VOICE_STATES` / `SDK_CONNECTED_STATES`）、标准 `hello` 握手帧字段（`type/client_source/audio/tts.formats`）、诊断核心字段（`audioSuspended/ctxState/uplinkFrames/uplinkPaused`）以及降级态映射（`audioSuspended -> audio_suspended`、`uplinkStalled -> no_audio`、`slowConnect -> slow_connect`）受规则 `V11` 强校验；
- `tools/voice_wakeup_baseline.json` 必须保持 **0 条未清债务**（规则 `V12` + `check_voice_wakeup_guardrails.py --strict-no-debt`），杜绝“债表长期挂账沦为摆设”。

---

## 九、#865 探针升级矩阵与三期复盘验收检查清单

每次涉及语音通话 / `site-sdk.js` / Android WebView 原生桥 / 启蒙岛语音桥接的改动，除传统 7/7 活体探针外，必须逐项核对以下升级防线：
1. **单轮活体 → 中途切后台复音回归**：覆盖第 1 轮收音 → `visibilitychange(hidden)` + `mic_stopped("activity_pause")` → `visibilitychange(visible)`/`supai:activity-resumed` → 第 2 轮帧增量 `> 0` 且 `trackReadyState === "live"`（见主平台 `site_voice_e2e_probe.py` 新增 `midcall_uplink_resume` 检查与启蒙岛 `test_goal947_*` / `test_goal949_*`）；
2. **下行真出声校验（防 `AudioContext suspended` 假 timing）**：确认 `AudioContext.state === "running"` 且非 `running` 态严禁向服务端误报 `client_timing`；
3. **两级静态门禁必跑**：`python tools/check_voice_wakeup_guardrails.py --strict-no-debt` 与 `python tools/check_voice_wakeup_v3_guardrails.py`（均纳入 `.github/workflows/backend-tests.yml`）；
4. **首屏预算红线**：静态壳 wire `<= 154 KB` 且 `frontend_tests/test_lazy_loading_1mbps_e2e.py` 首屏 `< 160 KB` 通过；
5. **物理真机硬件路由边界如实留痕**：无头容器无法替代华为等真机实体麦克风/听筒硬件路由测试，发版后由真机复核时须重点核查 APK `SupaiSiteMic` `AudioManager` 路由与音量快照及 `vcall.uplink_stalled` 服务端日志。

---

## 十、四期深度复盘（#953）：为何 #949 后仍漏出 #950 及主干 E2E 竞态根治

> **触发背景**：三期反思 `#949`（`V8~V12`）刚落地数小时，2026-12-27 03:07 UTC 属主真机反馈 **#950**（开启通话/站点助手时下方文字提示与 Agent `say` 对不上，本地提示覆写下方字幕栏），`voice_site_wakeup` 域近 14 天故障升至 **7 次**（`#812/#837/#847/#939/#947/#950`）；同时主干巡检发现 `acmol/kids-island` 主干 `master@bf96098353`（Run `#52037410647`）及 PR `#74` 合入后 `master@9c0497fe16`（Run `#52056063651`）连续两次在 `test_goal949_voice_wakeup_contract_v3_e2e.py:174` 报 `AssertionError: assert 3 == 2`。

### 10.1 三期护栏漏出 `#950` 的根因与剩余边缘漏洞封堵
1. **前三期只守「音频/建连」，未守「字幕归属权」**：`V1~V12` 无任何规则约束 `#subtitle-text` DOM 单一受控写入入口或 `agentSayOnly` 单一真相源，且历史 `#917` 测试把“通话态静默覆写本地导语到字幕栏”当成了预期行为。
2. **PR `#74` 合入后全仓审计新发现并封堵的 3 处 `agentSayOnly` 边缘漏洞**：
   - `frontend/js/audio.js`：点读示范（`_startCoordinatedDemoPlayback`）、课程音频（`_playNarration`）与 `_fallbackTts` 在 `agentSayOnly=true` 时不再覆写 `this.state.source`，守住 `source === "agent_say"` 单一真相源；
   - `frontend/js/audio.js`：`clearSubtitle()` 同步清空 `this.state.last = null`，且 `replay()` 在 `agentSayOnly=true && source !== "agent_say"` 时禁止重播关通话前遗留的旧机器提示；
   - `frontend/js/assistant-status.js`：进入 `agentSayOnly` 清空态时同步清除非 `agent_say` 来源的旧 `assistantEcho`，消除诊断面板与底部字幕栏不一致。

### 10.2 主干 E2E 红灯 `assert 3 == 2` 根因与引入 Commit 核验
- **引入 Commit**：`53564f1ba7478c0b7cabcca92d14a85a89d78942`（PR `#73`，2026-12-26 23:38:29Z 合入）新增 `test_goal949_voice_wakeup_contract_v3_e2e.py`。
- **堆栈实锤根因**：该纯 `/js/voice.js` 协议用例打开完整首页 `page.goto("/")`，触发 `frontend/app.js` 后台 `boot() -> startAssistantWarmup()`（并发启动 `state.voice.start()` 与 `state.voiceCall.init()`）及 `installAuthFetchGuard()`。在劫持全局 `window.WebSocket = FakeWS` 期间，后台实例并发建链发出第 3/4 条 `hello` 帧并覆写全局 `lastWs`（致 `assert 3 == 2`），并在 401 阶段抢先置 `state.authExpired = true` 致后续测试请求被 `AUTH_BACKGROUND_POLL_RE` 拦截。
- **根治措施**：纯 `/js/voice.js` 协议测试改用无后台干扰的同源空白测试宿主（`/__test_voice_js_harness`）并按实例追踪 `FakeWS`（保留并加强全部断言）；同时在 `voice.js` 中将 `auth_expired_poll_suppressed` 正确归类为 `auth_expired`。

### 10.3 四期新增 3 条永久防复发契约（第 14～16 条，守卫 `V13~V17`）
- **14. 字幕 DOM 单一受控写入契约（`V13`）**：全仓 `frontend/` 与 `templates_src/` 除 `frontend/js/audio.js` 四个受控方法（`clearSubtitle` / `setAgentSay` / `speak` / `_startCoordinatedDemoPlayback`）外严禁任何文件直写 `#subtitle-text` / `subtitleText` / `subtitle-speaker`；`audio.js` 严禁对 `this.textEl` 使用 `innerHTML`，本地写入方法必须受 `!this.state.agentSayOnly` 门控。
- **15. `agentSayOnly` 单一真相源与通话态本地提示转交契约（`V14`、`V15`）**：通话开启态严格仅经 `setAgentSay()` 写字幕（含 `stripSayPrefix` + 16-bit `_isOlderEpoch` 乱序丢弃 + 双通道 `onStopPlayback` 透传），进入通话清空 `text/source/last` 与非 `agent_say` `assistantEcho`，音频通道严禁污染 `source === "agent_say"`；本地 `subtitle.speak` 严禁 `silent:true` 覆写字幕，必须经 `notifyMajorEvent(suggestedSpeech)` 转交 Agent。
- **16. 语音协议 E2E 隔离与四期守卫必跑契约（`V16`、`V17`）**：覆写全局 `window.WebSocket` 测试 `/js/voice.js` 的 E2E 严禁直接在不隔离后台 `app.js` 的完整首页 `/` 上竞态执行；CI `backend-tests.yml` 强制执行 `python tools/check_voice_wakeup_v4_guardrails.py`（`V13~V17`），并与 `V1~V7`、`V8~V12` 共同组成零债务四期防复发门禁体系。

---

## 十一、五期深度复盘（#999）：交互桥/结算超时、默认四态联合与资源预算预警防线

> **触发背景**：四期反思 `#953`（`V13~V17`）完成后，启蒙岛在 `voice_site_wakeup` 域近 14 天故障升至 **9 次**，新增 **#987**（纯语音代点交互桥缺失与只读 eval 误判 AI 注入不计分）与 **#989**（`frontend_eval` 结算后回执超时 `ack:false,timed_out:true`），随后 v75 连续合入 `#986 / #987 / #988 / #989 / #992 / #993` 暴露出跨特性状态机叠加与 `site.json` / 首屏预算逼近风险。

### 11.1 五期新增永久防复发契约（第 17～20 条，守卫 `V18~V22`）
- **17. 沙箱 eval 通道去重与 0ms 快退契约（`V18`）**：`site.json` 严禁重新暴露慢速后端队列接口 `frontend_eval` / `get_frontend_eval`（统一走平台直连 `site_agent_control(kind='action', action='stage_eval')`）；后端保留活跃优先仲裁（`CLIENT_ALIVE_SEC` + `asyncio.Event`）与无活跃端 0ms 快退诊断；前端 `StageManager._cleanup()` 清空 `_pendingEvals` 前必经 `onEvalCancelled` 立即快退 `stage_changed`，杜绝切关悬空等超时。
- **18. 只读探查零污点、运行时 `dom_mutated` 同步落库与通关三关推荐解耦契约（`V19`）**：前后端双层只读分类器（`eval_safety.py` + `voice-stage-bridge.js`）拦截伪装只读写代码；运行时 `MutationObserver` 捕获 `ev.dom_mutated` 时必须同步向后端 `POST /game-sessions/taint` 落库；通关三关推荐 `next_choices` 严格与 `js_injected` 解耦，跨关 `stale_session_ignored` 阻断旧局污点传染新关，并保留免审批 `click_stage_action` 与 `post_clear_choices` 协同。
- **19. 默认开麦 + 进站唤醒 + 静默操作同步 + 主动关麦四态联合契约（`V20`）**：保持默认开启通话双开关与 `/_supai/agent/voice-pref` 残留自愈、手势软拦截 `awaiting_gesture` 无感续连、慢唤醒 `waking` 按钮保护与本地启动提示（就绪瞬间 `interruptLocalSpeech` 防叠音）、日常操作静默同步（`notifyAgent:false` / `silent:true` / `allow_silence:true` / `force_speech:false`，仅显式「听提示」走 `user_help_hint` 唤醒）及主动关麦 `_canOutboundToAgent()` 严格零外发。
- **20. 四维资源预算硬门禁与 15 懒加载模块防回流契约（`V21`、`V22`；`#1002` 收紧锁定）**：`tools/check_voice_wakeup_v5_guardrails.py` 纳入 `.github/workflows/backend-tests.yml` 强制运行，并经 `#1002` 治理将健康硬上限收紧锁定为 `system_prompt`（健康硬上限 **3400** / 预警 **3250** / 平台硬配额 4000，留 ≥ 600 字余量）、`state_summary_hint`（硬 500 / 预警 460）、`api[]`（健康硬上限 **17** / 预警 **17** / 平台硬配额 20，留 ≥ 3 槽余量，且严禁已兼容合并的 `navigate_lesson`/`push_stage_command`/`get_knowledge_catalog`/`get_agent_screenshot` 回流）与首屏静态壳（硬 154 KB / 预警 148 KB，含全部 15 个按需懒加载模块防静态 import 回流），同步接入 `tools/build_site_zip.py` 发布清单强校验。

---

## 十二、六期深度复盘（#1018）：为何 #999 后 5.5 小时即爆发 #1010、人工审计为何 3 轮仍漏路由，与 AST/隔离/E2E 防线（V23~V26）

> **触发背景**：五期反思 `#999`（2026-12-28 22:53Z 完成，规则 `V18~V22`）仅过去 **5.5 小时**，2026-12-29 04:29–04:34 UTC 即爆发严重体验事故 **#1010**（属主关闭语音通话正常游玩时，被活体巡检 Task #2963 复用同账号触发的舞台指令跨端串台强行切屏），近 14 天 `voice_site_wakeup` 域累计故障达到 **10 次**。更警醒的是，`#1010` 修复历经 **3 轮（PR #94 → #97/#98 → #99）** 才堵齐 `/api/agent/stage/interact`、`/api/stage/navigate`、`/api/stage/command`、`child.speak`→`signal()` 与 `restoreStageState()`，而在六期 `#1018` 引入后端全仓 AST 路由调用图扫描的**第 1 秒**，又立即捕获了第 4 处漏网路由：`POST /api/profiles/{pid}/bridge/remix`（直接调用 `build_remix_commands` + `emit` 却未接入 `_guard_agent_stage_switch_voice_on`）！同时 `frontend_tests/test_game_finish_notify_e2e.py:495` 与 `test_math_lab_g35_e2e.py` 的固定短等待竞态导致 `master` 近 5 次 push 中 3 次 E2E 假红。

### 12.1 六期新增永久防复发契约（第 21～23 条，守卫 `V23~V26`）
- **21. 舞台状态写入与消费入口全仓 AST 强登记契约（`V23`，护栏 A）**：严禁再靠人工列审计矩阵排查舞台入口。`tools/check_voice_wakeup_v6_guardrails.py` 通过 Python AST 解析 `backend/app/main.py` 全部 FastAPI 路由与调用图（直接及间接 helper 调用），任何触及 `emit` / `hub.publish` / `parse_command` / `build_remix_commands` / `lesson_command` / `signal` / `stage.show` / `stage.interact` / `stage_by_client` 的路由必须全部登记分类：① 切屏/交互路由（含本次顺手封堵的 `POST /api/profiles/{pid}/bridge/remix`）必须调用 `_guard_agent_stage_switch_voice_on` + `_validate_optional_client_id`；② 本地直写路由（`/api/stage/navigate`、`/api/stage/command`）必须校验每 Tab `client_secret`；③ 非切屏受控路由严禁函数体出现 `stage.show` / `stage.interact`；④ 前端全仓 `localUserInitiated: true` 仅限 `frontend/app.js` `navigateToLesson()` 唯一一处，`restoreStageState()` 严禁绕过 `applyCommand()` 门禁。任何未登记新入口或删除门禁的行为在 `pytest` 与 CI `backend-tests.yml` 直接红灯阻断。
- **22. 活体巡检与测试会话物理隔离防串台契约（`V24`，护栏 B）**：所有线上活体巡检、探针与 `*_live.py`/`*_testenv.py` 脚本必须遵循 `tools/probe_session_guard.py` 隔离原语：使用带隔离前缀（`probe-`/`patrol-`/`test-`/`e2e-`）的独立 `client_id` 与高熵 `client_secret`，发往舞台/代理写接口前必须经 `ensure_isolated_stage_payload()` 校验显式定向且绝不碰撞其他在线活跃端，严禁无定向广播或回退命中用户真机导致跨端串台。
- **23. 全仓 E2E 脆弱固定短等待治理与防新增 AST 契约（`V25`、`V26`，护栏 C）**：统一由 `frontend_tests/conftest.py` 提供 `wait_eval()` / `wait_until()` 确定性条件轮询辅助；`tools/e2e_wait_guard_baseline.json` 按文件锁定全仓未标注 `wait_for_timeout` / `time.sleep` / `asyncio.sleep` 基线上限（只减不增），任何新增 E2E 测试文件未标注固定等待上限严格为 **0**（负向防误触发观察窗口必须显式标注 `# negative-window:`，模拟延迟标注 `# mock-delay:`）；CI `backend-tests.yml` 强制运行 `python tools/check_voice_wakeup_v6_guardrails.py`（`V23~V26`）。

---

## 十三、九期深度复盘（#1096）：为何 8 期 35 条护栏后仍爆发 #1094，与三通道音频路由防复发铁律（VA1~VA6）

> **触发背景**：在八期反思 `#1080`（`V31~V35`）与零识字全语音 `#1079`（`K1~K5`）刚合入后数小时，2026-12-31 04:18Z–04:21Z 线上真实通话（Task `#3194`，`pinyin-s1-aoe`）连续爆发两类系统性回归 **#1094**（`voice_site_wakeup` 域近 14 天第 13 次故障）：① 拼音关卡裸拉丁字母 `a/o/e` 经 `template_read_aloud` 交由通用 AI TTS 被念成英文字母 **"A"**；② 连麦状态下用户主动点击「🔊 读题 / 听示范 / 听发音 / 听读音 / 再听一遍题目」被 `handleUserDemoSpeak` 一刀切静音截留导致完全无声，且反冲 3 条 `template_read_aloud` + 1 条误捕获的 `request_hint` 给 AI 拖慢通话。

### 13.1 根因教训：二元开关无法承载三维正交音频语义
- 此前 `frontend/app.js:handleUserDemoSpeak()` 仅用单一布尔分支 `if (isVoiceCallSuppressing())` 同时处理“自动进关读题”“用户主动点击播音”和“汉语拼音单音示范”，导致修“防双播”（`#707/#950/#1064`）必误杀“用户点播有声”，修“自动读题”（`#1064/#1079`）又误将 18 课 119 处含裸拉丁字母的拼音 `speak` 推给 AI 念成英文；同时 `action-sync.js:6` 的 `HELP_HINT_BTN_RE` 用 `btn-.*hear` 误吞 `btn-hear`（听示范/听读音）。

### 13.2 九期新增永久防复发契约（第 24～26 条，守卫 `VA1~VA6`）
- **24. 声明式三通道正交音频路由契约（`VA1`、`VA2`、`VA4`）**：由 `tools/voice_audio_routing_contract.json` 锁定三通道矩阵：
  - `user_explicit_click`（主动点击读题/听示范/听发音/听读音/小喇叭）：无论是否连麦均必须 **0ms 本地直放**，严禁向 AI 转发 `template_read_aloud` 或经 `HELP_HINT_BTN_RE` 误触 `request_hint(wakeAgent:true)`，仅允许静默状态同步；
  - `auto_enter_prompt`（非拼音关系统自动进关读题）：经 `AudioArbiter` 受控协调防双播，严禁越界拦截 `user_explicit_click` 或 `pinyin_phonetic`。
- **25. 汉语拼音单音禁走通用 AI TTS 铁律（`VA3`）**：凡 `pinyin_phonetic` 通道（`pinyin_magic` 模板及 `courses/pinyin/course-pack.json` 全部 18 课）严禁将裸拉丁字母 `a/o/e/i/u/ü/b/p/m/f...` 交由通用 AI TTS 代念，必须经专用标准普通话拼音音频资产或中文安全映射由页面本地播放。
- **26. 全站 25 模板显式点播审计与 CI 棘轮门禁（`VA5`、`VA6`）**：`templates_src/kit.js` 顶栏读题按钮、波波头像、提示栏与 `Kit.makeSpeakBtn` 强制显式传 `userInitiated: true`；全站互动模板逐个核验 `Kit.setReadAloud` 与点击点播 `userInitiated`；CI `.github/workflows/backend-tests.yml` 强制执行 `python tools/check_voice_audio_routing_guardrails.py`（`VA1~VA6`，精确追踪 `#1094` 在途债务并在合入清零后切换 `--strict-no-debt`）。





