# 目标 #925 验收文档：每日 5 分钟探险主线与错题智能变式闭环

## 1. 验收范围与通过标准
1. **后端确定性与闭环**：
   - `backend/tests/test_goal925_daily_quest_wrong_review.py` 全绿（覆盖 6 模板确定性变式无剧透、无错题新档 3 关持久化与换一换、43 条历史 `wrong_items` 老档盘活与 Leitner 1→3→7 连续 2 次独立通关置 `resolved=1`、3/3 宝箱幂等与不突破星星上限、跨 `owner_id` 越权拒绝、老库幂等迁移与有错温和回落）；
   - 全量 `backend/tests` 全部通过（0 失败）。
2. **前端双视口真实实测（Playwright + 真实 FastAPI/SQLite）**：
   - `frontend_tests/test_goal925_daily_quest_e2e.py` 全绿（桌面 `1440×900` + 手机 `390×844` 双视口无错题新档与 43 条错题老档均 0 水平溢出、0 元素/徽章裁切、0 应用报错、换一换与原抽屉保留无回退、点击错题变身卡打开变式舞台、3/3 开启宝箱并刷新持久化）；
   - 既有关键回归全绿：`test_lazy_loading_1mbps_e2e.py`（1Mbps 首屏 `< 160 KB`）、`test_stage6_polish_e2e.py`（全站按钮热区 ≥ 48×48px + 换装间 + 家长锁）、`test_goal864_playability_audit_e2e.py`、`test_goal912_patrol_p2_fixes_e2e.py`、`test_stage2_e2e.py`。
3. **发布包与质量防线门禁**：
   - `tools/build_site_zip.py` + `tools/verify_site_release.py` 通过（`state_summary_hint` 419 ≤ 500 字符）；
   - `tools/check_experience_quality_guardrails.py` 通过（`blocking=0`，零新增债务）；
   - `tools/e2e_shards.py --verify --total 4` 与 `tools/build_templates.py --check` 通过；
   - `acmol/kids-island` 云端全部 CI（`pytest` + 4 分片 `e2e` + `e2e-summary`）100% 全绿。
4. **并发避让与上线节奏**：
   - 与开放 PR #65（`#922`）无文件冲突；
   - 未通过独立验收前保持 PR `open`，不擅自合并或部署正式站。
