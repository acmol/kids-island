# 目标 #944 设计与决策记录：启蒙岛语音通话与唤醒链路二期深度反思与防复发护栏

## 1. 背景与触发来源
- **触发来源**：平台 `repeated_fault_alerts` 铁律自动触发（无用户原话）。`小小AI启蒙岛`（`acmol/kids-island`）的 `voice_site_wakeup` 域近 14 天累计出现 5 次故障（`#707`、`#812`、`#837`、`#847`、`#939`），在上一期反思 `#878`（2026-12-25 完成，PR #59 / `27499ff`）落地仅 1 天后，又在 2026-12-26 晚间活体巡检（`#934`）中暴露 `#939`（慢网 `/_supai/sdk.js` 8s 超时回退旧 WS `hello` 握手帧致 `1008 bad_frame` 哑火及 P2-1/P2-3/P2-4 语音 UI 状态与排版缺陷）。

## 2. 为何 #878 护栏未能拦住 #939（四大系统性盲区）
1. **E2E 全用预注入桩，跳过真实 `<script src="/_supai/sdk.js">` 网络加载与回退路径**：`#878` 全部测试通过 `page.add_init_script()` 预注入 `window.SupaiSiteSDK`，从未走过 `loadPlatformSdkScript()` 真实网络延迟或失败降级，因而未触发 `#864`（`17e1304b`）新增的 8000ms 硬超时不可逆降级，也未触发降级后旧版 WS `hello` 握手帧。
2. **未建立废弃旧协议静态禁令，且遗漏兄弟文件同构分支**：除 `#939` 报告的 `voice-call-client.js:525` 外，审计发现 `frontend/js/voice.js:185`（`VoiceCompanion._connectTongluVcall`，引入自 `6b02246a`/`1743d565`）存在完全同构的废弃 `{type:"hello", ticket, audio}` 直连帧，且 `ws.onopen` 不等 `ready` 帧即假绿灯置 `callActive=true; mode="tonglu_vcall"`；本地 Chromium 实测证实 SDK 不可用时会同时双开两条 WS 狂发两套旧 `hello` 帧。
3. **`loadPlatformSdkScript()` 同构重试挂起盲区**：本地 Chromium 实测证实，当 `/_supai/sdk.js` 首次返回 503/断网时，失败的 `<script data-supai-sdk="1">` 未从 DOM 清理，二次调用 `supaiSdk.init()` 落入 `if (existing)` 分支且无超时兜底，导致 Promise 永久挂起、「重新叫醒小助手」彻底失灵。
4. **UI 门禁存在 3 处结构性盲区**：
   - 只测了 `error`/`denied` 不亮绿灯，漏测了默认初始和 `standby` 态（`index.html:48` 静态 `call-btn on` + `app.js:522,541`）；
   - 只测了 `data-testid` 存在性，漏测了同弹窗 `#talk-layer` 内按钮文案/动作重复；
   - `assert_layout()` 只测整页 `scrollWidth <= innerWidth`，对 `.subtitle-meta { overflow: hidden; flex-wrap: nowrap }` 叠加 `text-overflow: ellipsis` 造成的胶囊内文字截断（`#assistant-status-label` `scrollWidth 66 > clientWidth 48`）完全失明。

## 3. 设计决策与与 #939（PR #70）的零冲突协同策略
- **零文件重叠协同 + 基线不扩张架构（借鉴 #924/#922 成熟范式）**：
  - `#939`（Task #2715，PR #70）正在并行修改 `supai-sdk-bridge.js` / `voice-call-client.js` / `voice.js` / `index.html` / `app.js` / `styles.css` / `sw.js` 7 个前端核心文件。
  - 为确保两个并行 PR **100% 零合并冲突且单测互不踩踏**，`#944` 不修改 PR #70 已触及的任何前端核心文件，而是：
    1. **落地 CI 静态防复发守卫 `tools/check_voice_wakeup_guardrails.py`（V1~V6）+ `tools/voice_wakeup_baseline.json`** 并接入 `.github/workflows/backend-tests.yml`：二期文档与 `#865` 探针规范（V6）及所有新增违规严格 0 债务零容忍；PR #70 在途修复的 8 项债务显式记账（对着 PR #70 干跑实证该 8 项均精准归零），并把 PR #70 仍遗漏的 1 项同构假绿灯（`voice.js:188-190` `ws.onopen` 未等 `ready` 即设 `callActive=true; mode="tonglu_vcall"`）锁定入账，待 PR #70 合入后跟进清零并切换 `--strict-no-debt`；
    2. **落地后端单测与全规则反向变异击杀套件 `backend/tests/test_goal944_voice_wakeup_guardrails_v2.py`**；
    3. **落地双视口（1280×800 & 390×844）UI 契约与慢网故障注入 E2E `frontend_tests/test_goal944_voice_wakeup_contract_v2_e2e.py`**（自动纳入 4 分片），含真实 `<script src="/_supai/sdk.js">` 延迟/503 故障注入、三项 UI 审计函数及真浏览器在线 DOM 反向变异击杀、401 凭据脱敏与 XSS 0 触发安全验证；
    4. **沉淀二期复盘与 `#865` 语音探针/冷启动窗口配合规范**到 `docs/voice-wakeup-cross-repo-guide.md`。

## 4. 回滚方案
本 PR 仅涉及静态守卫脚本、基线债表、CI 步骤、测试套件与文档，不涉及任何前端运行时或数据库迁移。如需回滚，只需对 squash merge commit 执行 `git revert` 即可无损回退，`/data/kids.db` 与站点权限零影响。
