# 启蒙岛纯语音游玩通用按钮交互桥与 AI 注入计分边界整体设计（目标 #987）

> 面向 4～5 岁起步儿童「语音陪玩 + 确定性游戏舞台」的全站系统性设计文档。

---

## 一、背景与四大现场痛点根因

| 序号 | 现场痛点 | 精确代码根因 |
|---|---|---|
| 1 | 孩子在 `w08-coding-classify`（会飞 vs 不会飞）口头说「会飞的」，助手只能纯聊天，无法替点按钮 | 全站缺少“零污染语义按钮暴露 → 结构化语音点击执行”通用通道。 |
| 2 | `site_agent_get_state` 只扫到 6 个外壳固定按钮，拿不到模板内选项；`get_stage_state` 也不含模板按钮清单 | 游戏模板运行在 `sandbox="allow-scripts"` `srcdoc` 隔离 iframe（opaque origin `null`），平台 `/_supai/sdk.js` 跨域无法扫 iframe 内部 DOM；`GET /api/agent/state` 读取的 `StateBridge`（`frontend/js/bridge.js`）未同步沙箱按钮清单。 |
| 3 | 助手调 `site_agent_inject_js` 或 `frontend_eval` 只读看一眼按钮，立即触发 `tainted_by_ai=true, taint_reason="sandbox_js_injected"` 并弹出「波波协助/注入中 · 本局默认不计星」 | `backend/app/main.py:_dispatch_stage_eval`、`frontend/app.js:3372`（`supai:agent-js-injected`）和 `frontend/js/stage-eval-action.js` 对所有 JS 探查不分读写一刀切标污点并弹生硬技术提示。 |
| 4 | 干净新局 `w10-coding-stairs` 正常通关仍残留上一局「波波协助/注入中」角标并误弹「本局含协助注入，默认不计星」；`frontend_eval` 偶发 `timed_out:true` | ①`frontend/app.js:1949-1969` `applyCommand(stage.show)` 仅对 `html`/`companion` 重置 `state.gameSession`，漏掉了 `template` 分支导致跨局残留旧 `sessionId` 与 `taintedByAi:true`（引入自 commit `b0af8f8b` / PR #21）；②`agent_bridge.py` 30 分钟过时旧通话标签页劫持 `target_client_id`，且 SSE 降级轮询 3~5s 慢于默认 2s 等待。 |

---

## 二、三层工具职责分工架构（杜绝助手用错工具）

```text
孩子开口说话（语音通话）
   │
   ├─► 第一层 · 读当前画面与模板按钮（零污染、首选）
   │     • 站点 API：GET /api/agent/state（get_stage_state）
   │       天然返回顶层 interactive_actions[] + stage_context + voice_interaction_ready
   │     • SDK 动作：site_agent_control(kind="action", action="get_stage_actions")
   │     • 严禁依赖 site_agent_get_state 扫沙箱 iframe，严禁把 frontend_eval / site_agent_inject_js 当日常看按钮工具
   │
   ├─► 第二层 · 孩子口头说出选项/指令替点按钮（一等公民、零污染、正常计分）
   │     • 站点 API：POST /api/agent/stage/interact（click_stage_action）
   │     • SDK 动作：site_agent_control(kind="action", action="click_stage_action")
   │     • 支持 action_id 精确点击、label/query 语义同义词/数字/方向/位置匹配、1-based index
   │     • 触发模板原生 .click()：完整保留软糖动效、0ms 音效、答题判分、星星奖励与学习记录落库
   │     • 多候选歧义不乱点：返回 ambiguous:true + candidates 引导波波简短追问确认
   │     • 绝对零污染：tainted_by_ai=false, js_injected=false
   │
   └─► 第三层 · 现场魔改剧场 / 自定义改画（仅模板外创意）
         • 平台直连 / 站点能力：site_agent_control(kind="action", action="stage_eval") / site_agent_inject_js / stage_command(kind="html") / remix_lesson（已与 #989 协同摘除 site.json 中重叠慢速队列接口 frontend_eval / get_frontend_eval，后端兼容端点保留但标记 deprecated 并具备只读校验与离线快退）
         • 只读探查（readonly:true 或严格静态无写操作 + 运行期 DOM 无变更）：不污染计分、不弹角标
         • 真正写操作改画：触发默认清零安全阀，显示儿童友好温和角标「波波魔法改题中 · 自由玩耍模式」
```

---

## 三、`tainted_by_ai` 状态机与文案判定矩阵

| 操作类型 | 典型调用路径 | `tainted_by_ai` | `js_injected` | 计星与学习记录 | 界面角标 / 提示文案 |
|---|---|---|---|---|---|
| 只读感知状态与按钮 | `get_stage_state` / `get_stage_actions` | `false` | `false` | 正常计星与落库 | 无角标 |
| 纯语音代点按钮 | `click_stage_action` / SDK `click_stage_action` | `false` | `false` | 正常计星、记学习记录与错题本 | 仅 380ms 软糖光晕 `.ki-voice-hit`，无污点角标 |
| 只读 JS 探查（通过静态只读校验且 DOM 无变更） | `frontend_eval(readonly=true)` / 纯读查询 / 只读 `supai:agent-js-injected` | `false` | `false` | 正常计星与落库 | 无角标 |
| 伪装只读夹带写操作（安全绕过防御） | `frontend_eval(readonly=true, code="...click()...")` | 拦截（HTTP 422） | 拦截 | 拒绝执行，返回 `readonly_violation` | 不执行 |
| 真正写操作改画 / 自定义魔改 | 写操作 `frontend_eval` / 写操作 `supai:agent-js-injected` | `true` (`sandbox_js_injected` / `host_js_injected`) | `true` | 默认 0 星（可按双 ack 走 `keep_score_after_js_inject`） | 温和儿童角标：「波波魔法改题中 · 自由玩耍模式」 |
| AI 整场自定义 HTML / 改题 | `stage.show(kind="html")` / `remix_lesson` | `true` (`ai_custom_game`) | `false` | 默认 0 星（可按双 ack 走 `award_stars`） | 无生硬技术词 |
| AI 示范 / 代玩模式 | `set_demo_mode(enabled=true)` | `true` (`ai_demo`) | `false` | 单向锁定 0 星，禁保分/发星 | 「波波示范中 · 本局不计星」 |
| 切换任意新模板关 / 重玩 | 选课点击 / 助手 `navigate_stage` / SSE `stage.show(kind="template")` | **强制重置 `false`** | **强制重置 `false`** | 新局独立干净 `game_session`，正常计星 | **强制隐藏旧局角标**；后端同步忽略跨关旧 `session_id` |

---

## 四、全站 23 个游戏模板与壳层语音操作适配矩阵

全站 23 个 `.src.html` 模板 100% 通过共享基座 `templates_src/kit.js`（`Kit.VoiceActions`）自动获得「防抖 `MutationObserver` 零污染语义控件采集 + 题面上下文提取 + 语义/数字/同义词/位置匹配点击 + 歧义保护 + 软糖脉冲反馈」；自定义 HTML 沙箱同步由 `frontend/js/stage.js` `bridgeBootstrap` 提供回退支持；壳层由按需懒加载模块 `frontend/js/voice-stage-bridge.js`（首屏 0 字节开销）统一聚合与路由。

| 模板 / 场景 | 主要交互控件类型 | 语义提取与语音口令支持 | 典型口头指令示例 |
|---|---|---|---|
| `classify_lab` | 分类按钮（`label-*`）、考考小 AI（`start-test`）、猜对啦（`agree`） | 自动提取类别名、当前动物/样本名 `sample_name`、特征 `chips`、`agree`/`start-test` 同义词 | 「会飞的」「地上走的」「可回收」「厨余垃圾」「考考小 AI」「猜对啦」 |
| `count_bond` | 数字选项（`choice-*`）、分合/进退位操作钮、提示钮 | 自动补齐 `0~20` 阿拉伯/中文数字与「数字 N」同义词 | 「5」「五」「数字 8」「看推理提示」 |
| `block_maze` | 方向积木（前进/左转/右转/重复）、出发（`run`）、单步（`step`）、撤销/清空 | 自动识别 `data-cmd`/方向词与执行控制同义词 | 「向前走」「左转」「右转」「重复」「出发」「单步」 |
| `pattern_strip` | 纯 SVG 图形选项（`opt-*`，含 `data-key`） | 优先通过 `Kit.VoiceMatch.tokenLabel` / `tokenAliases` 将 `circle:red` 转为「红色圆形」与颜色/形状同义词 | 「红色圆形」「红圆」「蓝色正方形」「第一个」 |
| `hanzi_magic` / `hanzi_grade` | 听发音、选字选项、笔顺/下一字按钮 | 提取汉字、读音按钮与下一步同义词 | 「水」「听一听」「下一个字」 |
| `flash_card` | 听读（`hear`）、演变播放、下一张（`next-card`）、缩略帧 | 提取卡片标题与控制同义词 | 「听一听」「下一张」「看演变」 |
| `pinyin_magic` | 声母/韵母/音节选项、卡片朗读、开始测验 | 自动提取拼音符号与朗读/下一步词 | 「a」「读一读」「开始挑战」 |
| `english_phonics_lab` / `english_reader` | 字母/自然拼读选项、翻页/任务切换、朗读、单词本 | 提取英文词/字母与中英同义词 | 「A」「读一遍」「做任务」 |
| `story_theater` | 关键词、阅读、故事选项（`choice-*`）、下一幕/复述 | 提取选项文案与阶段按钮 | 「选第一个」「下一幕」「去复述」 |
| `ai_theater` | 剧场控制/重玩/自定义动作按钮 | 同步按钮与 `stage.act` 联动 | 「再看一遍」 |
| `science_lab` | 实验动作按钮（`lab-act-*`）、重玩、步骤选项 | 全量扫描当前实验台可见按钮与提示上下文 | 「加热」「加水」「重玩」 |
| `life_math_studio` / `math_lab_g35` / `word_problem_atelier` / `geometry_sandbox` / `data_chart_lab` | 选项按钮（`choice-*`/`geo-choice-*`/`wpa-choice-*`/`mlg-choice-*`/`dcl-choices`）、加减微调、提交/下一题、读题 | 数字/中英符号/操作词自动扩展 | 「12」「提交」「下一题」「读题」 |
| `poetry_garden` / `sentence_builder` / `reading_detective` / `idiom_vocab_arena` | 诗句/词块/推理选项（`rd-opt-*`/`iva-meaning-*`）、检查/重置/朗读 | 提取中文短语与位置序号支持 | 「第一个」「检查」「朗读」「重置」 |
| `speak_quest` | 开口魔法屋语音回合（保持原有专属语音路由优先）与辅助按钮 | 与 `speak_quest` 专属路由无缝共存 | 「听示范」 |
| 壳层全局与弹窗（首页 / 通关 3 选 1 / 护眼休息） | 每日任务/今日推荐卡、通关后 3 选 1 推荐关、再玩一次、选课、回首页、休息好了继续 | 仅扫描当前可见非私密控件，**家长锁/家长看板自动脱敏为空 `[]`** | 「下一关」「第一个推荐」「再玩一次」「选课」「回首页」「休息好了继续玩」 |

---

## 五、提示词与清单变更摘要

1. **`site.json` `api[]`**：
   - 新增免审批接口 `click_stage_action`（`POST /api/agent/stage/interact`），同步纳入 `tools/build_site_zip.py` 发布防丢权守卫；
   - 更新 `get_stage_state` 描述，天然暴露 `interactive_actions` 与 `stage_context`；
   - 与 #989 协同移除重叠慢速队列接口 `frontend_eval` / `get_frontend_eval`，消除助手选错工具诱饵（后端兼容端点仍保留并支持 `readonly` 零污染校验与离线快退）。
2. **`site.json`（`agent` / `site_agent`）与 `backend/app/tonglu.py:SITE_AGENT_SYSTEM_PROMPT`**：
   - 三处保持字节级一致且总长 `<= 4000` 字；
   - 置顶写透「纯语音游玩与三层工具分工（严禁用错工具）」与防误触/歧义追问规则；
   - 同步更新 `state_summary_hint`（`<= 500` 字）。
3. **首屏传输预算保障**：
   - 壳层语音路由与只读校验封装在按需懒加载模块 `frontend/js/voice-stage-bridge.js`（首屏 0 字节开销），主外壳 gzip 体积稳控在 `154 KB` 硬上限以内。
