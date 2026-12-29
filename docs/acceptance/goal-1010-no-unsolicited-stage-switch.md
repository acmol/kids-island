# 目标 #1010 验收文档：严禁关语音后无故自动切关与全仓防自动切换护栏

## 1. 验收基准（逐条对应用户原话）

| 编号 | 用户原话 | 验收标准 | 验证方式 |
|---|---|---|---|
| AC-1 | 启蒙岛，关了语音通话，为啥玩着玩着自动切换了！！！严格禁止正在玩无故自动切换的逻辑 | ① 关语音态后端 `/api/agent/navigate`、`/api/agent/command(stage.show)`、`/api/agent/remix`、`/api/courses/dynamic/lessons(navigate_now=true)` 对目标端一律返回 `409 target_voice_call_off`；② 前端 `applyCommand`、`SupaiSdkBridge._runAction`、`handleSupaiSdkAction`、`handleSupaiSdkNavigate` 在关语音态全部硬拒被动切屏；③ 同账号多端并发严格按 `client_id` 隔离，Tab B/巡检切关绝不影响正在游玩的手机端 Tab A。 | 后端单测 + Playwright 双端（手机 390×844 + 桌面 1280×800）真实浏览器 E2E |
| AC-2 | 看看所有相关逻辑，整体审视一下 | 产出全仓（前后端、21 模板、`site.json`）14 项「自动/被动切换逻辑审计表」，并清除全部隐式切屏/局中全屏打断隐患（含护眼局中 `stage.show(sleepy)` 与 `rest-layer` 全屏弹出）。 | 全仓审计表 + 代码 diff + 静态门禁测试 |
| AC-3 | 之前就报过一次，怎么现在还有 | 给出完整历史复盘（`6b02246` → `1dcefa8` 单点修补漏网、`a334596`/`dc00cfd` 漏加 `StageShow.target_client_id` 与 SSE 剥离、#972 仅拦截出站未拦截入站），并固化永久静态防复发门禁。 | git log/blame 取证 + 静态防复发单测 |
| AC-4 | 包括玩久了之后觉得玩家玩不过去就换关之类的逻辑 / 简直在羞辱玩家 | ① `stage.wrong`（连错任意多次）、`stage.idle`（闲置任意久）、`eyecare.reached`（超时）均**零 `stage.show`**；② 21 模板源码零自动换关/降难切走；③ `site.json` 与 `tonglu.py` 三处提示词明确硬禁AI因玩久/连错/卡关擅自切关。 | 后端单测 + Playwright 局中连错/闲置/超护眼 E2E + 静态门禁 |

## 2. 安全验证

- `client_id` 参数严格白名单校验（`^[A-Za-z0-9_.-]{4,64}$`），注入/超长/路径穿越字符返回 `422`；
- 跨账号访问他人的 `stage/events`、`stage/stream`、`stage/state`、`agent/navigate` 一律返回 `404`，严防越权读写或跨属主切屏。

## 3. 诊断日志与再现排查指南

- **前端控制台日志**：拦截任何被动/跨端/过期切屏时输出 `[kids-island][stage-guard] blocked`（含 `reason`、`eventId`、`source`/`action`/`target`/`self`、`ts`，脱敏），并在 `window.__kidsIsland.getState()` 暴露 `blockedPassiveStageSwitches`、`lastBlockedStageSwitch`、`pendingEyecareReminder`。
- **后端日志**：`kids.app` 在拒绝关语音切屏时记录 `stage.switch.blocked_voice_off profile=<pid> target=<cid> endpoint=<ep>`。
- **再现排查步骤**：
  1. 宿主机查看 `docker logs supai-site-c6a10e8f-ff0` 搜索 `stage.switch.blocked_voice_off` 与 `/api/agent/navigate`、`/api/stage/navigate`；
  2. 浏览器控制台过滤 `[kids-island][stage-guard]` 并检查 `window.__kidsIsland.getState().lastBlockedStageSwitch`；
  3. 核对对应时间段是否有同账号第二设备或巡检 Task 并发调用切屏接口。

## 4. 回滚方案

- 仓库侧直接 `git revert <merge_commit>` 并触发镜像重建即可恢复；提示词与后端接口均向后兼容，无数据库破坏性迁移。
