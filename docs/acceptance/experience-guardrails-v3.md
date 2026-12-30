# 启蒙岛双视口与窄屏满载/深嵌套体验防线三期验收文档（目标 #1036）

## 1. 验收范围
- **复盘文档**：`docs/postmortems/experience-quality-guardrails.md` §6（承接 `#924` 一期、`#979/#980` 二期，完整剖析 `#930`/`#1034` 漏测盲区与全仓 26 个模板窄屏体检表）。
- **静态护栏与基线**：`tools/check_experience_quality_v3_guardrails.py`、`tools/experience_quality_v3_baseline.json`、`backend/tests/test_goal1036_experience_quality_v3_guardrails.py`、`.github/workflows/backend-tests.yml`。
- **窄屏极限态 E2E 护栏**：`frontend_tests/test_goal1036_narrow_viewport_dense_guardrails_e2e.py`（自动纳入 4 分片 CI，0 处脆弱固定等待）。

## 2. 逐项验收命令与标准
1. **三期静态守卫（默认棘轮模式）**：
   - 命令：`python tools/check_experience_quality_v3_guardrails.py`
   - 标准：退出码 `0`，`scanned_templates >= 25`，`blocking=0`，`E14_V3_GUARDRAIL_SELF_INTEGRITY` 严格 `0` 债务。
2. **后端契约单测与全规则反向变异击杀**：
   - 命令：`python -m pytest backend/tests/test_goal1036_experience_quality_v3_guardrails.py -v`
   - 标准：全部用例通过，证实 `E11~E14` 每一条规则在注入缺陷后均能红灯拦截、修复后全绿，棘轮能拦截新增债务并在债务清零后平滑转入 `RETIRED DEBT` 与 `--strict-no-debt` 通过。
3. **跨护栏兼容性校验**：
   - 命令：`python tools/check_experience_quality_guardrails.py && python tools/check_experience_quality_v2_guardrails.py && python tools/check_voice_wakeup_v6_guardrails.py && python tools/e2e_shards.py --verify --total 4`
   - 标准：全部 `0` 阻断，新 E2E 文件满足 V25 零固定等待红线且被 4 分片 100% 覆盖。
4. **窄屏极限交互态 E2E（本地真实 uvicorn + SQLite + Chromium）**：
   - 命令：`python -m pytest frontend_tests/test_goal1036_narrow_viewport_dense_guardrails_e2e.py -v`
   - 标准：4 条测试全部通过（覆盖 `352×626`、`390×844` 两层重复嵌套、10 类高密度跨模板矩阵、4 类在线 DOM 反向变异击杀与 XSS 纯文本安全验证），产出真实脱敏截图。
5. **并发防冲突与合规核验**：
   - `git diff --name-only origin/master` 确认 0 处修改 `templates_src/*`、`templates/*`、`frontend/*`、`backend/app/*`、`courses/*`、`site.json`；
   - 不使用同路测试环境 `test.simishu.ai` 或 `acquire_test_env`，不覆盖线上正式站；
   - GitHub PR `open` 且 `mergeable_state=clean`，云端全部 CI（`pytest` + 4 shard `e2e` + `e2e-summary` + `image/build`）100% 全绿。
