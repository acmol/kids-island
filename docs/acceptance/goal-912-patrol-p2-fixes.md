# 目标 #912 验收对照文档：12-26 活体巡检 3 项 P2 问题修复

## 1. 验收对照表

| 验收条目 | 目标要求 | 实现与证据 | 状态 |
|---|---|---|---|
| 1. 消除 `srcdoc` iframe 字体 CORS 报错 | 为 `/fonts/*.woff2` 补齐合法 CORS 与标准 MIME，桌面与手机打开首页及课程模板控制台 CORS 报错为 0 | `backend/app/main.py` 仅对 `/fonts/*` 返回 `font/woff2` + `ACAO: *` + `CORP: cross-origin`；`frontend/js/stage.js` 始终剥离 `srcdoc` 内远程 `/fonts/` `@font-face` 并以 `data:font/woff2;base64` 内联；`test_goal912_font_cors_headers.py` 与 `test_goal912_patrol_p2_fixes_e2e.py` 先红后绿全通，0 条 CORS 报错 | 已完成 |
| 2. 手机 390×844 顶栏安全间距与冷启动早点「选课」 | 390×844（小探险家 102 星）左侧昵称与绿色通话按钮留足安全间距、0px 溢出；冷启动早点「选课」有明确加载态或排队自动弹出 | `frontend/styles.css` 调整 `@media (max-width: 640px)` 布局并修正 `.brand-kid` `max-width: 100%`；`frontend/app.js` 增加 `pendingOpenLessons` 排队与即时按钮/抽屉加载态；双视口截图与几何坐标断言全部通过 | 已完成 |
| 3. 过期会话 401 退避与友好提示 | 遇 HTTP 401 立即停止高频静默轮询并温和提示刷新/重新登录，正常态不占手机端空间 | `frontend/js/api.js`、`bridge.js`、`supai-sdk-bridge.js`、`app.js` 统一落地 `handleAuthExpired()` 与同源 `fetch` 401 守卫，销毁 SDK 定时器与全部轮询/SSE/心跳并弹出 `#auth-expired-banner`；Playwright 实测触发后 6.5s 内新增 401 = 0 | 已完成 |
| 4. 先红后绿、变异验证、CI 与发布边界 | 补齐自动化测试与双视口截图，反向变异验证，云端 CI 全绿且 PR 保持 open 不提前改正式站 | 先红后绿与 3 项反向变异全部实证；严禁使用 `test.simishu.ai`，PR 保持 open 待独立验收 | 已完成 |
