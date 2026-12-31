# 目标 #1117 验收文档：`block_maze` 执行引擎语义与全量关卡状态机防复发护栏（BMS1~BMS6）

## 1. 测试环境与红线约束
- **本项目专属环境**：本地真实 `uvicorn + SQLite + Playwright Chromium` 与小小AI启蒙岛专属正式站 `https://kids-island.tonglu.ai/`（`site_id: c6a10e8f-ff03-465b-94ca-3adf9a3e682a`，`tier=private`，`KIDS_DB=/data/kids.db`）。
- **严禁事项**：严禁借用同路平台测试环境 `test.simishu.ai` 或调用 `acquire_test_env`，严禁重启同路主平台，严禁擅自公开站点或打印密钥。

## 2. 自动化门禁与验证命令
```bash
# 1. 本期核心语义不变量门禁（BMS1~BMS6 严格零债务，自动扫描全仓 >= 80 个 block_maze 子关）
python tools/check_block_maze_semantics_guardrails.py
python tools/check_block_maze_semantics_guardrails.py --json

# 2. 本期后端单测：全仓 80 关语义检验 + BMS1~BMS6 逐条反向变异击杀 + 安全边界校验
python -m pytest backend/tests/test_goal1117_block_maze_semantics_guardrails.py -vv

# 3. 本期前端真浏览器 E2E：Python vs Chromium JS 解释器全模式逐字段差分等价 + 双视口 UI 实测与脱敏截图
python -m pytest frontend_tests/test_goal1117_block_maze_semantics_e2e.py -vv

# 4. 既有 block_maze 契约护栏（BM1~BM8）、模板/前端构建同步、E2E 8 分片覆盖率与 V25 零等待守卫
python tools/build_templates.py --check
python tools/build_frontend.py --check
python tools/check_block_maze_contract_guardrails.py
python tools/check_voice_wakeup_v6_guardrails.py
python tools/e2e_shards.py --verify --total 8

# 5. 全量后端单测与站点发布包权限/代理契约硬守卫
python -m pytest backend/tests -q
python tools/build_site_zip.py --image ghcr.io/acmol/kids-island-backend:ci-check --out /tmp/ci-site-release.zip
python tools/verify_site_release.py --zip /tmp/ci-site-release.zip --strict-proxy
```

## 3. 验收核对项
1. `docs/postmortems/goal-1117-block-maze-semantics-reflection.md` 完整复盘 `#930/#1034/#1066/#1113` 四次故障与 `#1082` 的 4 个结构性盲区；
2. `tools/check_block_maze_semantics_guardrails.py`（`BMS1~BMS6`）在对齐含 `#1113` 修复的 `master` 后严格 0 blocking 通过，且已在 `.github/workflows/backend-tests.yml` 接线为 CI 必跑门禁；
3. `BMS1~BMS6` 每条规则均通过隔离临时仓库反向变异验证（改坏实现/拆 CI/引入 `wait_for_timeout` 必红灯拦截）；
4. `frontend_tests/test_goal1117_block_maze_semantics_e2e.py` 在真实 Chromium 中跑通 Python vs JS 解释器逐字段行为差分等价验证与桌面/手机双视口 UI 实测（附脱敏截图），零 `wait_for_timeout`，纳入 8 分片覆盖；
5. 与并行 Task #3314（`#1113`）源码零冲突、对齐最新 `master` 且云端 CI 全绿 `clean`；验收通过并合入后按属主授权发布更新至 `https://kids-island.tonglu.ai/` 并完成 `scripts/site_voice_e2e_probe.py` 真端到端活体实证。
