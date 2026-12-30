# 目标 #1070 验收文档：真实启蒙岛正式站 + DeepSeek 真实站点助手全关卡实操评测

## 1. 验收环境与边界
- **真实被测站点**：启蒙岛正式永久站 `https://kids-island.tonglu.ai/`（`site_id: c6a10e8f-ff03-465b-94ca-3adf9a3e682a`，`status=active`，私有访问不变）；
- **真实站点助手**：页面 `/_supai/sdk.js` 自动绑定的真实常驻站点助手（DeepSeek `deepseek-flash`，`effort=off`）；
- **严守红线**：不借用同路平台测试环境 `test.simishu.ai`、不调用 `acquire_test_env`、不重启同路主平台、不在外部扮演假助手、不绕路作弊、不泄露任何密钥/票据。

## 2. 验收项与检查方式

| 编号 | 验收项 | 验证方式 | 通过标准 |
|---|---|---|---|
| A1 | 真实站点 + 真实 DeepSeek 站点助手连通与无扮演验证 | 实跑 `tools/deepseek_live_level_eval.py` 核对 `run_meta.json` 与平台模型接口 `/web/api/models/tasks/{no}` | 绑定真实站点助手、生效模型 `deepseek-flash`、`sdk_status=connected`、100% 走真实消息通道 |
| A2 | 全模板全类型真实逐关实操评测（含非连麦缺陷对照） | 第 1 轮覆盖全部 5 个课程包 25 种模板/类型（26 个代表关）+ 第 2 轮长窗口重点复测（含 `#1065`/`#1066` 对应关与被误伤模板） | 逐关落盘 `results.jsonl`（PASS/FAIL、耗时、工具调用轨迹、脱敏截图），不篡改失败事实 |
| A3 | 失败根因分类与可落地修复方案 | 汇总按模板通过率、工具调用日志、区分在途 `#1064/#1065/#1066/#1067` 与新发现系统/模板短板 | 每类失败有真实日志/截图佐证与明确可执行修复方案 |
| A4 | 给属主的「清空启蒙岛正式数据」明确方法 | 核对 `backend/app/main.py` `_PROFILE_CASCADE_TABLES`（14 张关联表）、`DELETE /api/profiles/{pid}` 与家长看板 UI | 提供免命令行家长看板新建+删档一步法，以及全库彻底归零兜底说明 |
| A5 | 可复跑评测工具入库与云端 CI 全绿 | `backend/tests/test_deepseek_live_level_eval.py` 单测 + 变异验证 + 仓库全部静态门禁与 PR 云端 CI | 单测与变异验证通过，云端 CI 全绿且 `mergeable_state=clean` |
