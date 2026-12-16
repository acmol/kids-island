# 阶段 2 验收对照（目标 #647）

运行方式见 `README.md`。自动化：
- 后端：`TMPDIR=/workspace/tmp python -m pytest -q`（或单独 `backend/tests`）。
- 前端 E2E：`TMPDIR=/workspace/tmp KIDS_SHOTS_DIR=artifacts/local python -m pytest frontend_tests/test_stage2_e2e.py -q`
- 测试环境：`KIDS_E2E_BASE_URL=https://<临时站域名> KIDS_SHOTS_DIR=artifacts/testenv python -m pytest frontend_tests/test_testenv_live.py -v`

| 验收项（目标 #647 / 调度说明） | 实现 | 自动化证据 | 截图 |
|---|---|---|---|
| 全屏绘本级视觉系统；100dvh；iPad 横/竖与桌面无滚动、无遮挡；防选字/双击缩放 | `styles.css` 固定 `100dvh` 网格、天空/云/草地场景、立体按压按钮 ≥56px；viewport `user-scalable=no` + `touch-action:manipulation` + JS 禁双击/长按菜单 | `test_layout_all_target_viewports`（1024×768、1180×820、768×1024、1280×800 布局指标）；各流程开头/结尾 `assert_layout` | 01/portrait-01/layout-1180x820 |
| 主舞台占屏 75%～85% | 网格 `81fr / 19fr`，实测 77.6%～78.9% | `assert_layout` 断言 `0.75 <= stageRatio <= 0.85` | 全部主舞台截图 |
| 四类主舞台互斥切换（template/html/image/video/companion） | `StageManager`：沙箱 iframe、图片缩放/拖动、自定义视频播放器、波波场景 | `test_landscape_full_flow`、`test_portrait_full_flow` 逐课切换与状态断言；`test_testenv_live.py` 复测 | 03/07/09/11/12、portrait-03/05/06/07/08 |
| 底部字幕独立更新，不刷新主舞台 | `SubtitleTrack` 与 `#stage-view` 解耦 | 模板内 marker/高亮与 `stage.token` 不变；图片节点 marker 与 `data-zoom=1.40` 不变；`stage.act` 高亮 3 个蛋且 `window.__stageCountReady` 不变 | 04/05/10 |
| 课程音频优先，无音频降级中文 TTS | `audio.js` Audio 元素 + 错误/拒绝降级 `speechSynthesis` + 计时兜底 | 图片课断言 `subtitle.source=audio_file`、`audioPlays>=1`、`window.__audioCalls` 含 `welcome.wav`；模板/自定义字幕断言 `__ttsLog` 含文本且 `lang=zh-CN` | 09/10 |
| 视频播放时自动静音避让旁白 | `video play` → `subtitle.setVideoPlaying(true)` 暂停旁白并进入 `video-muted`；暂停后恢复挂起字幕 | 断言播放时 `videoPlaying=true`、`speaking=false`、状态条“旁白静音”；视频播放中推新字幕只更新文字且 `currentTime` 继续前进；暂停后 TTS 恢复 | 11 |
| 活伙伴波波：呼吸/眨眼/开心/思考/说话/困倦与 5 配饰 | `companion.js` SVG + CSS 状态机；配饰 `dino_hat/space_helmet/magic_hat/doctor_glasses/crown` | 点击 companion 状态 idle→happy；休息层 `data-state=sleepy`；换装面板解锁判断 + 穿戴同步主舞台 + 刷新后本地记忆 | 12/13/14/18、portrait-08/09 |
| 角落极简入口：选课抽屉/星星换装/算术锁家长看板 | 顶部右侧三枚 56px 胶囊按钮；抽屉/弹层 | 选课 7 节课；换装解锁清单精确断言；家长锁答错 403/答案不对、答对进入 | 02/13/15/16 |
| 答题真实落库记分、星星飞罐+礼花、家长看板准确 | 模板 `stage_count`/HTML 课 emit `lesson.result` → 后端 SQLite；奖励动画；家长看板读后端 report | 直查 SQLite：`results` 行（100/3星/0错；82/2星/1错）、`profiles.stars`、`known_hanzi`；`flyCount/confettiRuns/popVisible`；UI KPI 与 `/api/parent/.../report` 及领域正确率（1.0 / 0.82）一致 | 06/08/16/17 |
| 家长看板护眼时长设置与叮嘱保存 | PATCH `/settings` + 重新读取验证 | UI 保存后重新获取 report 与 SQLite 校验 1 分钟/easy/叮嘱；竖屏 30 分钟/叮嘱 | 16/17、portrait-10、testenv-12 |
| 满时长弹出困倦护眼休息界面 | 5 秒心跳 + 后端 `reached` → 全屏休息层 20 秒倒计时 | 设置 1 分钟上限 + 后端累计 60 秒，等真实心跳响应触发；断言 `restOpen`、困倦波波、倒计时递减、覆盖全屏 | 18、testenv-13 |
| 无 AI 人工完整可玩 + 统一协议 SSE 恢复 | `POST /api/stage/navigate` 走 SSE/响应双通路幂等去重；`/api/stage/command` 推送三类指令；刷新恢复 `stage/state` | 全流程在 `KIDS_AI_PROVIDER=none` 下完成；`test_reload_restores_stage_profile_and_outfit` 验证刷新后舞台/字幕/星星/配饰恢复 | reload-restored.png |
| PWA | manifest standalone + 192/512 图标 + SW 外壳缓存 | manifest 字段、SW 注册；后端测试根路径资源；沙箱字体经 SW 放行与 CORS 预检验证 | — |
| 安全：沙箱隔离、注入、越权、令牌泄露 | 沙箱 `allow-scripts`；postMessage 源校验；`textContent`；媒体协议白名单；家长令牌仅内存 | `test_security_sandbox_and_injection`：iframe 读父 DOM/localStorage/API 被拦（SecurityError/CORS）；恶意 HTML 不能触碰父页面；字幕/家长叮嘱 XSS 纯文本；`javascript:` 图片被拒；无令牌/错答案 403；令牌不在 Storage/cookie/调试状态 | security-parent-note-text.png |
| 无横向滚动、无遮挡、视觉精致 | 四套视口截图 + 手工审图 | Playwright 截图见 `artifacts/local` 与测试环境 | 全套 |
| CI / 合入门槛 | `.github/workflows/backend-tests.yml` + `frontend-tests.yml` | 全部检查通过后合入 PR | — |

## 测试环境实测（2026-12-16，已清理）

- 临时站：`https://t-zknxvv5thts3bxu4nthwyyf7.simishu.ai`（supai 测试环境 master `3309e65`，站点镜像 `ghcr.io/acmol/kids-island-backend:305f07e3bb9c3753e300acfb928c3b2f07aca004`，label `zknxvv5thts3bxu4nthwyyf7`）。验收完成后已取消发布并删除 DNS，URL 不再可用。
- 命令：`KIDS_E2E_BASE_URL=https://t-zknxvv5thts3bxu4nthwyyf7.simishu.ai KIDS_E2E_LOGIN_FILE=/tmp/testenv-login.json KIDS_SHOTS_DIR=/workspace/artifacts/testenv python -m pytest frontend_tests/test_testenv_live.py -q` → `. [100%]`，exit 0。
- 覆盖：真实票据登录 → 站点打开换票 → 横屏 1024×768 首页/选课/template 沙箱与 StageBridge/stage.act 局部高亮/字幕独立/答题奖励/HTML 课/图片课件音频与缩放独立字幕/视频播放静音避让/波波陪伴/换装/家长算术锁与真实看板/护眼设置/竖屏四类舞台/护眼休息界面；20 张截图在 `/workspace/artifacts/testenv/`。
- 测试站 `/data/kids.db` 实查：profile stars=6、results 2 条（island-count 100/3 星、island-hanzi 100/3 星）、known_hanzi 山/日/月、daily_usage 160s、daily_limit_minutes=1、parent_note 保存。
- 平台代理适配（已提交）：SSE 被缓冲 → `/stage/events` 轮询 + abort 超时；剥离 ACAO → 沙箱字体 data URI/超时降级且 SW 不预缓存字体；剥离自定义头 → 家长令牌 query 兜底；站点包只含 `site.json`（不放静态 index）；CSP 无 unsafe-eval → 实况脚本用 evaluate 轮询。
