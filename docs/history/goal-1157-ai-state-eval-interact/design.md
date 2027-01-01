# 目标 #1157：启蒙岛 AI 获取状态 / 注入 JS / 代操作站点侧桥接修复与 CI 自动化保障设计说明

## 1. 背景与原始诉求

- **关联目标**：`#1157`（关联平台侧 `#1067` 交付报告 `cunh3tlb564quedz4764os5m2yi5d7z2`）
- **用户原话（2027-01-01 14:14–14:15 UTC，主控 Task #17 连续 5 条）**：
  1. 「然后现在我觉得它那个那个，嗯，AI 代为操作这个，AI 去注入注入 JS 这个功能一直有问题。」
  2. 「基本上就没成功过我。」
  3. 「甚至连获取状态基本上都有问题，我不知道你这个是怎么测试的。」
  4. 「有没有相关的补，请补充相关的真实的测试，确保能够操作成功。」
  5. 「不不是只要你修复了就行，你必须要有相关的验证啊。验收，并且要有那个自动化的测试保障，能用。」
- **生产真实故障根因（Task #3194 日志，2027-01-01 12:43–13:25 UTC）**：
  1. `GET /api/agent/state` 体积达 15–18KB（重复携带 `stage.args`/`stage.html` 与重复 `frontend_snapshot.interactive_actions`），触发 MCP >4KB 自动落盘导致 AI 调用报错，同时存在服务端 `StageHub` 滞留旧 `companion` 舞台以及历史 `probe-*` 死客户端污染；
  2. `sdk-context.js` 在常规模板页下未从 `stage_context`/`interactive_actions` 兜底填充 `q`/`btns`，且 `reportUserAction(payload)` 直接传纯对象导致旧版字符串化路径产出 `"[object Object]"`；
  3. `voice-stage-bridge.js` 中 `buildStageEvalBody` 仅在 `cDepth===0` 检测 `await`，导致 `try { const x = await ... }` 报 `SyntaxError`；`eval_result` 遇到循环引用或 DOM 对象退化为 `"[object Object]"`；iframe 点击委托选择器包含 `[data-testid]`，导致点击普通布局容器污染 `recent_actions`；
  4. `templates_src/kit.js` 与 `kids-island:dom_snapshot` 按文档顺序硬截断控件列表，在 `block_maze` 放置多块积木时把 `run` 与 `pal-*` 挤出列表；
  5. `stage.js` 在 `open_lesson` 后立即下发 `click_stage_action` / `dom_snapshot` 时未统一排队等待 `iframeReady`，偶发丢单或返回 `no_matching_action`。

## 2. 修复方案

1. **后端状态接口收紧与校准（`backend/app/stage.py`、`backend/app/main.py`）**：
   - `StageHub._Channel` 增加 `stage_ts` 时间戳，并在 `GET /api/agent/state` 中以更新鲜的活跃前端快照校准陈旧 `companion` 舞台和 `current_lesson_meta`；
   - 过滤无活跃连接的 `probe-*` 历史探针客户端；
   - 剥离 `stage.args`/`stage.html` 大段载荷（仅保留 `levels_count`/`rounds_count`/`args_title`/`html_bytes` 摘要）、去重 `frontend_snapshot`、省略冗余 `testid==action_id` 与 `disabled=False`，并增加渐进式 `<3600B` 裁剪守卫，确保常规态严格 `<4096B`（不触发 MCP 4KB 落盘）；
   - 维持 `open_layer == "parent_private"` 隐私脱敏与跨属主 404 隔离不变。
2. **沙箱桥接与 JS 注入修复（`frontend/js/stage.js`、`frontend/js/voice-stage-bridge.js`、`frontend/app.js`）**：
   - `StageManager` 统一 `_pendingQ` + `_postOrQueue`，新增 `interactInSandbox` 与排队 `snapshotSandboxDom`，在 `iframeReady` 前自动排队、就绪后顺序冲刷、切关 `_cleanup` 时清理回调；
   - `buildStageEvalBody` 引入 `fnStack` 跟踪函数嵌套，准确识别 `try`/`if`/`for` 块内 `await` 与 `return`，全程保持零 `new Function`/`eval`（严格 CSP 合规）；
   - `eval_result` 接入防循环引用且能可读摘要 DOM Element / Error / Map / Set / BigInt 的 `safeVal` 序列化器，消除 `"[object Object]"`；
   - 窄化 iframe 点击委托选择器为 `button,[role=button],[data-voice-action],a`，彻底杜绝普通 `[data-testid]` 容器点击污染；
   - `kids-island:dom_snapshot` 与 `templates_src/kit.js` 的 `scanElements()` 统一按操作优先级排序（主控/选项/`pal-*`/`run`/`clear`/`undo` > 普通控件 > `level-dot-*`/`blk-*`），确保放置 12+ 块积木后 `run` 与 `pal-*` 永不被裁切。
3. **SDK 上下文上报与兼容性修复（`frontend/js/action-sync.js`、`frontend/js/sdk-context.js`）**：
   - `buildSdkPushSnapshot` 兼容从 `stage_context.prompt` 与 `interactive_actions` 兜底提取 `q`/`btns`，并调整超限裁剪顺序优先丢弃 `scene`/`act`/`domain`/`hint` 而保住 `btns`/`q`；
   - `deliverSilentUserAction` 为 `payload` 定义不可枚举 `toString`/`valueOf` 返回中文摘要并同步传 `(payload, summaryText)`，兼容新旧单双参 SDK，杜绝 `"[object Object]"`。

## 3. 自动化 CI 测试保障

- **后端回归与安全测试**：`backend/tests/test_goal1157_ai_state_eval_interact.py`（纳入 `.github/workflows/backend-tests.yml`）；
- **多模板真浏览器 E2E 回归测试**：`frontend_tests/test_goal1157_ai_state_eval_interact_e2e.py`（由 `tools/e2e_shards.py` 自动分片纳入 `.github/workflows/frontend-tests.yml` 8 分片必填 CI），覆盖 `count_bond`、`hanzi_grade`、`english_phonics_lab`、`block_maze`、`science_lab` 5 类代表性模板及 0ms 立即点击、12 块积木优先级、家长锁隐私拦截全链路。

## 4. 关键约束对照

- 保持沙箱 `sandbox="allow-scripts"`（绝不放开 `allow-same-origin`）；
- 保持首屏 gzip 体积在 V5 预算红线内（`shell_wire=147.85KB <= 148.0KB`，0 警告）；
- 不修改或重启同路主平台 `acmol/supai`，不借用 `test.simishu.ai`；
- 保持正式站 `tier=private` 与 `KIDS_DB=/data/kids.db` 不变。
