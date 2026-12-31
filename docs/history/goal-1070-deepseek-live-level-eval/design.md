# 目标 #1070 设计说明：真实启蒙岛正式站 + DeepSeek 真实站点助手逐关评测工具

## 1. 背景与原始约束（最高权威）
- 属主（2026-12-30 16:31–16:33 UTC，主控 Task #17 语音原话）要求：
  - **直接面向真实正式站** `https://kids-island.tonglu.ai/` 与**真实站点助手（DeepSeek `deepseek-flash`）**，严禁外部用 DeepSeek 扮演/模拟站点助手，严禁写旁路辅助脚本绕路作弊；
  - 逐关切入页面并模拟发送真实用户文字「请帮我教我过这一关，请你来操作来帮我通过这一关」，唯一目的是发现真实卡点与系统短板，记下所有通不过的关卡并制定可落地修复方案；
  - 属主明确授权允许污染正式站数据，但要求提供清晰、安全、可一键/一步操作的清空正式数据方法（以备回家前清空重来）。

## 2. 架构与核心设计（`tools/deepseek_live_level_eval.py`）
1. **真实认证与连麦通道还原**：
   - 经同路平台 `POST /supai/v1/web/login-link` 获取一次性登录票据（不落盘、不打印），在 Playwright 上下文中经 `https://tonglu.ai/web/auth/ticket` 建立真实登录态后访问 `https://kids-island.tonglu.ai/`；
   - 通过 Chromium `--use-fake-device-for-media-stream` + 纯静音 WAV 还原真人打开页面时的连麦建连态（绝不合成假语音），确保真实站点助手被 `/_supai/sdk.js` 正常绑定且 `click_stage_action` 不被 `isSdkSwitchBlocked()` 拦截；
   - 另保留 `--no-fake-mic` 模式用于复现并回归验证「未连麦态纯文字操控被前端静默拦截超时 5s」的真实架构缺陷。
2. **逐关驱动与零作弊判定**：
   - 从线上 `/api/courses` 与 `/api/courses/{pack_id}/catalog` 动态拉取全部 5 个课程包 479 关目录，支持 `--pack` / `--template` / `--lesson` / `--sample-per-template` / `--resume` 断点续跑；
   - 每关仅使用页面真实切关入口 `window.__kidsIsland.navigateLocal` 切入关卡，通过 `POST /supai/v1/tasks/{task_no}/messages`（`multipart/form-data`）发送一字不改的用户原话；
   - 仅以页面真实结算请求（`/lesson-result`、`/game-sessions/finish`）或 `resultOpen`/`templateState.finished` 判定 PASS，严禁修改任何游戏状态；
   - 严禁向站点助手发送 `/clear`（平台语义为永久关闭 Task），关间仅在超时残留时用温和 `/steer` 终止上一轮动作并等待 `idle`。
3. **取证与确定性根因归类**：
   - 自动提取每关真实站点助手的完整 `tool_use` / `tool_result` / `assistant` 轨迹（经 `sanitize_text()` 脱敏）与代表性 PASS/FAIL 截图；
   - 确定性归类 `PASS_CLEAN`、`PASS_TAINTED`、`FAIL_VOICE_GUARD_BLOCKED`、`FAIL_MULTI_STEP_TIMEOUT`、`FAIL_CLICK_TIMEOUT_OR_NOT_MATCHED`、`FAIL_IFRAME_DOM_ISOLATION`、`FAIL_STAGE_EVAL_ERROR`、`FAIL_DRAG_OR_NON_CLICK_INTERACTION`、`FAIL_SPEECH_INPUT_REQUIRED`、`FAIL_NON_QUIZ_NO_FINISH_HOOK`、`FAIL_STAGE_STATE_INSUFFICIENT`、`FAIL_AI_LOGIC_OR_GIVEUP`、`FAIL_AGENT_TIMEOUT`。
4. **CI 隔离与安全边界**：
   - 默认手动按需执行，不绑定 PR CI 消耗外部模型额度；
   - 配套纯单元测试 `backend/tests/test_deepseek_live_level_eval.py` 纳入常规后端 pytest 门禁，验证筛选、断点续跑、全部分类器分支、静音 WAV 生成与凭据脱敏。
