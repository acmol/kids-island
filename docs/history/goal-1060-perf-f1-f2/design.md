# 目标 #1060 设计说明：治理首屏/切关字体雪崩(F1)与状态上报/轮询请求风暴及缓存穿透(F2)

## 1. 问题根因（基于 #1059 v98 巡检与线上 CDP 复现基线）
1. **P1-F1 CJK 字体切片漏字雪崩**：
   - `frontend/styles.css` 与 `frontend/fonts/kids-font.css` 在首屏全局声明了 12 个 `@font-face`（含 `kids-ui.woff2` 与 `kids-cjk-01..10.woff2`）。只要页面渲染出任一未进 `kids-shell.woff2` 的汉字（冷首屏动态状态「正在叫醒小助手…」/每日三关、首次展开选课抽屉 359 课列表），浏览器即并发拉取 4–10 个 WOFF2 切片（353.6 KB ~ 1.1+ MB），经私有站点反代堵死 `/daily-quest`、`/api/stage/navigate` 与 `/api/parent/challenge`。
2. **P1-F2(a) 切关 `POST /frontend/state` 状态上报风暴**：
   - `frontend/app.js` 中 `scheduleStateReport(true)` 直接同步发出 POST，切关瞬间 `stage.show`、`stage.ready`、模板回传 `interactive_actions`、`localSpeech` 多次触发在 0.5–2.2ms 内并发连发 3–4 次、单次切关累计 8–13 次请求。
3. **P1-F2(b) `GET /_supai/agent/commands` 无防重入锁堆叠**：
   - 平台 `/_supai/sdk.js` 每 1.2s `setInterval` 轮询缺少 `inFlight` 锁，网络拥塞时在途堆叠多达 7–24 个 `GET /_supai/agent/commands` 请求。
4. **P1-F2(c) `boot()` 串行 RTT 与静态模板缓存穿透**：
   - `boot()` 中 `loadDailyQuest()` 与 `restoreStageState()` 零数据依赖却串行 `await`，多耗 1 轮跨网 RTT。
   - 私有站点网关将 `/templates/*.html` 覆写为 `Cache-Control: private, no-store`，且 `frontend/sw.js` 跳过 `/templates/`，导致每次重载回访都重新全量下载 61–96 KB 模板 HTML。

## 2. 解决方案（严格限定 `acmol/kids-island`，不重启同路主平台、零触碰 #1061/#1062）
1. **P1-F1 字体防雪崩**：
   - `tools/build_fonts.py`：补齐冷首屏真实可见字形（`准备中 / 首页 / 正在叫醒小助手 / 星星`）并剔除非首屏冗字，将 `kids-shell.woff2` 精简至 24.4 KB（首屏总静态壳体积从 147.86 KB 降至 144.24 KB，零预算告警）；`kids-font.css` 与 `frontend/styles.css` 首屏仅声明 `kids-shell.woff2`，磁盘仍完整保留 `font-chunks.json` 与全部分片兼容既有契约；选课抽屉与家长看板主体切至系统无衬线栈 `--ui-sans-font`。
2. **P1-F2(a) 状态上报微批合并 + 在途单飞补发**：
   - `scheduleStateReport(immediate=true)` 引入 100ms 微批合并窗（普通为 220ms，仅页面隐藏 `sync:true` 时同步直发），并配截止时间不重置防饥饿与 `stateReportInFlight` / `stateReportPending` 在途单飞补发机制，彻底消除 15ms 突发连发且绝不丢失最终状态。
3. **P1-F2(b) `GET /_supai/agent/commands` 单飞防重入护栏**：
   - 在加载 `/_supai/sdk.js` 之前生效的 `installAuthFetchGuard()` 中拦截同源 `GET /_supai/agent/commands`：已有 1 个在途请求时，重叠触发直接返回轻量合成 `200 {"ok":true,"commands":[],"deduped":"in_flight"}`（零网络流量、零重复执行同一指令），`finally` 可靠释放锁并配 20s 过期安全兜底，且绝不拦截 `POST` 指令回执。
4. **P1-F2(c) `boot()` 并行初始化 + SW 版本化模板按需运行时缓存**：
   - `boot()` 使用 `Promise.all([loadDailyQuest(), bootStagePromise])` 并行拉取每日三关与舞台状态，`restoreStageState()` 保持原 `()` 签名与既有安全门禁逻辑不变。
   - `tools/build_frontend.py` 对 `templates/*.html` 计算 10 位内容哈希同步至 `frontend/sw.js` 的 `TEMPLATE_CACHE = "kids-island-tpl-<hash10>"` 与 `dist/manifest.json`；`sw.js` 对静态 `/templates/<name>.html` 启用按需运行时缓存（绝不进 `install` 阶段 `SHELL` 预缓存；仅缓存 `status===200 && !redirected && text/html`，严禁缓存 `/api/`、`_supai/` 或登录重定向），发版变更模板时 `activate` 自动清理旧缓存立即生效。
