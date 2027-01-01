# 目标 #1149 验收对照文档：编程关卡（block_maze）卡关实时操作试玩模式

| 编号 | 验收项 | 实现位置 | 自动化与真站验证方式 |
|---|---|---|---|
| A1 | 默认保持普通编程模式，原有拖拽、嵌套循环、Level 1B 条件/变量/画笔/列表/函数、单步、正式通关发星零回归 | `templates_src/block_maze.src.html`（`playMode = "normal"` 默认态，既有路径加 `playMode === "live"` 防护隔离） | 既有全部 7 个 `block_maze` E2E 套件 + 全量后端单测 + BM1~BM8 & BMS1~BMS6 门禁全绿 |
| A2 | 普通模式连续失败卡关（≥ 2 次）弹出低龄友好语音+视觉引导并可切入实时操作模式；关卡内支持随时手动切换 | `onNormalFailureStuckCheck()`、`[data-testid="stuck-live-card"]`、`[data-testid="toggle-live-mode"]`、`enterLiveMode()` | `test_goal1149_block_maze_live_playtest_e2e.py` + 线上真站实测截图 |
| A3 | 实时操作模式下点击方向/动作按钮，角色立刻执行移动/动作并实时展现动画、音效与步骤轨迹；撞墙/水洼/机关温和反馈并支持「退一步」「回起点」 | `execLiveAction()`、`execLiveForwardStep()`、`undoLiveStep()`、`resetLiveState()`、`buildLivePanel()` | `test_goal1149_block_maze_live_playtest_e2e.py`（Classic + Level 1B 画笔/变量关）+ 线上真站实测截图 |
| A4 | 实时试玩抵达终点/达成全部目标（预览结果成功）时，给予欢快「试玩路线走通啦！」反馈与步骤参考，**严禁提前正式通关/发星/跳关**，随后自动或一键切回普通模式并复位起点，由孩子在普通模式排积木运行正式通关 | `checkLiveGoalMet()`、`onLivePreviewSuccess()`、`exitLiveMode({ fromPreviewSuccess: true })`、`[data-testid="live-ref-strip"]` | 单测反变异审计（拦 `win()`/`run.right()`/`run.finish()`）+ Playwright 断言试通瞬间 `solved===false`、关卡号不变、SQLite 星星未增 + 普通模式运行后正式通关 |
| A5 | 无 AI 独立可玩；桌面（1024×768）、iPad 横竖屏（1024×768 / 768×1024）、手机竖屏（390×844）零横向溢出、热区 ≥ 44px、无遮挡、无 XSS | 纯前端确定性状态机 + 响应式 CSS + `Kit.h({ text })` 纯文本渲染 | `test_goal1149_multi_viewport_layout_and_xss_safety_e2e` 三视口实测 + 截图 + E1~E17 / K1~K5 静态门禁 |
| A6 | 云端 CI 全绿、合入 `master`、发布至 `https://kids-island.tonglu.ai/` 并在真站浏览器实测截图（隔离 `client_id`、4 项权限与 `/data/kids.db` 完好） | GHCR 镜像 + `build_site_zip.py` + `verify_site_release.py` + `publish_site` / `save_site` | GitHub Actions + `site_permissions_view` + 线上真站 Playwright 实测截图 |
