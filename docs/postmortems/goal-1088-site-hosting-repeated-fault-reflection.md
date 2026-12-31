# 目标 #1088 深度复盘：启蒙岛 `site_hosting` 托管站点发布与代理通道重复故障反思及永久防复发护栏（SH1~SH5）

> **告警来源**：平台 `repeated_fault_alerts` 重复故障告警——项目「小小AI启蒙岛」（`acmol/kids-island`）在 `site_hosting` 域（托管站点发布 / 代理与权限）近 14 天内累计发生 **2 次同类故障**（`#1024`、`#1086`，最新发生于 `2026-12-30T22:24:58Z`），并关联 `#1067` 双仓定界确认的 3 项站点侧代理通道缺陷。
> **复盘目标**：严格遵循 `#662`（引入 commit 与时间线核对）与 `#669`（真实复现证据与先红后绿）铁律，查明为何既有 `tools/verify_site_release.py`、后端单测、`V1~V35` 静态门禁与 Playwright E2E 未能在合入前拦截这些缺陷，并落地与在跑 PR（`#1086` PR #133、`#1083` PR #128）零冲突的永久防复发护栏（`SH1~SH5`）。

---

## 1. 引入问题的 Commit 与完整时间线（遵循 #662）

| 故障编号 | 具体缺陷现象 | 引入 Commit（SHA / PR / 合入时间） | 线上部署版本与时间 | 首次发生 / 暴露时间与证据来源 | 时间线核对结论 |
|---|---|---|---|---|---|
| **`#1024`（子项 A）** | 首屏启动 `SupaiSiteSDK` 按需加载 `/js/sdk-context.js` 时，因静态 `import { stripSayPrefix } from "./audio.js"` 导致已打包进 `/dist/app.<hash>.js` 的 `/js/audio.js`（8.9 KB gz）+ `/js/audio-arbiter.js`（4.3 KB gz）被网络二次下载并双实例化 | **依赖引入**：`439672b35d`（PR #63，`2026-12-26T06:51:54Z`）写下 `sdk-context.js:6` 静态导入；<br>**打包回归引入**：`35026c3efb`（PR #95，`2026-12-29T06:30:48Z`）引入首屏 12 模块 ESM 打包但未加懒加载防回流静态门禁 | v83（`13084e1`，`2026-12-29` 晚间上线前） | `2026-12-29T11:29:19Z` 建单 `#1024`（承接 `#1023` 正式站 `1024×768` CDP Network 抓包实测） | **完全吻合**：回归引入 `06:30Z` 早于首次发现 `11:29Z` 约 5 小时；随后于 PR #101（`ca90e88823`，`2026-12-29T12:25:27Z`）修复并上线 v84 |
| **`#1024`（子项 B）** | 正式站二次导航 `/dist/*` 在巡检脚本中误报 `from_cache: false` 与 115 KB 重传；同时 `registerServiceWorker` 仅挂 `window.load` 缺少 `readyState === "complete"` 保护 | `35026c3efb`（PR #95，`2026-12-29T06:30:48Z`）引入 `/dist/*` 打包及 `test_goal1012` CDP 观测器（漏监听 `Network.requestServedFromCache`） | v83（`2026-12-29`） | `2026-12-29T11:29:19Z`（`#1023` 巡检） | **完全吻合**：PR #101（`ca90e88823`）实证平台 `site_proxy` 响应头健康（0 B 真实传输）并修复 SW 注册与 CDP 观测 |
| **`#1067` / `#1086`（P1）** | `stage_eval` 执行裸表达式（如 `document.title`）或声明+尾表达式（如 `const n=2; n+3`）时，`ack=true, status=done` 但 `result` 恒为 `null` | `dc00cfd5cb`（PR #88，`2026-12-28T18:54:58Z`）新建 `frontend/js/voice-stage-bridge.js:150-165`，第 163 行将 `ecode` 直接裸插 `(function(...){ ecode })(...)` 函数体，无自动 `return` | v80+ 至 v108（`d085598` 提交于 `2026-12-30T23:16:30Z`，v108 发布于 `2026-12-30T23:20:59Z`；已于 PR #133 `739e0a8` 修复并上线 v109+） | `2026-12-30T16:21Z` 属主语音追问与站点助手 Task #2100 实测（`#1067`），`2026-12-30T22:24:58Z` 建单 `#1086` | **完全吻合**：引入 `12-28T18:54Z` 早于首次暴露 `12-30T16:21Z` 约 45 小时；本任务实验 E2 在 `d085598` 真 Chromium 沙箱中 100% 复现 |
| **`#1067` / `#1086`（P4）** | `click_stage_action` 频繁在 `1500–3000ms` 内返回 `status=pending, ok=null, timed_out=true` | `dc00cfd5cb`（PR #88，`2026-12-28T18:54:58Z`）在 `site.json:77` 注册 `POST /api/agent/stage/interact`（后端队列 + SSE/轮询），同时又在 `supai-sdk-bridge.js:863` 注册同名直连 SDK action；后续 `#1002`（`a2957f1`，`12-29T00:38Z`）与 `#1060`（`53ce58c`，`12-30T14:23Z`）未摘除该慢路径 | v80+ 至 v108（`d085598`，已于 PR #133 `739e0a8` 修复并上线 v109+） | `2026-12-30T16:21Z`（`#1067`）与 `#1070` 38 关实测，`2026-12-30T22:24:58Z` 建单 `#1086` | **完全吻合**：`#989`（`a00e956`，`12-28T17:05Z`）刚摘除 `frontend_eval` 后端慢队列，仅 2 小时后 PR #88 就把新高频动作 `click_stage_action` 又挂回后端队列 |
| **`#1067` / `#1086`（P3）** | `site_agent_control(kind='dom', dom_op={op:'snapshot'})` 仅见壳层按钮、无法穿透沙箱模板 iframe 节点 | `fb07b7eb`（`2026-12-16T04:22:06Z`）将 `frontend/js/stage.js:241` 设为 `sandbox="allow-scripts"`（正确安全边界）；后续 `#987`/`#989` 演进中宿主 `supai-sdk-bridge.js` 未接入可选 `onDomSnapshot` 异步钩子 | v1 至 v108（已于 PR #133 `739e0a8` 修复并上线 v109+） | `2026-12-30T16:21Z`（`#1067`），`2026-12-30T22:24:58Z` 建单 `#1086` | **完全吻合**：属长期存量契约缺口，直至真实站点助手联调调用 `dom snapshot` 才暴露 |

---

## 2. 既有测试与验收门禁为何未能提前拦截（5 大系统性盲区）

本任务在 `origin/master`（`d085598`）上实测运行了全部既有门禁——`tools/verify_site_release.py --zip` 返回 `ok: true`（0 错误）、`tools/check_voice_wakeup_v8_guardrails.py` 返回 `PASS | blocking=0`——证明**线上带着 `#1086` 三项真实缺陷时，全仓既有门禁竟然全部绿灯放行**。具体盲区如下：

### 盲区 1：`site.json` 与前端 SDK 注册表之间缺少“防慢 SSE 重复路由”双向契约门禁
- `#989`（PR #87）摘除 `frontend_eval` 后，只在 `build_site_zip.py` 和 `V34` 里按名字黑名单封禁了 `frontend_eval`，**没有沉淀成“高频前台交互动作禁止走后端慢 SSE 队列、且必须与 `supai-sdk-bridge.js` / `sdk-actions.js` 路由闭环”的通用规则**。
- 结果仅 2 小时后，`#987`（PR #88）新增 `click_stage_action` 时，一边在 `supai-sdk-bridge.js:863` 注册了毫秒直连 SDK action，一边又在 `site.json:77` 暴露了走后端 SSE 队列的 `POST /api/agent/stage/interact`，而 `build_site_zip.py:157` 甚至还把 `click_stage_action` 写进必填 `api[]` 白名单，导致平台和站点助手优先走慢路径并频繁 1500–3000ms 超时。

### 盲区 2：单测与 E2E 只覆盖“开发者手写 `return` 的快乐输入”，遗漏真实 LLM 裸表达式输入
- 既有 `test_goal987_voice_bridge_and_taint_policy.py` 与 `test_goal987_voice_play_and_taint_e2e.py` 调用 `stage_eval` 时，测试用例全部手写了显式 `return ...`（例如 `return document.title`），从未测试真实站点助手高频发出的裸表达式（`document.title`）或带声明的尾表达式（`const x = 1; x + 2`）。
- 本任务实验 E2 在 `d085598` 真实 Chromium 沙箱中实测：`document.title` 与 `const n = 2; n + 3` 均返回 `{"ok": true, "result": null, "error": null}`，唯有 `return document.title` 返回 `"ExpStage"`。

### 盲区 3：`tools/verify_site_release.py` 只守“防丢权与体积”，不守“代理通道契约”
- `verify_site_release.py`（`#837` / `#878`）成功根治了 v39 丢权事故，但它仅转调 `validate_release_manifest()`，完全不检查：
  1. 是否把纯前端直连动作（`stage_eval`、`get_stage_actions`、`read_aloud`、`stage.act`、`voice_answer`、`voice_interact`）或高频交互动作（`click_stage_action`）误配进后端 `api[]`；
  2. `site_agent.sandbox_policy` 是否被意外改写为非 `allow-scripts-only`；
  3. `agent.system_prompt` 与 `site_agent.system_prompt` 是否发生漂移；
  4. `api[]` 是否存在重复接口名或非法 HTTP method。

### 盲区 4：沙箱同源隔离与 `onDomSnapshot` 兼容降级缺少跨模块契约校验
- 启蒙岛出于安全铁律将模板 iframe 严格锁定为 `sandbox="allow-scripts"`（绝不加 `allow-same-origin`），这天然导致宿主 `site-sdk.js` 无法直读 `iframe.contentDocument`。
- 但在缺乏跨模块契约检查的情况下，`supai-sdk-bridge.js`、`stage.js` 与 `voice-stage-bridge.js` 长期没有成对接入可选的 `onDomSnapshot` 异步降级钩子，也未在静态门禁里锁定“严禁通过加 `allow-same-origin` 偷懒绕过”和“快照必须拦截家长私密层”两条安全底线。

### 盲区 5：`#1024` 懒加载防回流守卫仅散落在 `build_frontend.py` 与单个测试文件中，未纳入 `site_hosting` 独立静态门禁
- `build_frontend.py --check` 虽已加入回流检查，但一旦后续重构打包脚本或新增高频按需模块，缺乏独立的 `site_hosting` 专项门禁统一看护“全仓非打包 `frontend/js/*.js` 零静态回流 + `/dist/*` 10 位哈希长缓存 + 不进 `sw.js` `SHELL` + `registerServiceWorker` `readyState === 'complete'`”。

---

## 3. 永久防复发护栏矩阵（SH1~SH5 + `verify_site_release.py` 补强）

| 护栏编号 | 落盘位置 | 守卫核心内容 | 拦截哪类故障复发 |
|---|---|---|---|
| **SH1** | `tools/check_site_hosting_proxy_guardrails.py` | `site.json` `api[]` ↔ `supai-sdk-bridge.js` `actions` ↔ `sdk-actions.js` 分发分支一致性；严格零容忍禁纯前端/已废弃动作与 `click_stage_action` 慢 SSE 进入 `api[]`；校验 `site_agent:control`、`sandbox_policy == "allow-scripts-only"` 与 `agent`/`site_agent` prompt 一致性 | `#989`、`#1067` P4、`#1086` P4（高频动作误走慢 SSE / 声明漂移） |
| **SH2** | `tools/check_site_hosting_proxy_guardrails.py` | 严格零容忍校验 `voice-stage-bridge.js` `kids-island:eval` 自动 `return` 契约、`edone` 防重入与 `delete window[cbk]` 单次执行清理、`inspectReadonlyJsSnippet` 与 `dom_mutated` 运行时指纹、`stage-eval-action.js` `readonly_violation` 拦截 | `#1067` P1、`#1086` P1（`stage_eval` 恒返 `null` / 破坏只读安全边界） |
| **SH3** | `tools/check_site_hosting_proxy_guardrails.py` | 严格锁定 `stage.js` `sandbox="allow-scripts"` 且零容忍禁 `allow-same-origin`；锁定 `isParentPrivate` 家长私密层拦截；严格零容忍校验宿主/舞台/沙箱三端 `onDomSnapshot` 异步降级兼容与 `try/catch` 保护 | `#1067` P3、`#1086` P3（DOM 快照断链 / 旧版 SDK 崩溃 / 沙箱放宽安全事故） |
| **SH4** | `tools/check_site_hosting_proxy_guardrails.py` | 严格零债务扫描全仓非打包 `frontend/js/*.js` 静态导入回流；校验 `manifest.json` `lazy_chunks`（`sdk-context`/`platform-tts`）10 位哈希产物存在且不写入 `sw.js` `SHELL`；校验 `registerServiceWorker` `readyState === "complete"` 与 `build_frontend.py` 防回流函数 | `#1024`（首屏 `/js/audio.js` 重复下载与双实例化 / SW 漏注册） |
| **SH5** | `tools/check_site_hosting_proxy_guardrails.py` + `tools/verify_site_release.py` | 补强 `verify_site_release.py` 新增 `verify_site_proxy_contract()` 与 `--strict-proxy`；校验 `.github/workflows/backend-tests.yml` 已接入并开启 `--strict-no-debt` 与 `--strict-proxy`、`site_hosting_proxy_baseline.json` 保持零债务 `debts={}`、复盘与验收文档必含章节、新增 E2E 零未标注固定等待 | 发布守卫失效、CI 参数退化、基线静默豁免、E2E 脆弱等待回流 |

---

## 4. 并行 PR 边界隔离、零债务强锁与 CI 执行说明

1. **零文件冲突边界**：本目标全部改动仅触碰门禁脚本、基线文件、发布校验工具、测试、`.github/workflows/backend-tests.yml` 与复盘/验收文档，零修改前后端运行期业务代码。
2. **5 条历史债务已彻底清零并永久强锁（无静默豁免）**：
   - 随着 `#1086`（PR #133，`739e0a8`）合入 `master`，原登记的 5 条历史债务（`SH1:site_json_slow_sse_api:click_stage_action`、`SH2:stage_eval_missing_auto_return`、`SH3:sdk_bridge_missing_on_dom_snapshot`、`SH3:stage_missing_snapshot_sandbox_dom`、`SH3:sandbox_missing_dom_snapshot_handler`）已全部从 `tools/site_hosting_proxy_baseline.json` 清零（`debts: {}`）；
   - `.github/workflows/backend-tests.yml` 已切换为严格模式：`python tools/check_site_hosting_proxy_guardrails.py --strict-no-debt` 与 `python tools/verify_site_release.py --zip /tmp/ci-site-release.zip --strict-proxy`；回退 `#1086` 任一修复或回流慢 SSE 均会直接返回非零退出码阻断 CI。
3. **CI 触发与分支保护现状（如实说明）**：
   - 上述检查已接入 `.github/workflows/backend-tests.yml` 标准 CI workflow（每次 `pull_request` 与 `push master` 自动执行，并按平台研发流程在合入前要求全绿）；
   - 经 GitHub API 核实，当前 `acmol/kids-island` 仓库未开启 GitHub Branch Protection / Rulesets（`branches/master/protection` 返回 404、`rulesets` 为空），是否启用平台级仓库保护规则可作为后续独立运维建议，不在本 PR 中擅自修改仓库安全策略。

---

## 5. 复发排查标准命令手册（再出现类似问题怎么查）

当启蒙岛正式站再次出现 `stage_eval` 返回 `null`、`click_stage_action` 频繁超时、`dom snapshot` 缺失沙箱控件或首屏重复下载已打包模块时，按以下 4 条命令 1 分钟内定界：

```bash
# 1. 一键跑全量 SH1~SH5 静态与契约门禁（加 --strict-no-debt 查看所有存量/新增债务）
python tools/check_site_hosting_proxy_guardrails.py --strict-no-debt --json

# 2. 发布包代理通道严格体检（检出慢 SSE 路由、非法 API、sandbox_policy 或 prompt 漂移）
python tools/build_site_zip.py --image ghcr.io/acmol/kids-island-backend:$(git rev-parse HEAD) --out /tmp/check.zip
python tools/verify_site_release.py --zip /tmp/check.zip --strict-proxy

# 3. 核验前端懒加载防回流与 /dist/* 产物一致性（防 #1024 复发）
python tools/build_frontend.py --check

# 4. 核验正式站只读运行态与匿名私有门禁（零写入、零污染 /data/kids.db）
curl -s -o /dev/null -w "anon_http=%{http_code}\n" https://kids-island.tonglu.ai/
python -m pytest backend/tests/test_goal1088_site_hosting_proxy_guardrails.py -v
```
