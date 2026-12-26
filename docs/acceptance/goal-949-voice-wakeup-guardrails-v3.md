# 目标 #949 验收标准：启蒙岛语音通话与唤醒链路三期反思与防复发护栏

## 1. 核心验收条目
1. **三维度深度复盘完备**：`docs/voice-wakeup-cross-repo-guide.md` 第七～九章及交付报告完整剖析 `#878/#944` 与 `#865` 7/7 探针仍漏出 `#947` 的三大盲区（真机 Android WebView 原生桥 vs 无头 fake stream、单轮短探针 vs 长对话中途断流与半双工门控、跨仓契约漂移），并核实 `#947` 引入 commit (`51094521f33f`, PR `#1464`) 与时间线。
2. **遗留同构缺陷与债表彻底收口**：
   - `frontend/js/voice.js` 消除 `ws.onopen` 假绿灯，收到服务端 `ready` 才置 `tonglu_vcall`/`callActive=true`，正确处理 `error`/`bye` 帧，并将 HTTP `401` 显式分类为 `auth_expired`；
   - `frontend/sw.js` 缓存版本递增至 `kids-island-shell-v22`；
   - `tools/voice_wakeup_baseline.json` 9 项历史债务归零，`python tools/check_voice_wakeup_guardrails.py --strict-no-debt` 返回 0。
3. **三期静态守卫 `V8~V12` 落地并经先红后绿 + 变异击杀**：
   - `tools/check_voice_wakeup_v3_guardrails.py` 全部 5 条规则（`V8~V12`）在真实仓库返回 0；
   - `backend/tests/test_goal949_voice_wakeup_guardrails_v3.py` 覆盖 `V8~V12` 每一条规则的真实代码级反向变异击杀（改坏即红）；
   - `.github/workflows/backend-tests.yml` 已接入二期 `--strict-no-debt` 与三期 `check_voice_wakeup_v3_guardrails.py`。
4. **真实浏览器故障注入回归与安全验证**：
   - `frontend_tests/test_goal949_voice_wakeup_contract_v3_e2e.py` 在本地真实 uvicorn + SQLite + Playwright Chromium 下通过（覆盖 `voice.js` 无假绿灯、`401/403` 分类与凭据/XSS 脱敏、半双工 `UplinkGate` 看门狗自愈、中途 `uplinkStalled`/`audioSuspended` 双视口 1280×800 & 390×844 切换与恢复）；
   - `frontend_tests/test_lazy_loading_1mbps_e2e.py` 验证首屏传输严格 `< 160 KB`。
5. **零冲突与红线合规**：
   - PR 与 `acmol/kids-island#72` 零文件冲突，`mergeable_state=clean`，云端必填 CI 全绿；
   - 未使用 `test.simishu.ai` 或 `acquire_test_env`，未重启主平台，未污染 `/data/kids.db`。
