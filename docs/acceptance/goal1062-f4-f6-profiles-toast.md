# 目标 #1062 验收记录：多孩切/删反馈与防串显（F4）+ 窄屏刷新不折行与无麦 Toast 避让（F6）

## 1. 背景与来源
- 来源：目标 `#1059`（2026-12-30 晚间 v98 活体巡检）第四、五、八节识别的 `P1-F4`、`P2-F6` 及午后 v92 遗留 5 条临时测试档案（`id=39..43`，`巡检临时档v92`）。
- 边界：严格与并行目标 `#1060`（字体/SW/轮询防重入）和 `#1061`（切关字幕轨/英拼科竖屏模板）解耦。

## 2. 核心实现
1. **P1-F4 多孩切换/删除加载反馈、防连点、零串显与提速**：
   - `frontend/app.js`：新增 `state.profileSwitchSeq` 单调请求序号、`state.dailyQuestLoading`、`state.profileOpBusy`；`loadDailyQuest()`、`loadProgress()`、`refreshProfile()`、`startPlaytime()` 均携带并校验 `(reqPid, reqSeq)`，过期响应一律丢弃防覆写；
   - `frontend/js/daily-quest.js`：新增 `loading` 骨架占位视图（`data-loading="1"`、`[data-testid="dq-loading"]`），切档瞬间即刻替换旧档每日三关 DOM，避免异步窗口内关闭看板短暂串显旧档错题卡；
   - `frontend/js/secondary-panels.js`：`switchProfile()` 递增 `profileSwitchSeq`、置 `dailyQuestLoading = true` 并立即同步调用 `refreshCompanionQuestView()`；在看板开启时将 `loadDailyQuest()` 与 `loadParentReport({ skipCoverageIfCached: true, skipProfilesRefresh: true })` 并行拉取；`deleteProfile()` 成功后乐观从 `state.profiles` 移除已删项，消除删档后先串行 `GET /api/profiles` 再串行 `switchProfile` 再串行 `loadParentReport` 的 4 轮慢 RTT 瀑布；
   - `frontend/js/parent-report.js`：新增 `lockCardForBusy` / `unlockCardAfterError` 统一锁定多孩管理卡片，操作期间禁用所有切换/删除/取消/新建按钮，按钮显示「切换中…」「删除中…」「创建中…」，状态栏呈现清晰中文加载提示。
2. **P2-F6 窄屏刷新按钮不折行与无麦红色 Toast 定位/层级修复**：
   - `frontend/js/overlay-styles.js`：为 `.mini-btn` 增加 `white-space: nowrap; flex-shrink: 0; display: inline-flex; align-items: center; justify-content: center;`，给 `.sheet-head > div:first-child` 增加 `min-width: 0; flex: 1 1 auto;`，给 `.head-actions` 增加 `flex: 0 0 auto;`，并在 `@media (max-width: 480px)` 下收紧间距与字号（保持 ≥48×48px 热区）；
   - `frontend/styles.css`：在 `:root` 中为平台 SDK 无麦提示浮层（`#supai-voice-indicator` / `[data-supai-sdk-toast]`）配置 `--supai-toast-bottom`（桌面 `106px`、窄屏 `94px`，严格高于底栏 `#subtitle-rail` 与 `#btn-bobo-talk`）、`--supai-toast-right` 与 `--supai-toast-z-index: 52`（低于模态弹层 `.layer` 的 `60`），并在任意弹层打开时（`body[data-open-layer]:not([data-open-layer=""])` 及 `body.parent-open`）统一压低层级至 `50`、禁用指针事件并退避隐藏，彻底消除压盖底栏与换装弹层。

## 3. 自动化与上线验证清单
- 后端单测：`backend/tests/test_goal1062_profiles_and_narrow_toast.py`
- 前端三视口 Playwright E2E：`frontend_tests/test_goal1062_f4_f6_profiles_toast_e2e.py`
- 反向变异：3 组独立变异（F4 防串显占位、F6 `nowrap`、F6 SDK 红 Toast 定位与层级）均验证失败后还原
- 正式站发布与清理：合入 `master`、CI 全绿后发布至 `https://kids-island.tonglu.ai/`，实测多孩切换/删除与三视口脱敏截图，安全清理 5 条 `巡检临时档v92`（`id=39..43`）并精确核验 `/data/kids.db` 17 表与属主档 `id=1` 100% 完好。
