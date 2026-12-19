# 阶段 5 验收标准：状态注入桥与同路动态站点/授权联调（#621）

## 验收项清单

1. **定期/切页静默同步（Program → AI）**
   - 前端每标签页持独立 `sessionStorage` `client_id`，上报 `visibility` 与 `voice_active`。
   - 定期（120s）与切页时静默调用 `POST /api/profiles/{pid}/bridge/sync`，快照严格 `<8KB`、自动脱敏，不返回打断孩子的舞台或字幕指令。
2. **4 类黄金节点主动触发闭环**
   - ① 过关收尾（`lesson.completed`）：AI 温柔夸奖 + `stage.act("celebrate")`。
   - ② 连续答错 ≥2 次（`stage.wrong`）或停顿 ≥20s（`stage.idle`）：AI 温柔引导 + `stage.act` 高亮/提示；连错 ≥3 次自动降难现场改题。
   - ③ 孩子主动开口 / 点伙伴（`child.speak`）：携带 `<8KB` 状态与最近 3 步操作，支持快速导航（模板/图片/视频/伙伴）与现场改题（如“换成挖掘机数数”生成安全沙箱微关卡并走通记分）。
   - ④ 护眼到点（`eyecare.reached`）：注入今日汇总，AI 切 `companion(scene="sleepy")` + 困倦口吻道别，弹出护眼休息界面。
3. **按需单张压缩截图与多端仲裁**
   - 日常零截图；仅在 Agent 显式请求后单次抓拍压缩 JPEG（`<=200KB`、真图魔数校验），重复请求受服务端冷却（429）拦截；未请求上传返回 403。
   - 多浏览器标签页按 `voice_active + visible` 仲裁 `active_client_id`，后台隐藏页不覆盖前台视野。
4. **同路站点授权与常驻 Agent Task 适配层（对齐 #699）**
   - `site.json` 完整声明 #699 权限（`mic`/`voice:call`/`site_agent:task`/`site_agent:control`）与 6 个标准化 `api[]` 工具接口。
   - `TongluSiteProvider` 支持按 `(site_id, user_ref)` 持久化复用专属常驻 Task，404/410 自动重建；平台未上线/无令牌/5xx/断网时优雅降级并记脱敏诊断日志。
   - 前端启动探测 `/_supai/voice-call/info`，平台开放时默认常开通话并支持显式关闭/重开；未开放或断网时优雅降级为本地语音伴随与完整人工可玩模式。
5. **安全红线与布局红线**
   - 沙箱 iframe 严格 `sandbox="allow-scripts"` 无 `allow-same-origin`；恶意 HTML 422 拦截；跨用户访问 404；绝无 Cookie/Token/家长锁泄露。
   - iPad 横屏（1024×768）与竖屏（768×1024）主舞台占屏维持 75%～85%，零滚动、零越界、零重叠。
6. **CI 与线上实测**
   - PR 经 `rebase origin/master` 合入 `master`，GitHub Actions 全绿。
   - 发布至 `https://kids-island.tonglu.ai/` 并跑通 `frontend_tests/test_stage5_live.py` 端到端实测与脱敏截图，恢复线上测试设置、不破坏 `/data/kids.db`。
