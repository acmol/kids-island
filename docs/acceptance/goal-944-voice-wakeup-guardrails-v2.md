# 目标 #944 验收标准：启蒙岛语音通话与唤醒链路二期反思与防复发护栏

## 1. 验收范围
1. **深度复盘与文档沉淀**：
   - `docs/voice-wakeup-cross-repo-guide.md` 完整记录 `#878` 之后漏出 `#939` 的真实 commit SHA、时间线、4 大测试盲区、6 项全仓同构盲区排查矩阵、新增 3 条硬契约（第 7～9 条）与 `#865` 语音探针/冷启动窗口配合规范；
   - `docs/history/goal-944-voice-wakeup-guardrails-v2/design.md` 与本验收文档齐备。
2. **同构盲区排查与零冲突协同**：
   - 完整识别并记账 `voice.js:188-190` `ws.onopen` 假绿灯与 `supai-sdk-bridge.js:314-320` 失败后 `existing` script 永久挂起两处同构盲区；与并行 PR #70（`#939`）保持零文件重叠，并在 PR #70 代码树上实测证实 8 项 `#939` 基线债务全部自动归零、仅剩 1 项 PR #70 遗漏的 `voice.js` 假绿灯仍被精准捕获。
3. **自动化静态防复发守卫与后端单测（先红后绿 + 全规则反向变异击杀）**：
   - `tools/check_voice_wakeup_guardrails.py`（V1~V6）+ `tools/voice_wakeup_baseline.json` 接入 `.github/workflows/backend-tests.yml`；
   - `backend/tests/test_goal944_voice_wakeup_guardrails_v2.py` 覆盖真实仓库基线不扩张、strict 模式与债表一致、干净仓库 `--strict-no-debt` 全绿与债务 retired、V1~V6 全部 6 条规则代码级反向变异击杀与 CLI 集成验证。
4. **双视口（1280×800 & 390×844）UI 契约与慢网故障注入 E2E**：
   - `frontend_tests/test_goal944_voice_wakeup_contract_v2_e2e.py` 自动纳入 4 分片，覆盖：
     - 真实 `<script src="/_supai/sdk.js">` 慢网延迟加载（非预注入）接管与 503 降级时 `voice.js` 零废弃 WS `hello` 帧；
     - `audit_standby_call_button` / `audit_talk_layer_unique_buttons` / `audit_subtitle_rail_no_truncation` 实测与真浏览器在线 DOM 反向变异击杀；
     - 401/403 响应夹带敏感令牌与 XSS 载荷时的零泄露、零 XSS、零黑话安全验证。
5. **红线遵守**：
   - 严禁调用 `acquire_test_env` 或借用 `test.simishu.ai`；严禁重启同路主平台；不破坏 `https://kids-island.tonglu.ai/` 私有访问与 `/data/kids.db` 属主正式档 `id=1`；云端全部 CI 全绿且 PR 保持 open & `mergeable_state=clean` 等待独立验收。

## 2. 自动化验证命令
- `python3 tools/check_voice_wakeup_guardrails.py`
- `python3 tools/check_voice_wakeup_guardrails.py --strict-no-debt`（在 `#939` 合入前应精准报告 `#939` 基线内 7 项，`#939` 合入后应退出 0）
- `python3 -m pytest backend/tests/test_goal944_voice_wakeup_guardrails_v2.py -v`
- `python3 -m pytest frontend_tests/test_goal944_voice_wakeup_contract_v2_e2e.py -v`
- `python3 -m pytest frontend_tests/test_stage5_bridge_e2e.py -k voice -v`
- `python3 tools/e2e_shards.py --verify --total 4`
- `python3 tools/build_templates.py --check`
- `python3 -m pytest backend/tests -q`
