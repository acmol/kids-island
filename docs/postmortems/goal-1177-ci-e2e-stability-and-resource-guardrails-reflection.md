# 目标 #1177 深度反思报告：启蒙岛 CI / E2E 回归稳定性与现网资源错误十三期防复发护栏（`CR1~CR5`）

> **告警来源**：`master_check_plan` `repeated_fault_alerts` 硬告警——「小小AI启蒙岛」（`acmol/kids-island`）`ci_regression` 域近 14 天累计爆发 **2 次主干 CI 回归故障**（`#1039` 与 `#1166`，且后者伴发现网 v132/v133 冷启动 `net::ERR_FILE_NOT_FOUND` 资源错误）。
> 本期 `#1177` 对两起事件开展完整引入链复盘与全仓深挖，**实锤揪出最新主干 `master@62d3861` 仍在潜伏的 2 处 `#1039` 同构模板定时器缺陷**（`english_reader.src.html:999` 650ms 过期定时器真浏览器实测销毁 DOM 并清空用户新选卡片、`hanzi_magic.src.html:1145` 无句柄定时复位与 `Kit.clearTimers()` 冲突），完成根治并落地十三期不可绕过自动化门禁 `CR1~CR5`（严格 `--strict-no-debt`）纳入 GitHub Actions CI 必跑，同时清理 `#1166` PR `#162` 遗留远端分支。

---

## 1. 两起主干 CI 回归与现网资源错误引入链时间线对照（遵循 #662）

| 故障线 | 首次引入 Commit（SHA） | 关联 PR / 目标 | 引入合入时间 | 触发/放大 Commit 与事件 | 线上/主干首次失败证据 | 修复 Commit（已合入） | 因果时间线核验 |
|---|---|---|---|---|---|---|---|
| **`#1039` `math_lab_g35` 420ms 复平定时器全量重绘竞态** | `b7f257d3`（无句柄 `Kit.later(() => redrawEq(0), 420)`） | PR `#42`（`#809`） | `2026-12-24T14:32:48Z`（`22:32:48+08:00`） | PR `#106` 合入 `master@8f6cef82`（`2026-12-30T02:22:46Z`）后 runner 时序偏移命中 420ms 窗口 | `2026-12-29T06:04Z`（Run `#52460001500`）、`07:54Z`（Run `#52475088465`）及 `2026-12-30T02:34Z`（Run `#52662305674` shard 1/4 `Element is not attached to the DOM`） | `5744199d`（PR `#107`，`2026-12-30T05:06:17Z`） | 首次引入早于首次失败 **5 天**，时间线严格闭合 |
| **`#1166-A` 现网冷启动无手势 `net::ERR_FILE_NOT_FOUND`** | `ef6c8804`（`_finish()` 遗漏解绑 `audio.src`）+ `35026c3e`（`platform-tts.js` 先 revoke 后切 `src`） | PR `#50`（`#847`）/ PR `#95`（`#1012`） | `2026-12-24T17:12:03Z` / `2026-12-29T06:30:48Z` | `3bb5ad60`（PR `#148` / `#1122`，`2026-12-31T22:39:17Z` 复用 `_sharedAudioEl` 且 `play().catch(NotAllowedError)` 走 `_finish()`） | `2027-01-01T17:44Z`（v132 Run E）/ `18:02Z`（v133 Run F）现网冷启动捕获 `Failed to load resource: net::ERR_FILE_NOT_FOUND` | `dbf2fb65`（PR `#162`，`2027-01-01T20:43:00Z`） | 首次引入与放大提交均严格早于现网首次报错，时间线闭合 |
| **`#1166-B` `master` CI shard 4/8 `test_goal1153` 移动视口超时** | `e14fcf79`（`_shouldRunLocalAsr()` 漏检 `echoGuardUntil`）+ `df08cdc9`（`immediateRelease` 同步释放） | PR `#19`（`#722`）/ `#821` | `2026-12-19T13:24:34Z` / `2026-12-23T16:51:09Z` | `10aa02af`（PR `#159` / `#1153`，`2027-01-01T15:27:44Z` 在 `syncVoiceCallConnection()` 拉起本地 ASR）；PR `#160`（`55762cfa`，`17:52:07Z`）合入后触发主干 CI | `2027-01-01T17:52:10Z`（Run `#53176198848` shard 4/8 mobile）与 `18:58:56Z`（Run `#53184329646` shard 5/8 双视口）`er-task-next:not([disabled])` 超时 | `dbf2fb65`（PR `#162`，`2027-01-01T20:43:00Z`） | 引入与放大均严格早于 CI 红灯，时间线闭合 |

---

## 2. 为何 PR 阶段 CI 全绿，却在合入 `master` 或上线后反复暴露？

| 漏放机制根因 | 具体表现 | 本期在 `master@62d3861` 深挖实锤 |
|---|---|---|
| **盲区 1：异步定时全量重绘竞态靠“单次跑赢时间窗口”蒙混过关** | PR 阶段单次 E2E 执行节奏恰好避开 420ms/650ms 定时器触发点，但合入 `master` 后 CI runner CPU 波动令 Playwright `scroll_into_view_if_needed()` 正好撞上 `innerHTML = ""` 重建节点；既有护栏零扫描模板无句柄定时重绘 | 在 `master@62d3861` 真浏览器访问 `english_reader`（`er-g5-01` `story_order`），排错顺序后 650ms 内重排并选 `c1`，850ms 后旧 `Kit.later` 触发：`oldBtnDetached=True, sameNode=False, slot0Filled=False`（与 `#1039` 100% 同构！）；另查出 `hanzi_magic.src.html:1145` 无句柄 `Kit.later(..., 850)` 被后一行 `renderBlocksWorkshop()` 内 `Kit.clearTimers()` 同步杀死 |
| **盲区 2：媒体元素 `src` 解绑与 `URL.revokeObjectURL` 顺序无任何静态守卫** | PR `#50`/`#95`/`#148` 分别触碰 `_finish()`、`_playChunkBlob()`、`_sharedAudioEl`，三处改动各自局部看都“能播”，组合在冷启动 `NotAllowedError` 路径才暴露 `ERR_FILE_NOT_FOUND` | 全仓此前 0 条门禁检查 `URL.revokeObjectURL` 白名单、`removeAttribute("src") -> load() -> revokeObjectURL` 次序或 `<video>` 卸载解绑 |
| **盲区 3：跨模块状态机冷却窗不变式缺少自动化矩阵护栏** | `AudioArbiter` 在 `#1080` 已建 `I1~I8` 校验器，但下游 `SpeakVoiceRouter` 的 `echoGuardUntil` 硬不变式从未纳入静态与全路径状态机测试，`app.js` 跨模块连调 `endDemoSpeak(120) -> syncVoiceCallConnection()` 直接击穿 `_shouldRunLocalAsr()` | 缺少对 `_shouldRunLocalAsr` / `endDemoSpeak` / `setAssistantSpeaking` / `rec.onresult` / `shouldIgnorePassiveTranscript` / `handleStageJudge` / `destroy` 与 `app.js` 同步分发的统一门禁 |
| **盲区 4：冷启动无手势异常路径未纳入双视口零控制台错误门禁** | 多数 E2E 在测试前已点过页面（获得用户手势）或未覆盖 `NotAllowedError` + 多页面冷切组合，导致现网无手势冷启动资源错误成为盲区 | 新增双视口冷启动无手势 + `NotAllowedError` + 5 大核心模板切换 0 第一方 console error / pageerror / `ERR_FILE_NOT_FOUND` 回归 E2E，并动态纳入 8 分片 CI |
| **盲区 5：PR 合并后远端分支未自动清理** | PR `#162` 合入 `master` 后遗留远端分支 `fix/goal-1166-err-file-not-found-and-ci-shard4` | 本期经 GitHub API 核实 PR `#162` `merged==true` 后安全删除并复核清零 |

---

## 3. 十三期不可绕过自动化防复发护栏（`CR1~CR5` · 严格零债务）

- **门禁脚本**：`tools/check_ci_regression_guardrails.py --strict-no-debt`（契约 `tools/ci_regression_guardrails_contract.json`），已接入 `.github/workflows/backend-tests.yml` 必跑步骤。
- **单测与 5 组反向变异击杀**：`backend/tests/test_goal1177_ci_regression_guardrails.py`（分别模拟 `#1166` 提前 revoke、非白名单别名绕过、`#1039` 无句柄定时重绘回归、`#1166` 漏检 `echoGuardUntil`、新增 E2E 盲等，全部 100% 精准击杀）。
- **真浏览器 E2E 门禁**：`frontend_tests/test_goal1177_ci_regression_guardrails_e2e.py`（被 `tools/e2e_shards.py` 动态纳入 8 分片 CI 必跑）：
  1. `CR1`：全仓 `URL.revokeObjectURL` 白名单与别名免疫 + `audio.js`/`platform-tts.js`/`stage.js` 解绑顺序静态守卫；
  2. `CR2`：全仓 28 模板 + `stage_count.html` 无句柄定时原地重绘竞态扫描 + `math_lab_g35`/`english_reader`/`hanzi_magic` 句柄锚定 + `setInterval` 清理守卫；
  3. `CR3`：`SpeakVoiceRouter` 冷却窗与互斥不变式静态 + 真浏览器 5 场景矩阵压力回归；
  4. `CR4`：双视口（iPad 1024×768 / Mobile 390×844）冷启动无手势 `NotAllowedError` + 5 模板切换 0 第一方 console/resource error 回归，零日志屏蔽、零未标注固定等待；
  5. `CR5`：CI 接线、文档完备与严禁 `test.simishu.ai`/`acquire_test_env` 红线守卫。
