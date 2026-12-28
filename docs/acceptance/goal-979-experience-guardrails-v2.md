# 目标 #979 验收清单：启蒙岛双视口体验与交互状态防复发护栏二期

## 1. 背景与目标
- 触发依据：平台 `repeated_fault_alerts` 告警（同主题近 14 天出现 `#912` / `#922` / `#977` 3 次集中修复）。
- 目标：深度复盘 `#912 → #922 → #924 → #977` 演进与漏测盲区，在 `acmol/kids-island` 落地严格零债务的二期静态守卫（E7~E10）与双视口/状态机 Playwright 自动护栏，彻底杜绝同类前端状态漂移、窄屏胶囊遮挡、关麦误导字幕、缺回首页入口与浮层遮挡回归。

## 2. 落地文件清单
- `tools/check_experience_quality_v2_guardrails.py`：二期零债务静态门禁（E7~E10）
- `.github/workflows/backend-tests.yml`：接入 E7~E10 静态门禁到 CI
- `backend/tests/test_goal979_experience_guardrails_v2.py`：E7~E10 单元测试 + 4 规则全量反向变异击杀 + CLI 子进程测试
- `frontend_tests/test_goal979_dual_viewport_and_state_guardrails_e2e.py`：双视口（1280×800 & 390×844）10 场景悬浮碰撞/热区/溢出矩阵 + 家长保存状态避让 + 语音双键状态机与字幕语义不变量 + 3 模板回首页闭环 + 5 组浏览器在线反向变异击杀（自动纳入 4 分片 CI）
- `docs/postmortems/experience-quality-guardrails.md`：升级二期深度复盘章节（§5）与新功能开发/验收防复发强制检查清单

## 3. 核心验收指标
1. `python tools/check_experience_quality_v2_guardrails.py` 在最新 `master`（含 `#977`）返回 `0`（0 blocking），在 `#977` 修复前提交 `f150554` 上稳定拦截并报出全部 4 条规则共 24 项阻断；
2. `pytest backend/tests/test_goal979_experience_guardrails_v2.py` 全绿（含 4 组独立静态反向变异击杀）；
3. `pytest frontend_tests/test_goal979_dual_viewport_and_state_guardrails_e2e.py` 双视口全绿（含 5 组真实浏览器 DOM/状态机反向变异击杀、字幕 XSS 安全测试与关麦零站点助手外发验证）；
4. 既有门禁（`check_experience_quality_guardrails.py`、`check_voice_wakeup_*`、`build_templates.py --check`、`verify_site_release.py`、`e2e_shards.py --verify`）及云端 CI 全部绿灯，PR `mergeable_state=clean`。
