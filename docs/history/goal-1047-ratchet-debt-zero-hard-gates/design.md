# 目标 #1047 设计说明：清零启蒙岛 #1046 守卫（V27~V30 / E15~E17）历史棘轮债务并锁定硬门禁

## 1. 背景与动因
- 目标 `#1046`（PR `#109`，合入 `61389978`）在业务修复 `#1043`（PR `#110`）与 `#1040`/`#1044`（PR `#111`）之前落地，为 `V27~V30`（`tools/voice_wakeup_v7_baseline.json`，6 项）与 `E15~E17`（`tools/experience_quality_v4_baseline.json`，2 项）建立了并发棘轮基线。
- `#1043` 与 `#1040`/`#1044` 均已合入 `master` 并上线正式站 v92。继续保留棘轮基线会使已修问题具备回退免检口子，削弱守卫阻断力。
- 同时一并巡检历史一期（`E1~E6`）、二期（`V1~V7`）、三期（`E11~E14`）与六期（`V23~V26`）全部棘轮基线，彻底清零已退役债务。

## 2. 全量棘轮基线盘点与处置方案

| 守卫期次 | 基线文件 | 盘点现状 | #1047 处置方案 |
|---|---|---|---|
| 四期体验 `E15~E17` | `tools/experience_quality_v4_baseline.json` | 2/2 债务已由 `#1040` 清零，`--strict-no-debt` 已直接 PASS | 清空 `debts: {}`、归档 `retired_history`；CI 切 `--strict-no-debt`；`E17` 自完备守卫锁死 CI 必须带 `--strict-no-debt`；移除 `test_goal1046_nav_subtitle_narrow_notice_e2e.py` 中并行棘轮宽容分支 |
| 七期语音 `V27~V30` | `tools/voice_wakeup_v7_baseline.json` | 3/6 已清零；2/6 为真实 P2 存量漏网（`数学` 错路由 `science_lab` `phys-g5-lever-01`、`数学游戏`/`语文`/`语文游戏` 404）；1/6 为 `V28` 静态正则与 `#1043` `out.btns`/`src.dq` 紧凑入口契约未对齐 | ① 在 `backend/app/main.py` `_find_lesson_for_agent_navigate` `query_template_aliases` 末尾补齐 `"数学游戏"/"数学小游戏"/"数学" → "count_bond"` 与 `"语文游戏"/"语文小游戏"/"语文" → "hanzi_magic"`（置底不抢占 `"生活数学"`/`"古诗"`/`"拼音"` 等细分学科）；<br>② 加固 `V28` 静态守卫，验证 `buildSdkPushSnapshot` 在 `stage === "companion"` 下输出 `out.btns`（含 `pc.recommendations` 与 `src.dq`）且 `frontend/app.js` 透传 `dq`；<br>③ 清空 `debts: {}`、归档 `retired_history`；CI 切 `--strict-no-debt`；`V30` 锁死 `--strict-no-debt`；移除 `test_goal1046_reflection_guardrails_v7_e4.py` 中 V29 条件判断 |
| 一期体验 `E1~E6` | `tools/experience_quality_baseline.json` | 12 项中 7 项已由 `#922` 彻底清零（`E1:template`、`E2`、`E3`、`E5`×2、`E6`×2）；余 5 项为 `courses/english/course-pack.json` K 段 JSON 元数据 `ipa`（前端模板已隐藏） | 删除 7 项已退役债务并归档 `retired_history`，锁定 `E2`/`E3`/`E4`/`E5`/`E6` 及 `E1:template` 严格 0 容忍；保留 5 项课程包元数据债计数并单列后续改进建议 |
| 二期语音 `V1~V7` | `tools/voice_wakeup_baseline.json` | 已 0 债务，CI 已带 `--strict-no-debt` | 保持严格 0 债务 |
| 三期体验 `E11~E14` | `tools/experience_quality_v3_baseline.json` | 已 0 债务，CI 已带 `--strict-no-debt` | 保持严格 0 债务 |
| 六期语音 `V23~V26` | `tools/e2e_wait_guard_baseline.json` | `521/521` 与基线持平 | 保持不扩张基线 |

## 3. 安全与回归边界
- 泛化词 `"数学"` / `"语文"` 置于 `query_template_aliases` 末尾，按顺序子串匹配不抢占任何已定义的细分学科（`"生活数学"`、`"分数"`、`"几何沙盒"`、`"古诗"`、`"拼音"`、`"识字"`、`"造句"` 等）。
- 显式关麦态 `/api/agent/navigate` 409 拦截、非法 `client_id` 422、XSS/SQLi 恶意 `query` 404 不崩溃、家长私密层 `interactive_actions == []` 等安全防线保持不变并由测试持续锁死。
- 因包含 `backend/app/main.py` 2 行 P2 业务路由修复，按属主 2026-12-19 授权，在 CI 6/6 全绿并合入 `master`、GHCR 镜像构建完成后发布更新至 `https://kids-island.tonglu.ai/`，保持私有访问、权限完整与 `/data/kids.db` 零污染。
