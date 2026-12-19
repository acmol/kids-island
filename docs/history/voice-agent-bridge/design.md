# 常驻语音 Agent 操控站点架构设计（目标 #698 / 关联平台目标 #699）

> 本文记录小小AI启蒙岛作为同路平台「语音 Agent 操控动态站点（AI 浏览器底座）」首个标杆应用的完整设计与安全边界。

## 1. 为什么放弃“浏览器自带识别”升级为“常驻语音 Agent 操控站点”

- 2026-12-19 用户明确指出：纯浏览器 `SpeechRecognition` + 写死词表上限过低，无法理解 4–5 岁小朋友自然口语，也无法像真实老师一样随时对话引导、跳关、动态增关或做后端计算。
- 同路平台现有网页语音通话（`/web/vcall/ws`）实测流量可控：16kHz PCM16 上行（~1.9 MB/分钟）+ 服务端 VAD + 火山 ASR/TTS 下行（24kHz PCM，仅 Agent 说话时下发），半小时合计约 70 MB（公网流量约 ¥0.05）。
- 因此产品架构升级为：**默认全程开启语音通话（用户可显式关闭）+ 主体是专属常驻 Agent + 平时靠 `<4KB` 结构化前端/HTML 状态接口感知（零高频截图）+ 必要时按需单张截图 + 隔离沙箱内安全 JS 注入 + 动态增关与全舞台操控**。

## 2. Task 创建/复用生命周期与多浏览器 `client_id` 仲裁

| 维度 | 绑定键 | 创建时机 | 复用时机 | 孤儿/冲突防护 |
|---|---|---|---|---|
| **专属波波 Agent Task**（平台侧 #699） | `(site_id, user_ref)`（每用户 1 个） | 用户首次在已授权站点开启通话/AI 陪玩，或旧绑定 Task 已被 `clear`/删除 | 同一用户刷新页面、隔天重访、切换 iPad/手机/电脑始终复用同一 Task | 绝不按浏览器标签页建 Task，避免刷新炸出孤儿任务；同一账号下多个孩子档案通过前端状态里的 `profile_id` 切换上下文 |
| **浏览器会话端**（启蒙岛前端） | `client_id`（存 `sessionStorage`，每标签页唯一） | 新开标签页生成，同页刷新保留 | 同页刷新沿用，新开标签页独立 | `FrontendBridgeHub._pick_active()` 按优先级仲裁活跃端：`call_active=true` > `visibility="visible"` > 最近上报时间戳；下发指令可指定 `target_client_id` 精准定向，防多端打架 |

## 3. 前端状态双向通道（常态低流量 + 按需截图 + 安全 JS 注入）

1. **常态低流量状态拉取（Pull）**：
   - 前端在切关、模板发 `stage.state` / `stage.html_summary`、开关浮层、开关通话、可见性变化时，节流（220ms）向 `POST /api/profiles/{pid}/frontend/state` 上报结构化 JSON（单条上限 24 KB，不含截图）。
   - Agent 随时调 `GET /api/profiles/{pid}/frontend/state` 获取当前活跃浏览器端的页面状态、关卡题目、选项、孩子已做动作及 HTML 摘要。
2. **黄金节点主动事件队列（Push/Context）**：
   - 切关（`stage.navigate`）、过关（`lesson.completed`）、答错/开口（`stage.wrong` / `child.speak`）、动态增关（`lesson.created`）自动写入 `GET /api/profiles/{pid}/agent/events` 环形队列并附带精简前端快照。
3. **按需单张截图（On-Demand Capture）**：
   - Agent 仅在确需看视觉画面时调 `POST /api/profiles/{pid}/frontend/screenshot/request`，后端向活跃端发 `stage.capture`，前端抓一张压缩 PNG data URL 回传至 `POST /api/profiles/{pid}/frontend/screenshot`（上限 650 KB，仅保留最近 5 张），平时 0 截图流量。
4. **安全沙箱 JS 注入（`stage.eval`）**：
   - Agent 调 `POST /api/profiles/{pid}/frontend/eval` 下发短 JS（≤16 KB），前端严格只在 `sandbox="allow-scripts"` 的模板 `iframe` 内执行（无 `allow-same-origin`，无法访问父窗口 `document.cookie` / `localStorage` / 家长算术锁 / 同源 API）；非模板沙箱舞台直接拒绝执行。
   - 在 `site.json` 中 `eval_in_stage_sandbox` 显式标记 `needs_approval: true`，未来对第三方站点开放时必须经站长/管理员审批。
5. **动态新增关卡（`/api/courses/dynamic/lessons`）**：
   - 持久化至 `/data/kids.db` 的 `dynamic_lessons` 表（适应容器只读根文件系统，按 `owner_id` 严格隔离），支持模板关与自定义 HTML 关，自动并入选课目录（第 99 周「波波现场定制关」），支持一键 `navigate_now=true` 立即打开并正常记分攒星。

## 4. 必须开口说话玩法与现有小游戏语音赋能

- **新模板 `speak_quest` + 3 阶 15 关（`courses/island/weeks/speak_quest.json`，week 31–33）**：
  - `type="say"`：念字/念词/数字口令/童谣短句/自由表达，支持常驻通话 Agent 直接语义判题（`stage.act("voice_answer", {accepted, spoken, feedback})`）与转写匹配双通道，并配温和的家长确认兜底；
  - `type="energy"`：直接复用常开通话麦克风的本地 RMS 音量电平（0 额外带宽）驱动吹大泡泡、吹转小风车、叫醒瞌睡小熊、唱亮七色彩虹、吹跑小乌云 5 类绘本动效，并配无麦按住兜底。
- **现有小游戏统一接入**：`count_bond`（数字/四则/凑数）、`flash_card`（念字词）、`pattern_strip`（图案颜色名称）均接入 `Kit.reportState` 与 `stage.act("voice_answer")`，并在既有按钮行内嵌紧凑开口提示胶囊，不增加垂直行高，保留全部原有点击玩法。
