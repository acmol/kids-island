# 目标 #1177 设计文档：启蒙岛 CI / E2E 回归稳定性与现网资源错误防复发护栏（`CR1~CR5`）

## 1. 设计目标
围绕近 14 天两起 `ci_regression` 主干回归故障（`#1039` 定时器全量重绘竞态、`#1166` 音频资源提前 revoke 与 `SpeakVoiceRouter` 回声冷却窗竞态），补齐启蒙岛仓库在以下 4 个维度的自动化防复发护栏，并根治本轮全仓排查出的 2 处 `#1039` 同构真实缺陷：
1. **媒体资源安全解绑顺序守卫（`CR1`）**：静态拦截白名单外 `revokeObjectURL`（免疫解构/别名）并校验 `audio.js`、`platform-tts.js`、`stage.js` 中 `removeAttribute("src") / load()` 先于 `revokeObjectURL` 的硬顺序。
2. **模板定时器清理与非破坏性重绘/句柄追踪守卫（`CR2`）**：全仓扫描 `templates_src/*.src.html` 与 `templates/stage_count.html`，精确解析 `Kit.later`/`setTimeout` 回调体，阻断“无句柄原地重绘竞态”及未清理 `setInterval`，并根治 `english_reader.src.html:999` 与 `hanzi_magic.src.html:1145` 两处同类缺陷。
3. **语音路由器冷却窗/互斥不变式守卫（`CR3`）**：静态校验 `SpeakVoiceRouter` 七大入口与 `app.js` 同步分发，并配套真浏览器 5 场景冷却窗状态机矩阵回归测试。
4. **冷启动无手势首屏及关键页面 0 第一方控制台/资源错误门禁（`CR4` + `CR5`）**：在真实 Chromium 双视口（iPad 1024×768、Mobile 390×844）下模拟零用户手势自动播放拦截（`NotAllowedError`）并遍历首屏与 5 类关键模板，强断言 0 条第一方 console error / pageerror / `net::ERR_FILE_NOT_FOUND`；同时接入 `.github/workflows/backend-tests.yml` 与 `tools/e2e_shards.py`。

## 2. 模板运行时根治改动
- `templates_src/english_reader.src.html`（及编译产物 `templates/english_reader.html`）：
  - `renderTask()` 开头调用 `Kit.clearTimers()` 清理跨任务遗留定时器；
  - `renderStoryOrder()` 新增显式句柄 `orderResetTimer` 与 `clearOrderResetTimer()`，在 `redraw()`、点击槽位撤销、点击「重排顺序」及新一次排错前均先清理旧定时器，650ms 回调内增加 `if (taskSolved || !slotsWrap.isConnected) return;` 防护。
- `templates_src/hanzi_magic.src.html`（及编译产物 `templates/hanzi_magic.html`）：
  - 新增 `bkResetTimer` 与 `clearBkResetTimer()`，在 `renderBlocksWorkshop()`、`placeBrick()` 开头均先清理旧定时器；
  - 拼错积木后的 850ms 复位定时器移至 `renderBlocksWorkshop()` 之后挂载并加 `if (bkFused || phase !== "teach") return;` 守卫，既修复原 1145 行被 1148 行 `Kit.clearTimers()` 同步杀死的隐性缺陷，又杜绝拼合成功后被过期回调清空槽位与销毁 DOM。

## 3. 安全与合规红线
- 严禁触碰 `test.simishu.ai` 或调用 `acquire_test_env`，严禁重启同路主平台；
- 严禁调慢语速、屏蔽控制台报错、加盲 sleep 或降低既有测试断言强度；
- 因含运行时模板修复（`templates/english_reader.html`、`templates/hanzi_magic.html`），按属主 2026-12-19 授权在 PR 全绿合入 `master` 后打包发布更新至永久私有站 `https://kids-island.tonglu.ai/`（保持 `tier=private`、`KIDS_DB=/data/kids.db`、`KIDS_ALLOW_LOCAL_OWNER=0`）并完成现网只读核验。
