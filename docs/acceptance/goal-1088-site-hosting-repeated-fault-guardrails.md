# 目标 #1088 验收文档：托管站点发布与代理通道防复发护栏（SH1~SH5）

## 1. 验收范围与产出清单
- **系统性复盘文档**：`docs/postmortems/goal-1088-site-hosting-repeated-fault-reflection.md`（完整记录 `#1024`、`#1067` 站点侧、`#1086` 的引入 commit、部署时间线、5 大盲区与复发排查命令）
- **永久静态与契约门禁**：`tools/check_site_hosting_proxy_guardrails.py`（`SH1~SH5`）+ `tools/site_hosting_proxy_baseline.json`（棘轮基线，支持 `--strict-no-debt` 与 `--json`）
- **发布守卫增强**：`tools/verify_site_release.py`（新增 `verify_site_proxy_contract()` 与 `--strict-proxy`，向后兼容既有 `--zip` / `--site-json` 接口）
- **CI 必填门禁接线**：`.github/workflows/backend-tests.yml` 接入 `python tools/check_site_hosting_proxy_guardrails.py`
- **自动化契约与反向变异单测**：`backend/tests/test_goal1088_site_hosting_proxy_guardrails.py`
- **真浏览器 Playwright 契约 E2E**：`frontend_tests/test_goal1088_site_hosting_proxy_contract_e2e.py`（0 处未标注固定等待，附双视口脱敏截图）

## 2. 逐项验收标准与自检命令
1. **默认棘轮通过 + 严格模式捕获 `#1086` 存量缺陷先红**：
   ```bash
   python tools/check_site_hosting_proxy_guardrails.py
   # 期望退出码 0（blocking=0, tracked_debt=5）
   python tools/check_site_hosting_proxy_guardrails.py --strict-no-debt
   # 期望退出码 1（blocking=5，精准命中当前 master 未合入 #1086 的 5 条真实缺陷）
   ```
2. **模拟合入 `#1086`（PR #133）修复后全绿清零**：
   - `backend/tests/test_goal1088_site_hosting_proxy_guardrails.py::test_sh_guardrails_zero_debt_after_goal1086_fixes_applied` 证明合入 PR #133 后 `SH1~SH5` 全部 `blocking=0, tracked_debt=0, retired_debt=5`，且 `verify_site_release --strict-proxy` 0 错误 0 告警通过。
3. **逐规则反向变异击杀（先红后绿）**：
   - `backend/tests/test_goal1088_site_hosting_proxy_guardrails.py` 覆盖 `SH1~SH5` 及 `verify_site_release.py` 全部 12+ 项独立反向变异，改坏必红并命中精准规则/错误标识。
4. **安全边界验证**：
   - 沙箱 iframe 严禁 `allow-same-origin`；
   - `stage_eval(readonly: true)` 拦截写操作返回 `readonly_violation`；
   - `isParentPrivate` 家长私密层拦截保留；
   - 正式站匿名访问返回 HTTP 302、`tier=private`、`KIDS_DB=/data/kids.db`。
5. **发布前打包守卫实测**：
   ```bash
   python tools/build_site_zip.py --image ghcr.io/acmol/kids-island-backend:ci-check --out /tmp/ci-site.zip
   python tools/verify_site_release.py --zip /tmp/ci-site.zip
   ```
6. **测试环境与零冲突要求**：
   - 全程不修改并行 PR #133 / PR #128 占用的产品业务文件；
   - 不使用同路测试环境 `test.simishu.ai`、不调用 `acquire_test_env`、不重启同路主平台；
   - 正式站 `https://kids-island.tonglu.ai/` 只读核验健康且 `/data/kids.db` 零污染。
