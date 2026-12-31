# 验收清单：启蒙岛站点代理通道 3 项站点侧缺陷修复（目标 #1086）

设计文档：[design.md](../history/goal-1086-site-agent-channel-defects/design.md)

## 自动化验证矩阵

| 维度 | 测试文件 | 核心断言 |
|---|---|---|
| **P1 `stage_eval` 自动返回与安全边界** | `frontend_tests/test_goal1086_site_agent_channel_defects_e2e.py` | 真实无头 Chromium 沙箱（`sandbox="allow-scripts"`）验证裸表达式、DOM 查询、裸对象字面量、多语句 `const`/`let` + 尾表达式、无分号多行、显式 `return`、`await` Promise、行尾注释、严格单次执行计数器（零二次执行）、纯声明零 `SyntaxError`、非法语法 `ok=false`、`readonly=true` 写拦截与 `dom_mutated` 审计 |
| **P4 `click_stage_action` 直连 SDK action 与延迟对比** | `backend/tests/test_goal1086_site_agent_channel_defects.py` + `frontend_tests/test_goal1086_site_agent_channel_defects_e2e.py` | `site.json api[]` 摘除慢队列 `click_stage_action`、三处 `system_prompt` 一致且预算 0 告警、前端 SDK action 毫秒级点击（实测 `<100ms` 对比断连 SSE `>=800ms`）、`compact=true` 严格 `<900B`、后端兼容端点 `deprecated=True` 且跨用户 404 安全隔离 |
| **P3 `onDomSnapshot` 沙箱穿透与隐私隔离** | `frontend_tests/test_goal1086_site_agent_channel_defects_e2e.py` | 新版 `site-sdk.js` 仿真触发 `onDomSnapshot` 成功采回 `block_maze` `#palette`/`#program` 可见积木与文本；旧版 `site-sdk.js`（无 `onDomSnapshot`）初始化零报错；家长锁/家长看板私密层返回 `null` 严防泄露；`[data-supai-private]` 与 `input[type=password]` 严防泄露；iPad 横竖屏脱敏截图留证 |
| **反向变异击杀与全量门禁** | `backend/tests/test_goal1086_site_agent_channel_defects.py` | 故意回流 `click_stage_action` 至 `site.json api[]` 时 `build_site_zip` / V5 / V8 三重门禁立即红灯击杀；破坏 `buildStageEvalBody` 或 `onDomSnapshot` 注册时回归测试立即变红 |

## 正式站上线复核项

1. **[auto]** `acmol/kids-island` PR 云端全部 CI 检查（`backend-tests`、`frontend-tests` 4 分片 + summary、`image.yml`）全绿并合入 `master`。
2. **[auto]** 使用 `tools/build_site_zip.py` + `tools/verify_site_release.py` 打包校验后发布至正式永久站 `https://kids-island.tonglu.ai/`（`site_id: c6a10e8f-ff03-465b-94ca-3adf9a3e682a`，保持 `tier=private` 与 `KIDS_DB=/data/kids.db` 零污染）。
3. **[auto]** 复核正式站 4 项权限全部 `approved=true`、`Permissions-Policy: microphone=(self)`、`/healthz` 200，并通过隔离测试会话（`e2e-` 前缀）实测 `stage_eval` 返回值、`click_stage_action` 毫秒级直达与 `onDomSnapshot` 钩子采集并截脱敏图。
4. **[device]** 物理真机语音通话复测（待主平台 `supai` PR #1594 常规部署后叠加生效，不阻塞本目标通过与合并）。
