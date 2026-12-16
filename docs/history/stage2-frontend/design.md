# 阶段 2 设计说明与决策记录（全屏绘本游戏级前端主舞台）

对应目标：#647；对应阶段 1 后端：#620（PR #1）。基准文档：`docs/architecture.md` §1 视觉红线与 §2 正交展示模型、`docs/backend.md` 统一指令协议。

## 1. 总体结构

```text
frontend/
  index.html            全屏场景 + 主舞台 + 独立字幕轨 + 抽屉/换装/家长锁/看板/休息层
  styles.css            100dvh 网格、绘本视觉、积木按压按钮、波波动效、弹层与响应式
  app.js                状态机：初始化、选课、SSE、命令分发、记分、换装、家长看板、护眼
  js/api.js             fetch 封装（同源、JSON、错误状态）
  js/audio.js           Web Audio 音效引擎 + 独立语音字幕轨（audio_url 优先 → 浏览器 TTS）
  js/stage.js           四态互斥主舞台（sandbox iframe / image / video / companion）
  js/companion.js       波波 SVG 与状态机（呼吸/眨眼/开心/思考/说话/困倦 + 5 种配饰）
  js/rewards.js         星星飞罐、礼花 canvas、奖励弹窗
  js/icons.js           静态 SVG 图标
  manifest.webmanifest  PWA 清单（standalone、图标、主题色）
  sw.js                 Service Worker（应用外壳缓存；API/SSE/课程/模板/字体直连）
  fonts/                站酷快乐体 ZCOOL KuaiLe（SIL OFL 1.1，1.5MB，随仓库离线可用）
  assets/companion-valley.svg
  icons/                SVG + 192/512 PNG 图标
templates/stage_count.html   阶段 2 演示用数数互动模板（遵守 StageBridge 契约）
courses/island/              演示课程包（7 节课覆盖四类主舞台 + 5 个配饰 + 音频/图片/视频）
```

后端承接 `frontend/`：在 `backend/app/main.py` 所有 API 与 `/templates` `/media` `/courses` 之后挂载根路径 `StaticFiles(html=True)`，让同一个容器同源提供 PWA 与 API；`Dockerfile` 复制 `frontend/`。

## 2. 关键决策与备选方案

### D1 原生 ES Modules，不引入前端构建链
- 决定：纯 HTML/CSS/ES Modules/SVG，无 npm 构建产物；由 FastAPI 同源托管。
- 理由：站点沙箱是单后端镜像，减少 CI 与部署复杂度；所有资源离线自包含；浏览器原生支持 ES Modules 与 Web Animations。
- 否决：Vite/React（增加构建产物同步、Node 工具链与部署风险，本阶段无复杂组件状态需求）。

### D2 正交两层：CSS Grid 固定比例 + 独立 DOM
- 决定：`.app` 为 `100dvh` 网格，主舞台行 `81fr`、字幕轨行 `19fr`（含 10px 间距和 22px 内边距）；字幕轨是独立 `<section>`，任何 `subtitle.speak` 只改字幕 DOM 与音频引擎，不触碰 `#stage-view`。
- 实测：1024×768 / 1180×820 / 768×1024 / 1280×800 四套视口下主舞台高度占视口 **77.6%～78.9%**（要求 75%～85%），`scrollWidth/scrollHeight == 视口`，无重叠无越界。
- 否决：绝对定位浮层（难以保证不同长宽比下不遮挡）或按屏幕写死像素（iPad 竖屏/桌面易溢出）。

### D3 沙箱 iframe + StageBridge 协议
- 决定：`template`/`html` 统一用 `sandbox="allow-scripts"` 的 `srcdoc` iframe，禁用 `allow-same-origin`；父页面在模板 HTML `<head>` 后注入引导脚本，先行写入 `window.supai.args` 并在模板未自定义 `StageBridge` 时提供默认实现，同时监听父页面 `stage.act` 消息调用当前 `window.StageBridge.onAct`。模板自定义 `StageBridge`（如 `sample_tap`、`stage_count`）会覆盖默认实现，`emit` 通过 `postMessage({source:"kids-island-stage", stage, data})` 上报。
- 安全：父页面只接受当前激活 iframe 的 `event.source` 消息；子页面无法访问父 DOM/存储/同源接口（唯一网络例外：帮助中文显示而放行的 `/fonts/` 静态字体响应，带 `Access-Control-Allow-Origin: *` 与 `OPTIONS` 预检支持，仅字体文件）。
- 测试环境适配（2026-12-16 实测平台站点代理）：平台代理会剥离后端的 `Access-Control-Allow-Origin` 头，沙箱 iframe 从 opaque origin 取 `/fonts` 会被 CORS 拦；因此 `stage.js` 启动时 fetch 一次字体并转为 data URI 注入每个模板/HTML 的 `srcdoc`（平台 CSP `font-src 'self' data:` 允许）。平台 CSP `frame-src 'none'` 经真实 Chromium 验证不拦 `srcdoc` iframe。
- 否决：把模板注入主文档（XSS 风险）；`allow-same-origin + allow-scripts` 同时开启（沙箱逃逸风险）。

### D4 字幕/语音双轨
- 决定：`SubtitleTrack` 独立管理文字、语气标签、音频。有 `audio_url` 时用 `new Audio()` 播放课程包音频；无音频或加载失败/播放被拒时降级 `speechSynthesis`（`zh-CN`, rate 0.95），并用按文本长度估算的计时器兜底结束说话态（无头环境 voices=0 或静音时不会卡在“说话中”）。视频 `play` 时立即暂停旁白并取消 TTS，状态切换为 `video-muted` 并显示“视频声音播放中 · 旁白静音”；视频播放期间到达的新字幕只更新文字并挂起，暂停/结束后再播放；用户可用喇叭按钮整体静音/恢复。
- 否决：只有 TTS（无课程原声）；只有音频文件（没有配音的课程就无声）；在视频播放时用同一音量叠播（双声道冲突）。
- 测试环境适配：平台 `site_proxy.py` 会把响应缓冲成完整字节再返回，SSE `/stage/stream` 不会流式到达；前端在 SSE 之外每 600ms 轮询后端已有的 `GET /api/profiles/{pid}/stage/events?after=` 兜底，按事件 id 幂等去重，因此字幕/`stage.act` 在代理后照常生效（本地也验证了 SSE 完全被阻断的用例）。

### D5 波波 SVG 与配饰
- 决定：单套 SVG 角色，用 CSS 类驱动状态：呼吸（body-group）、眨眼（eyes）、说话（嘴部交替 + 更快呼吸）、开心跳起与爱心闪光、思考歪头与气泡、困倦闭眼打哈欠与 Zzz。配饰为 SVG 分组（恐龙帽 `dino_hat` / 太空盔 `space_helmet` / 魔法帽 `magic_hat` / 博士镜 `doctor_glasses` / 小皇冠 `crown`），同一时间穿一件，穿戴选择按档案存 `localStorage`（`kids-island:outfit:<pid>`）；解锁状态以“后端 `profile.unlocked_outfits` ∪ 星星数 ≥ 课程包 `stars_required`”计算，默认免费恐龙帽（0 星）已解锁。
- 理由：无需位图资源，任意分辨率清晰，动效连续，CSS 状态 легко测试；配饰解锁仍由后端星星权威数据驱动。
- 否决：逐帧图片（体积大、iPad 不锐利）；把穿戴状态写后端（阶段 1 无此字段，且属表现层偏好）。

### D6 演示课程包 `courses/island/`
- 决定：新增独立演示包（不改 `sample` 包语义）：`stage_count` 模板课 2 节（恐龙蛋/星星两套参数）、内联 HTML 识字课 2 节、`rainbow-scene.svg` 图片课、`flower.mp4/webm` 科普短片课（CC0，MDN interactive-examples）、`dino-valley.svg` 波波陪伴课；配饰阈值 0/3/4/5/6 星。
- 音频：图片课 `audio_url: audio/welcome.wav`（Python 生成 3 秒轻柔旋律，真实文件）用于验证课程音频优先路径；其他课程无音频，用于验证 TTS 降级路径。
- 字体：站酷快乐体 TTF（1.5MB）随前端打包，避免测试/离线环境无中文字体变豆腐块；OFL 许可证放 `frontend/fonts/OFL.txt`。
- 否决：下载外部视频依赖（测试环境无公网出站）；把视频/音频转成 base64 内联（体积膨胀且不可缓存）。

### D7 家长看板与算术锁
- 决定：令牌只保存在 JS 内存（含过期时间），不写 localStorage / sessionStorage / cookie；401/403 自动退回算术锁。看板全部由 `GET /api/parent/profiles/{pid}/report` 实时数据渲染：总星星、闯关次数、已完成课程、已认汉字、待攻克错题、今日游玩、四领域正确率、最近 7 天柱状图、薄弱点/错题小本本；设置表单 PATCH 每日时长（1–180 分钟）、难度、家长叮嘱。所有动态文本用 `textContent` / `input.value` 渲染，杜绝存储型 XSS。
- 否决：前端本地统计（会与后端 SQLite 不一致）；把令牌存 localStorage（XSS 时可被窃取）。

### D8 护眼计时与休息界面
- 决定：页面可见且未在休息时每秒累计，每 5 秒向后端 `POST /playtime` 上报一次；后端返回 `reached`（或 SSE `stage.show kind=companion scene=sleepy`）时弹出全屏休息层：暮色星空 + 困倦波波 + 20 秒倒计时，倒计时结束才可点“我休息好啦”；同一会话只自动弹一次，休息期间停止累计。服务端 `daily_usage` 为权威，刷新后若已超限会再次提醒。
- 否决：纯前端计时（刷新清零可绕过）；秒级请求（浪费）。

### D9 PWA 与 Service Worker
- 决定：`manifest.webmanifest`（standalone、192/512 图标、主题色、中文名）；`sw.js` 缓存应用外壳与静态资源，导航网络优先回退缓存；API/`_supai`/模板/课程/媒体/字体不拦截，保证实时数据与沙箱字体 CORS 正常。
- 注意：字体被 SW 拦截时会在 opaque origin 下触发缺 OPTIONS 的 CORS 预检（实践中发现），因此显式放行 `/fonts/`，版本号 `kids-island-shell-v3`。

### D10 后端最小改动
1. `config.py` 增加 `frontend_dir`（`KIDS_FRONTEND_DIR`，默认仓库 `frontend/`）。
2. `main.py` 根路径挂载 `_FrontendStatic(html=True)`：`index.html/sw.js/manifest.webmanifest` 加 `Cache-Control: no-cache`；`/fonts/*` 加 `Access-Control-Allow-Origin: *` 及 `OPTIONS` 204；保持原有 API 与静态路径优先匹配（测试覆盖 `/api/courses` 不被根挂载吞掉）。
3. `main.py` `POST /api/stage/navigate` 用 `resolve_url(pack_id, audio_url)` 把课程包相对音频路径解析为 `/courses/<pack>/...`（阶段 1 漏了这步，导致音频 404 只能走 TTS）；补后端测试。
4. `Dockerfile` 复制 `frontend/`。
5. 阶段 1 测试更新：新增课程包与配饰导致 `packs` 清单和 3 星/9 星解锁清单变化，按新增内容更新精确断言；单测夹具忽略 1.7MB 演示视频复制以节省 `/tmp`。

## 3. 与架构文档对照
- 对照 `docs/architecture.md` §1：100dvh 满屏、暖色绘本场景、软糖/木质立体按压按钮（热区 ≥56px）、Web Audio 音效、星星飞罐 + 礼花、活伙伴多动效、iPad 横竖屏 Playwright 截图。未改架构红线。
- 对照 §2：四态互斥主舞台 + 独立叠加底部语音字幕轨；视频自动避让；角落极简控制（顶部右侧三个胶囊按钮，不占主舞台内容区）。
- 仓库无 `docs/core-constraints.md`，本任务未新增跨端约束文件，按架构文档与平台规范执行。

## 4. 可观测与排障
- 前端全局只读调试入口：`window.__kidsIsland.getState()`（profile/星星/舞台状态/字幕状态/奖励计数/SSE 状态/护眼状态/当前图层，**不含令牌**）。
- DOM 标记：`body[data-ready]`、`body[data-sse]`、`#main-stage[data-stage-kind]`、`#stage-view[data-stage-kind]`、`#stage-view[data-stage-token]`、`#image-stage[data-zoom]`。
- 控制台日志统一前缀 `[kids-island]`（模板加载失败、未知指令、心跳失败、boot 失败等）；服务端保留 uvicorn 访问日志与既有 `lesson.result profile=...` 业务日志。
- 常见问题定位：主舞台空白看 `__kidsIsland.getState().stage` 与 `#stage-view` HTML；字幕不响看 `subtitle.source/mode/ttsCalls/audioPlays`；护眼看 `playtime.reached` 与 `restOpen`；家长锁看 `parentUnlocked` 与网络 403。

## 5. 未验证项与风险
- 真机 iPad Safari（含真实系统中文 TTS、iOS 全屏 PWA 安装、触摸手感）无法在本环境验证，列为未验证项。
- 测试环境为平台临时站（`*.simishu.ai`），依赖平台 `sites_backend` 与 GHCR 镜像构建；正式部署与转正不在本任务范围。**2026-12-16 实测**：镜像构建成功、CI 全绿，但平台 `sites_backend` 管理员开关未开启，`publish_site` 返回 403 `SiteNotAllowed`；`test.simishu.ai` 当前仅支持静态站。因此测试环境实测暂无法执行，已在目标 #647 登记待决策 #224，本地真实 FastAPI+SQLite+Chromium 证据已备齐（`frontend_tests/test_stage2_e2e.py`），测试环境脚本已写好并在本地演练通过（`frontend_tests/test_testenv_live.py`）。
- 课程包仅作阶段 2 演示，不替代阶段 3 的 6 个正式模板与阶段 4 的完整 12 周内容。
