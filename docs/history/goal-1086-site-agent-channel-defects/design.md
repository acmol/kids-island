# 目标 #1086 设计记录：修复启蒙岛站点代理通道 3 项站点侧缺陷

## 1. 背景与双仓定界
承接目标 #1067（Task #3140 双仓定界并经独立验收 Task #3174 核实）与 #1070 真实站点测试：
- 平台侧（`acmol/supai` PR #1594）修复了 `site_agent_inject_js` 表达式返回、`dom snapshot` 同源 iframe 与 `onDomSnapshot` 宿主桥接钩子以及跨进程实时命令唤醒；
- 本目标集中修复 3 项属于 `acmol/kids-island` 站点侧的代理通道缺陷，并按属主授权（2026-12-19 与 2026-12-30）直接上线正式永久站 `https://kids-island.tonglu.ai/`。

## 2. 三项缺陷与引入 Commit 时间线

| 编号 | 缺陷现象 | 引入 Commit / PR / 时间 | 精确位置 |
|---|---|---|---|
| **P1** | `stage_eval` 返回 `ack=true, status=done, result=null`（缺自动 `return`，且直接外包遇 `const` 报 `SyntaxError`） | `703353e0`（PR #12，2026-12-19 15:32 +0800）；拆分于 `dc00cfd5`（PR #88，2026-12-29 02:54 +0800） | `frontend/js/voice-stage-bridge.js:149-165` |
| **P4** | `click_stage_action` 经 `site.json` 路由至后端 SSE 队列（断连退化 3s/2s 轮询），在 1500–3000ms 频繁超时 | `1dcefa89`（PR #17，2026-12-19 20:53 +0800）；`dc00cfd5`（PR #88，2026-12-29 02:54 +0800） | `site.json:77`, `frontend/app.js:2045-2098` |
| **P3** | `dom snapshot` 无法穿透 `sandbox="allow-scripts"` 模板 iframe，缺少 `onDomSnapshot` 宿主桥接 | `fb07b7eb`（PR #647，2026-12-16 04:22 +0000） | `frontend/js/stage.js:241`, `frontend/js/supai-sdk-bridge.js:879` |

## 3. 核心设计方案

### 3.1 P1：纯词法零 `unsafe-eval`、零二次执行自动 `return`（`voice-stage-bridge.js`）
- 线上 CSP 禁止 `unsafe-eval`，不可在沙箱内调用 `new Function()` 探测语法。
- 新增自包含词法分析函数 `buildStageEvalBody(rawCode)`，通过 `.toString()` 单一真相源内联进沙箱 `kids-island:eval` 处理器：
  - 完整跳过单/双引号串、嵌套 `${...}` 模板串、正则字面量、`//` 与 `/* ... */` 注释，追踪 `()[]{}` 深度；
  - 检测到顶层 `return` 时原样执行；检测到顶层 `await` 时自动采用 `async function`；
  - 支持 `;` 与无分号多行语句切分，对尾句自动判定：若为声明/控制流（`const/let/var/function/class/if/for/while/try/switch/throw/...`）或独立代码块 `{ const a = 1; }` 则原样保留不报 `SyntaxError`；若为表达式（含裸表达式、对象字面量 `{ a: 1 }`、`const`+尾表达式、IIFE、行尾注释）则自动改写尾句为 `return (\n<tail>\n);`；
  - 仅注入并执行**一次** `<script>`（严格零二次执行），保留 `readonly` 静态拦截与运行时 `dom_mutated` DOM 指纹审计。

### 3.2 P4：`click_stage_action` 改走直连前端 SDK action + 延迟优化 + 兼容 #1083
- 参照 #989 摘除慢速后端队列 `frontend_eval` 的先例：
  - 从 `site.json` 的 `api[]` 中移除 `click_stage_action`（`api_count` 16 → 15），在 `site.json` 与 `backend/app/tonglu.py` 三处一致提示词与 `state_summary_hint` 中统一指引直调平台前端 SDK action：`site_agent_control(kind='action',action='click_stage_action',params={'action_id'|'label','compact':true})`；
  - 后端 `/api/agent/stage/interact` 标记 `deprecated=True` 兼容保留，不破坏历史集成测试；
  - 前端 `sdk-actions.js` 与 `voice-stage-bridge.js` 新增 `formatCompactInteractResult()` 支持 `compact=true`（严格 `<900B`，兼容单步与 #1083 PR #128 的 `actions[]` 批量结果）；
  - 同步收紧 `frontend/app.js` SSE 断连通话态兜底轮询初值（3000ms → 800ms，上限 1500ms）；
  - 按需评估 `#1060` `AGENT_COMMANDS_RE` fetch 单飞补丁：因主平台 PR #1594 尚未线上部署且 `#1060` 护栏强验单飞，保留零延迟单飞兜底，待主平台 PR #1594 上线后与 SDK 内置单飞锁天然零冲突；
  - 同步更新 `tools/build_site_zip.py`、`check_voice_wakeup_v5_guardrails.py`（V19）与 `check_voice_wakeup_v8_guardrails.py`（V31/V34）锁定禁止回流慢速后端队列 `click_stage_action`。

### 3.3 P3：兼容接入平台 `onDomSnapshot` 异步桥接钩子
- 对齐 `acmol/supai` PR #1594 `80-sdk-factory.js` 协议 `opts.onDomSnapshot(baseSnap, domOpParams)` → `{ controls, visible_text, stage_summary }`（或 `null`）：
  - `SupaiSdkBridge` 向 `api.create({...})` 透传安全包装的 `onDomSnapshot`（旧版 `site-sdk.js` 忽略未知键，优雅降级零报错；新版自动调用）；
  - `StageManager.snapshotSandboxDom()` 通过受控 `postMessage` 发送 `kids-island:dom_snapshot`，沙箱内扫描可见交互控件（含 `block_maze` `#palette`/`#program` 积木与按钮），严格跳过 `[data-supai-private]` 与 `input[type=password]`，回传 `stage.dom_snapshot_result`；
  - 宿主 `collectStageDomSnapshot()`（位于懒加载 `voice-stage-bridge.js`，首屏 0 字节开销）硬拦截家长锁/家长看板私密层直接返回 `null`；切关即时取消等待；超时（450ms）优雅降级复用已同步安全控件，绝不阻塞或抛错。
