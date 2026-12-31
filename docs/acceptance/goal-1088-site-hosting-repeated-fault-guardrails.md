# 目标 #1088 验收文档：托管站点发布与代理通道防复发护栏（SH1~SH5 严格零债务）

## 1. 验收范围与产出清单
- **系统性复盘文档**：`docs/postmortems/goal-1088-site-hosting-repeated-fault-reflection.md`（完整记录 `#1024`、`#1067` 站点侧、`#1086` 的引入 commit、部署时间线、5 大盲区与复发排查命令）
- **永久静态与契约门禁（严格零债务）**：`tools/check_site_hosting_proxy_guardrails.py`（`SH1~SH5`）+ `tools/site_hosting_proxy_baseline.json`（`debts: {}`，永久零豁免配额）
- **发布守卫增强（严格代理模式）**：`tools/verify_site_release.py`（新增 `verify_site_proxy_contract()` 与 `--strict-proxy`，慢 SSE 路由直接返回非零退出码阻断）
- **标准 CI 接线**：`.github/workflows/backend-tests.yml`（每次 `pull_request` 与 `push master` 自动执行 `python tools/verify_site_release.py --zip /tmp/ci-site-release.zip --strict-proxy` 与 `python tools/check_site_hosting_proxy_guardrails.py --strict-no-debt`，按平台流程合入前要求全绿；当前仓库未启用 GitHub Branch Protection / Rulesets）
- **自动化契约与反向变异单测**：`backend/tests/test_goal1088_site_hosting_proxy_guardrails.py`（25 项单测，含 21 项独立反向变异击杀覆盖全部 `SH1~SH5` 与 `#1086` 5 项历史修复回退 + `--strict-proxy` CLI 非零阻断实证 + 安全边界测试）
- **真浏览器 Playwright 契约 E2E**：`frontend_tests/test_goal1088_site_hosting_proxy_contract_e2e.py`（0 处未标注固定等待，附双视口脱敏截图）

## 2. 逐项验收标准与自检命令
1. **严格零债务门禁通过（0 blocking / 0 tracked_debt / 0 retired_debt）**：
   ```bash
   python tools/check_site_hosting_proxy_guardrails.py --strict-no-debt
   # 期望退出码 0（PASS | mode=STRICT_NO_DEBT | blocking=0 | tracked_debt=0 | retired_debt=0）
   ```
2. **发布包代理契约严格校验通过**：
   ```bash
   python tools/build_site_zip.py --image ghcr.io/acmol/kids-island-backend:ci-check --out /tmp/ci-site.zip
   python tools/verify_site_release.py --zip /tmp/ci-site.zip --strict-proxy
   # 期望退出码 0，ok=true, errors=[], warnings=[], slow_sse_apis=[]
   ```
3. **21 项全量反向变异击杀（含 `#1086` 5 项修复回退、3 项 CI/基线自锁与 13 项结构/安全规则）**：
   ```bash
   python -m pytest -v backend/tests/test_goal1088_site_hosting_proxy_guardrails.py
   # 期望全部通过（含 21 项参数化变异 + 回退 5 项修复 CLI 返回 1 + 慢 SSE zip --strict-proxy CLI 返回 1）
   ```
4. **安全边界验证**：
   - 沙箱 iframe 严禁 `allow-same-origin`；
   - `stage_eval(readonly: true)` 拦截写操作返回 `readonly_violation`；
   - `isParentPrivate` 家长私密层拦截保留；
   - 正式站匿名访问返回 HTTP 302、`tier=private`、`KIDS_DB=/data/kids.db`、`KIDS_ALLOW_LOCAL_OWNER='0'`。
5. **测试环境与零污染要求**：
   - 全程零修改前后端运行期业务代码；
   - 不使用同路测试环境 `test.simishu.ai`、不调用 `acquire_test_env`、不重启同路主平台；
   - 正式站 `https://kids-island.tonglu.ai/` 只读核验健康且 `/data/kids.db` 零污染。
