# 目标 #999 验收文档：启蒙岛语音通话与唤醒链路五期防复发护栏与 v75 活体巡检

## 验收范围与门禁清单
1. **五期静态防复发门禁（纳入 `.github/workflows/backend-tests.yml` 强制执行）**：
   - 执行命令：`python tools/check_voice_wakeup_v5_guardrails.py`（支持 `--json` 输出结构化预算体检报告）；
   - 覆盖 5 条零债务硬规则：`V18`（eval 通道去重与 0ms 快退）、`V19`（只读零污点/运行时 `dom_mutated` 后端补标/通关三关推荐解耦）、`V20`（默认开麦+进站唤醒+静默同步+主动关麦四态联合）、`V21`（4 项资源预算硬门禁与 15 个懒加载模块防回流）、`V22`（五期文档与 CI 接线）。
   - 同时 `tools/check_voice_wakeup_v3_guardrails.py` 规则 `V9` 同步纳入 `lesson-result.js`、`voice-stage-bridge.js`、`action-sync.js`、`eyecare-rest.js`、`stage-eval-action.js` 防回流清单。
2. **自动化动态回归与反向变异验证**：
   - 后端测试：`pytest backend/tests/test_goal999_voice_wakeup_guardrails_v5.py -v`（覆盖 `V18~V22` 全量正向 + 反向变异阻断 + 后端交互桥/污点/快退契约）；
   - 前端 E2E：`pytest frontend_tests/test_goal999_voice_v5_joint_contract_e2e.py -v`（覆盖结算后 `stage_eval` 不超时、只读零污点、运行时 `dom_mutated` 补标、切关 `_cleanup` 0ms 快退、`click_stage_action` 与 `w08-coding-classify` 通关三关推荐协同、四态联合契约与懒加载首屏 0 请求）。
3. **现网 `https://kids-island.tonglu.ai/` v75 活体巡检与 `#865` 探针**：
   - `#865` 探针 `scripts/site_voice_e2e_probe.py` 7/7 全绿（真登录、SDK 200、反查 Task 2100 真唤醒、真中文语音对话闭环与下行 TTS 非静音能量、`/api/profiles` 零损毁、安全边界全过）；
   - 桌面 `1280×800` / iPad `1024×768` / 手机 `390×844` 三视口真浏览器脱敏截图与 `/data/kids.db` 测前测后 SHA256 一致性校验。
4. **测试环境与安全边界**：
   - 仅使用启蒙岛自有永久站 `https://kids-island.tonglu.ai/` 与本地临时 SQLite 服务，严禁调用 `acquire_test_env` / `test.simishu.ai`、严禁公开站点或破坏 `/data/kids.db`。
