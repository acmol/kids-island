# 小小AI启蒙岛 · 总体系统架构与设计规范

> 本文档为 `acmol/kids-island` 的统一架构基准，适用于所有后续分阶段开发与验收任务。

## 1. 定位与核心设计铁律

1. **全屏游戏级体验（一号红线）**
   - 严格锁定 `100dvh` 全屏视口，适配 **iPad 横屏（1024×768 / 1180×820）与竖屏（768×1024）** 及桌面浏览器，防滚动乱跳、防长按选字、防双击缩放。
   - **视觉风格**：绘本级暖色护眼场景画布（奶油黄/天蓝/薄荷绿/蜜桃橙，带天空云朵前景层次），拒绝“白底灰框管理后台感”。
   - **触控手感（Game Feel）**：按钮与卡牌采用有厚度的软糖/木质积木立体按压反馈（热区 ≥ 56px），带 0ms Web Audio 清脆音效、答对星星飞罐 + 礼花动效、答错温柔轻晃 + 分步引导（不刺眼不打击）。
   - **活的伙伴**：小 AI 伙伴「波波」具备呼吸、眨眼、开心跳起、思考歪头、说话动嘴、困倦打哈欠等多种微动效。
   - **视觉自审强制要求**：所有前端与模板交付必须经 Playwright 在 iPad 横屏与竖屏实际渲染截图验收。
2. **无 AI 也能完整人工游玩**
   - 课程目录、HTML 交互模板、图片、视频、记分、星星解锁、错题本、每日时长与家长统计 **100% 由确定性程序代码完成**。
   - 不依赖大模型也能随时手动点开全部课程和素材流畅玩、正常记分。
3. **固定框架 × 教学大纲彻底解耦**
   - 固定引擎与通用模板绝不写死任何具体题目或年龄段；修改 `curriculum/*.yaml` 教学大纲并重跑生成器，即可重新生成标准课程包并直接在框架中游玩。
4. **以用促建打磨同路动态站点与站点授权**
   - 部署目标为**同路（tonglu / supai）动态站点**（全屏 PWA 体验）；复用 `/_supai/whoami` 登录态，并通过 `site.json` 权限声明 + 站长/用户一次性授权安全调用本站点专属 Task 与语音代理接口（绝不将任何 API Key 写进前端或仓库）。
5. **零识字幼儿全语音原则（每一关关键信息必须语音化，目标 #1079）**
   - 面向 4～6 岁完全不识字的小朋友，**每一关、尤其是前序与低龄启蒙关卡的全部关键信息都必须用清晰温暖的口语语音说出来**，严禁依赖屏幕纯文字理解玩法、选项或错误原因；
   - 全部模板与宿主必须覆盖 6 大强制语音环节：
     1. **进关开场规则与首题自动朗读**：进关自动用儿童口语完整说出“怎么玩 + 题目关键信息”，严禁朗读工程字段/编号；
     2. **切题/切步骤自动朗读**：切换到下一题或新阶段（含实验结论解锁、测试阶段 AI 猜测气泡）立即自动播报新内容；
     3. **选项/卡片/积木/按钮防误触点读**：凡带有孩子需理解文字含义的选项、分类按钮、积木、实验步骤、剧情创意卡与图片说明，必须通过 `Kit.attachSpeakBtn` 提供防误触小喇叭点读（`stopPropagation` 绝不误提交），同时在盲听辨字/辨音测试中严守 `#702` 零泄题红线；
     4. **关键提示与显眼重读入口**：顶栏常驻 `🔊 读题` 重读按钮（`[data-testid="kit-read-aloud"]`），底部波波头像与提示气泡支持随时点击重读，全模板统一支持 `stage.act` `read_aloud`；
     5. **答对/答错具体原因语音反馈**：答错不只给音效或震动，必须温柔说出具体错因或下一步引导提示；
     6. **通关结算、3 选 1 下一关推荐卡与选课抽屉点读**：通关自动播报鼓励与 3 选 1 下一关推荐名称，推荐卡与选课抽屉关卡卡均带防误触小喇叭点读；
   - **防重叠打断与单一音频仲裁（#821）**：新语音立即打断旧语音，切关无条件清零残留/排队语音，并与实时 AI 语音通话严格遵守 `用户开口 > AI 助手波波说话 > 站点本地播报` 零叠音原则；由 `tools/check_illiterate_kids_voice_guardrails.py` 静态门禁与 E2E 回归测试持续守护。

---

## 2. 前台正交展示模型

前台由**互斥主舞台层**与**独立叠加的底部语音字幕轨**组成：

- **上方主舞台（占屏 75%～85%，四态互斥切换）**：
  1. `template` / `html`：渲染提前写好的通用 HTML 交互模板，或 AI 现场改题生成的微调 HTML；
  2. `image`：高清绘本插画、象形字图、科普图解、实物照片；
  3. `video`：儿歌、科普短片、生活习惯动画；
  4. `companion`：无具体素材时的动画伙伴陪伴态。
- **底部常驻语音 + 字幕轨（独立叠加）**：
  - 无论主舞台播放 `template`/`html`、`image` 还是 `companion`，底部均允许独立同步更新字幕与播放语音，**绝不打断或重刷主舞台交互状态**；
  - 当主舞台播放 `video` 时，自动避让/静音 AI 旁白，防止双声道冲突。
- **极简角落控制栏**：
  - 人工选课目录入口、星星/换装罐、护眼计时与算术锁家长看板收拢在角落悬浮图标中，不抢占儿童视觉焦点。

---

## 3. 统一前后台与 AI 操控指令协议

前端人工菜单点播、站点后端与同路 AI 导演全部共用同一套指令协议：

### 3.1 下行展示与操控指令（Backend / AI → Frontend）

```json
// 1. 切换主舞台（HTML 模板 / AI 现场微调 HTML / 图片 / 视频 / 伙伴态）
{ "op": "stage.show", "kind": "template", "template": "count_bond", "args": { "theme": "dino", "target": 5 } }
{ "op": "stage.show", "kind": "html", "html": "<div>...AI现场微调题目...</div>" }
{ "op": "stage.show", "kind": "image", "src": "/media/rainbow.svg", "caption": "彩虹的七种颜色" }
{ "op": "stage.show", "kind": "video", "src": "/media/brush-teeth.mp4", "autoplay": true }
{ "op": "stage.show", "kind": "companion", "scene": "dino_valley" }

// 2. 独立控制底部语音与字幕轨（不重刷主舞台）
{ "op": "subtitle.speak", "text": "小恐龙藏了 5 颗蛋，我们点一点一起数吧！", "audio_url": "/courses/age-4-5/audio/w1-01.mp3", "mood": "happy" }

// 3. 局部联动操控当前已打开的 HTML 模板（高亮/演示/庆祝，不重刷整页）
{ "op": "stage.act", "action": "highlight_steps", "payload": { "steps": [1, 2, 3, 4, 5] } }
```

### 3.2 上行游玩与记分事件（Frontend → Backend）

```json
// 单题/关卡结算
{
  "event": "lesson.result",
  "lesson_id": "w1-math-1",
  "domain": "math",
  "template": "count_bond",
  "score": 100,
  "stars": 3,
  "attempts": 3,
  "wrong_count": 0,
  "hints_used": 0,
  "duration_sec": 42,
  "wrong_details": []
}

// 实时行为信号（用于触发黄金节点状态注入）
{ "event": "stage.wrong", "lesson_id": "w2-math-2", "consecutive_wrong": 2, "selected": 6, "expected": 5 }
{ "event": "stage.idle", "lesson_id": "w2-math-2", "idle_sec": 22 }
{ "event": "child.speak", "transcript": "我想换成消防车数数" }
```

### 3.3 游戏结束主动通知与 `stage_kind=html` 标准 `postMessage` 协议（#713）

为让常驻站点助手在每个小游戏玩结束时第一时间感知结果并鼓励孩子，同时严格控制模型 token 与流量消耗，启蒙岛统一执行以下事件推送原则与协议：

1. **克制推送原则（核心纪律）**：
   - **仅在整局游戏结束 / 通关**（等极少数必须助手立即响应的重要节点）通过同路站点 SDK（`window.SupaiSiteSDK` → `POST /_supai/agent/state`，`notify_agent: true` + `event_summary`）向常驻站点助手主动推送**唯一一条**极简结构化通知。
   - **绝不推送高频微事件**：单步点击、每道小题中间进度（`game_progress`）仅在前端限流静默写入状态快照，**永不触发 `notify_agent: true`**，只有孩子主动开口或助手按需查询状态时才读取快照。
   - **同局幂等防重**：无论是内置小游戏模板（全部 9 套模板 + 课程内置 HTML，统一经 `lesson.result` 出口）还是 AI 现场生成的 HTML 小游戏，同一局结束（同一 `stageToken` + `run_id`）至多发送 1 次通知，同时施加 1200ms 冷却防刷保护。

2. **`stage_kind=html` 沙箱小游戏标准 `postMessage` 协议（`protocol: "kids-island-game"`, `version: 1`）**：
   - AI 通过 `stage_command`（`kind: "html"`）或 `remix_lesson` 现场编写的小游戏运行在 `sandbox="allow-scripts"`（无 `allow-same-origin`）隔离 iframe 内。
   - **方式 A（零依赖原生 `postMessage`，推荐直接复制）**：
     ```html
     <script>
       // 仅在整局游戏通关/结束时调用一次（切勿在单步点击或每道小题时调用）
       function reportGameFinished() {
         window.parent.postMessage({
           type: "kids-island:game_finished",
           protocol: "kids-island-game",
           version: 1,
           data: {
             game_name: "小熊森林数数",   // 游戏名称（<=60字）
             run_id: "bear-count-1",     // 可选，同一局保持不变用于幂等去重；点击“再玩一局”时可换新 id
             cleared: true,              // 是否通关（boolean）
             reason: "cleared",          // cleared | completed | win | finished | failed | timeout | quit | stopped
             score: 100,                 // 可选，0..100
             stars: 3,                   // 可选，0..3
             correct_count: 5,           // 可选，答对题数
             total_count: 5,             // 可选，总题数
             wrong_count: 0,             // 可选，错误次数
             duration_sec: 18,           // 可选，耗时（秒）；也兼容 duration_ms
             note: "连续答对5题！"        // 可选，简短补充（<=80字）
           }
         }, "*");
       }

       // 可选：静默上报阶段进度（仅更新前端本地快照，绝不触发助手推送，限流 >=1s/次）
       function reportProgress(step, totalSteps, correctCount) {
         window.parent.postMessage({
           type: "kids-island:game_progress",
           protocol: "kids-island-game",
           version: 1,
           data: { game_name: "小熊森林数数", step: step, total_steps: totalSteps, correct_count: correctCount }
         }, "*");
       }
     </script>
     ```
   - **方式 B（宿主自动注入的辅助对象 `window.KidsGame`）**：
     ```javascript
     window.KidsGame && window.KidsGame.finish({
       game_name: "小熊森林数数", cleared: true, score: 100, stars: 3,
       correct_count: 5, total_count: 5, duration_sec: 18
     });
     window.KidsGame && window.KidsGame.progress({ step: 2, total_steps: 5, correct_count: 2 });
     ```

3. **宿主安全校验边界（`frontend/js/game-finish-bridge.js`）**：
   - **来源校验**：强制 `event.source === activeIframe.contentWindow`（拒绝来自主窗口、其他 iframe 或已销毁旧舞台的伪造消息）。
   - **协议与版本校验**：校验 `protocol === "kids-island-game"`、`version === 1`；若携带 `nonce` 必须匹配当前舞台实例随机下发的 `stageNonce`。
   - **体积与字段白名单**：整条消息 UTF-8 体积 `<= 4096` 字节，所有字段按白名单做类型/数值范围裁剪，并清洗脱敏 `Bearer` / `cookie` / `token` / `parent_token` 等敏感片段。
   - **防重与防刷**：同局幂等去重 + 1200ms 结束冷却 + 单舞台上限（20 次）+ 进度 1000ms 节流；异常拦截均写入脱敏诊断日志与 `window.__kidsIsland.getState().gameFinish`。

---

## 4. 后台确定性业务与状态注入桥

### 4.1 确定性后端（FastAPI + SQLite）

- **课程与资产服务**：读取 `courses/<pack_id>/course-pack.json`，对外提供周次/领域/关卡目录、模板清单、媒体文件服务。
- **记分与统计引擎**：持久化孩子档案（按 `/_supai/whoami` 隔离，本地开发默认 `local_owner`）、答题明细、累计星星与换装解锁、四大领域正确率、错题本、已认汉字表、每日游玩时长与护眼上限。
- **家长后台 API（算术锁保护）**：输出成长画像与薄弱点、保存每日时长/难度模式/本周家长叮嘱。
- **AI 桥接适配层（Adapter）**：抽象 `AIProvider` 接口——M1/M2 支持本地 Mock / 规则引擎无缝联调；M3 切换为同路站点授权桥（调用本站点专属 Task API + 语音代理）。

### 4.2 状态注入桥（Program → AI）

| 注入类型 | 触发条件 | 行为策略 |
|---|---|---|
| **定期/切页静默同步** | 每 2～3 分钟或切换关卡/媒体 | 仅更新上下文快照，**不打断**孩子专心游玩 |
| **黄金触发 ①：过关收尾** | 完成关卡或视频/绘本 | 注入战绩摘要，AI 语音夸奖并快速导航下一项 |
| **黄金触发 ②：连续卡壳** | 同题连错 ≥ 2 次，或无操作 ≥ 20 秒 | 注入卡点详情，AI 温柔开口引导，必要时现场改题或发 `stage.act` 分步演示 |
| **黄金触发 ③：孩子主动开口** | 孩子语音说话或点击伙伴头像 | 自动携带当前舞台状态、最近 3 步操作与总分注入给 AI |
| **黄金触发 ④：护眼到点** | 累计游玩达到每日时长上限 | 注入今日汇总，AI 用伙伴困倦口吻温柔道别收尾 |

---

## 5. 首批 6 个通用 HTML 交互模板契约

所有模板独立存放于 `templates/<template_id>.html`，统一遵守以下契约：
- 通过 `window.StageBridge.init(args)`（兼容 `window.supai.args`）接收标准化 JSON 数据；
- 通过 `window.StageBridge.onAct(action, payload)` 响应局部联动指令（如逐个高亮、步进动画、庆祝）；
- 通过 `window.StageBridge.emit(eventName, data)` 上报答题结果与实时信号（连续答错、卡壳提示请求等）；
- 零外部 CDN 依赖、触控优先、自带 Web Audio 清脆音效。

| 模板 ID | 核心交互能力 | 4～5 岁首期典型用法 | 换大纲后可复用方向 |
|---|---|---|---|
| `count_bond` | 点击高亮点数、分堆凑数、分步带数动画 | 10 以内恐龙蛋计数与分合 | 20 以内凑十法、乘法分组 |
| `pattern_strip` | 排排队序列补全推理 | ABAB / AABB / ABC 图形规律 | 数字规律、英文颜色序列 |
| `flash_card` | 象形/图文演变卡 + 听音找字 | 64 个高频汉字象形认读 | 英语自然拼读卡、百科动物卡 |
| `story_theater` | 分幕图文绘本 + 关键字点读 + 分支选择 | 4 要素共创故事、好习惯情景剧 | 英语情景剧场、历史小故事 |
| `block_maze` | 网格地图 + 图形积木（顺序/循环）+ 步进调试 | 小机器人走迷宫、抓虫子改错 | 条件判断迷宫、坐标训练 |
| `classify_lab` | 样本投喂分类 + 特征观察 + 测试纠错闭环 | 教小 AI 认水果/会飞的动物 | 垃圾分类、物体属性归类 |

---

## 6. 语音双轨策略（安全无密钥泄露）

1. **固定课程包配音（预生成）**：运行 `generator/build_course.py` 时，可选调用服务端/构建环境配置的火山引擎 TTS 批量预生成温柔童趣音频文件存入课程包，无 AI 模式下 0ms 延迟、零机械音。
2. **实时 AI 对话与现场改题配音**：运行时站点不持有任何密钥，通过同路站点授权模型声明 `voice:tts` / `voice:asr` 权限调用平台代理；离线/异常时自动降级到浏览器原生语音合成。
