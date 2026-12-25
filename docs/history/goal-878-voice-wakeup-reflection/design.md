# 目标 #878 设计与决策记录：启蒙岛语音与唤醒重复故障深度反思与站点侧护栏加固

## 1. 任务背景与触发原因

`小小AI启蒙岛`（`acmol/kids-island`）的 `voice_site_wakeup` 域在近 14 天内连续发生 4 次重复故障（`#707`、`#812`、`#837`、`#847`），并延伸出 `#861`/`#863`/`#864`/`#865` 联调加固。本目标对 4 次故障进行基于真实目标号、真实 commit 与时间线的深度复盘，定位当前 `master`（`fd44543`）仍残留的站点侧契约盲区，并以自动化单测、双视口 Playwright 回归与仓库工程规范固化防复发护栏。

## 2. 源码深查发现的 5 处残留站点侧盲区

在对 `frontend/js/supai-sdk-bridge.js`、`voice-call-client.js`、`audio.js`、`assistant-status.js`、`app.js`、`tools/verify_site_release.py` 与 `docs/deploy-testenv.md` 逐行审计并通过先红测试实证后，定位到 5 处真实缺口：

1. **冷启动慢唤醒重入竞态（`supai-sdk-bridge.js`）**：`init()` 在 `status === "loading"` 时直接返回旧快照而不等待在途 Promise，导致慢冷启动期间触发 `wakeAssistant()` 时 `window.__kidsSupaiSdkVoiceOwned` 仍为 `false`，穿透回退并触发 `VoiceCallClient` + `VoiceCompanion` 双开 WS 抢麦。
2. **SDK 语音活跃态集合漂移（`voice-call-client.js` vs `supai-sdk-bridge.js`）**：`CONNECTED_VOICE_STATES` 包含 `user_speaking`/`user-speaking`，而 `SDK_CONNECTED_STATES` 漏掉二者，省略 `active` 字段时会把用户开口误判为 `standby`。
3. **错误恢复与健康定时器残留（`supai-sdk-bridge.js`）**：`setVoiceEnabled(true)` 三条失败分支未立即调用 `_stopHealthMonitor()`；`init()` 在 403 失败路径未同步发射 `onVoiceState`，且 403 恢复为 200 后未清零旧 `permission-403` 错误态。
4. **无平台 TTS 时的 Web Speech 死分支与静默失败（`audio.js:738-745`）**：残留重复 `if (!this.platformTtsEnabled)` 死代码，且 `!platformTtsEnabled` 时遇到 `synthesis-failed` 等真实错误只静默 `finish("tts_onerror")` 而未走 `_handleTtsUnavailable` 提示用户。
5. **线上防丢权只读守卫覆盖不全 & 过期文档误导（`tools/verify_site_release.py`、`docs/deploy-testenv.md`）**：原只读脚本未覆盖 `get_site` 的 `platform_scopes`/`approved_platform_scopes`/`has_agent`/`voice_default_on`/`dropped_*`/`tier=private` 与匿名 302；`docs/deploy-testenv.md` 仍保留过时的 `test.simishu.ai` / `acquire_test_env` 步骤。

## 3. 设计决策与改动方案

- **共享 `_initPromise` 合并并发冷启动（`supai-sdk-bridge.js`）**：普通并发调用 `init()` 复用 `_initPromise`（仅显式 `consent: true` 可发起新一轮），彻底消除冷启动唤醒双开 WS；统一在 403/恢复/失败路径维护 `_stopHealthMonitor()` 与 `_emitVoiceHealthUpdate()`。
- **双文件状态集合零漂移（`voice-call-client.js` + 静态单测）**：对齐 `SDK_CONNECTED_STATES`，并以 AST/正则单测长期锁死两处集合必须完全相等。
- **清理 `audio.js` 死分支并显性暴露无平台 TTS 朗读失败**：区分用户打断（`canceled`/`interrupted` 正常结束）与真实失败（走 `_handleTtsUnavailable`，立即释放 `uplinkGate` 并显示「朗读暂不可用（可看字幕）」），同时递增 `sw.js` 至 `kids-island-shell-v18`。
- **升级 `tools/verify_site_release.py` 保持 100% 向后兼容**：新增 `verify_live_site_snapshot()` 及 `--site-json` / `--scopes-json` / `--anon-http-status` 参数，不破坏既有 `--zip` / `--permissions-policy` / `--permissions-json` 用法。
- **不改同路主平台、不提前上线正式站**：本轮严格在 `acmol/kids-island` 独立分支完成开发与 CI 验证；对 `https://kids-island.tonglu.ai/` 仅做只读活体核查，待独立验收通过并合入后再按属主 2026-12-19 授权发布上线。

## 4. 回滚方案

本 PR 仅涉及前端 JS/SW、发布校检工具、测试与仓库文档，不涉及任何数据库迁移或线上配置变更。若合入后需回滚，只需对 squash merge commit 执行 `git revert` 并重新发布上一个 GHCR 镜像即可无损回滚，`/data/kids.db` 与站点权限零影响。
