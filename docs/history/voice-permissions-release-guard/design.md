# 目标 #837 设计与根因复盘：启蒙岛手机端失声与失聪故障（v39 丢权回归 + 前端假绿灯 + 发布防退化门禁）

## 1. 故障背景与用户原话
- 用户原话 1（2026-12-24 04:19 UTC）：`启蒙岛，手机上，没声音，也听不到我说话。。搞啥呢`
- 用户原话 2（2026-12-24 04:19 UTC）：`搞啥呢，不能理解，这都测不出来么，测试验收干嘛吃的`

## 2. 真实线上证据与完整根因链
1. **宿主机 v38 vs v39 站点清单对比（第一手实证）**：
   - `v38/site.json`（`18,341 B`，2026-12-23T08:44:05Z）：完整声明 `permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"]`、`platform_scopes`（4 项：`profile:read`/`tasks:read`/`voice:tts`/`voice:asr`）、`agent`、`site_agent`。
   - `v39/site.json`（`5,093 B`，2026-12-23T16:55:13Z，Task `#2408` 发布）：上述 6 个顶层键被全部剥空，仅余 `api`/`backend`/`spa`/`title`。
2. **线上真实错误日志（2026-12-24 04:18Z & 04:20Z）**：
   - `POST /_site/_supai/agent` -> `HTTP 403`（90 B，因 `site_agent:task` 未在当前生效 `site.json` 声明，与 `site_permission_approvals` 交集为空）；
   - `GET /_site/_supai/voice-call`（`/_supai/voice-call/info`）-> `HTTP 403`（85 B，因 `voice:call` 交集为空）；
   - 平台响应头退化为 `Permissions-Policy: camera=(), microphone=(), ...`，手机 WebView 硬件策略层直接封杀麦克风；
   - 数据库 `site_permission_approvals` 与 `site_scope_approvals` 中属主于 2026-12-19 批准的 4 项权限与 4 项 scope 永久记录均完好，恢复完整 `site.json` 后即自动生效，无需重新点审批。
3. **代码引入根因（#662 时间线）**：
   - `tools/build_site_zip.py` 引入于 commit `6b02246a66c63ecb93834aa1fc903e4c15ef85f2`（PR `#11`，2026-12-19 15:20 +0800），PR `#13`（`1743d5657fee91ac46832d8002d7a8d667a6ea57`，2026-12-19 17:29 +0800）新增 `--safe-api-only` 但将默认 `--mode` 保留为 `"compat"`；
   - `docs/deploy-testenv.md:41` 过期文档仍写着 `--mode compat`；
   - 平台侧 `supai/web/site_routes.py:_out()`（`get_site`）未返回 `permissions`/`platform_scopes`/`agent`，诱发 Task `#2408` 误判 v38 为 compat 模式并执行 `--mode compat` 发布 v39（2026-12-23T16:55:13Z）；
   - 11 小时后用户于 `2026-12-24T04:18:05Z` 首次在手机打开 v39，立刻触发双 403 + 禁麦失声。
4. **前端放大缺陷（假绿灯 + 静默吞 403）**：
   - `SupaiSdkBridge.init()` 遇到 403 时静默吞错且未挂载 `window.__kidsSupaiSdk`；
   - `VoiceCallClient` 遇到 `Permissions-Policy: microphone=()`（`policy-blocked`）或 `/_supai/voice-call/info` 403 时保留 `enabled=true`、`status="standby_policy"`；
   - `app.js` 的 `renderCallButton()` 将 `standby_policy` 渲染为绿灯「通话开」（`aria-pressed="true"`），`voice.js` 将 403 伪装成「本地语音伴随模式」。

## 3. 设计决策与改动方案
- **打包默认安全化（`tools/build_site_zip.py`）**：默认 `mode="full"` + `safe_api_only=True`，内置 `validate_release_manifest()` 硬校验；使用 `--mode compat` 未显式传入 `--allow-strip-permissions` 直接报错拦截。
- **发布前后硬守卫（`tools/verify_site_release.py` + `.github/workflows/backend-tests.yml`）**：PR CI 自动执行默认打包并运行 `verify_site_release.py --zip`；上线后支持一键校验 `Permissions-Policy: microphone=(self)` 与 `site_permissions_view` 4 项已批权限。
- **前端真实故障暴露与诊断可观测（`supai-sdk-bridge.js` / `voice-call-client.js` / `voice.js` / `audio.js` / `app.js` / `sw.js`）**：
  - 命中 `policy-blocked` 或平台 `403` 时绝不保留绿灯「通话开」，统一转入明确离线/受限态并提示原因；
  - 统一输出脱敏可检索日志 `[kids-island][voice-diag]`，在 `window.__kidsIsland.getState().voiceDiag` 暴露状态码、策略拦截与 TTS 语音包数量；
  - 升级 Service Worker 缓存至 `kids-island-shell-v15`。
- **同路主平台边界**：不在本 PR 修改 `acmol/supai`，在交付报告与 `submit_result` 中精确汇报 `get_site` 缺失 `permissions`/`platform_scopes` 及 `publish_site` 缺少“权限剥离防呆校验”两项平台侧问题，交由主控另立项。
