# 目标 #714 验收清单（启蒙岛星星激励、默认清零安全阀、学习档案与职责边界）

1. **后端自动化测试**：
   - `python -m pytest backend/tests/test_goal714_star_incentives_and_memory.py -v`（覆盖 `remix-` 封堵、双 `ack` 400/200、JS 注入默认清 0 + `keep_score` 标红、演示模式单向锁 409 与四重屏蔽、反水局与换皮 100%→50%→0% 衰减、`#735` 多知识点 `meta` 兼容、双每日限额与家长暂停、学习档案 `/data/memory` 硬隔离/快照回滚/跨账号 404、`viewer_is_site_owner_or_admin` 防冒充及 `site.json` 契约）。
   - `python -m pytest backend/tests -q` 全部通过（无回归）。
2. **Playwright 浏览器全链路 E2E**：
   - `python -m pytest frontend_tests/test_goal714_star_incentives_e2e.py frontend_tests/test_stage5_bridge_e2e.py frontend_tests/test_game_finish_notify_e2e.py -v`
   - 核验横屏 1024×768 与竖屏 768×1024 零溢出，主舞台角落演示/JS 注入角标不占主内容区，家长看板配额/审计红标/学习档案可视化校正完整可读。
3. **云端 CI 与线上发布**：
   - `backend-tests`、`frontend-tests`、`image` 三项全绿；
   - 合入 `master` 并等待 GHCR 镜像构建完成后，使用 `tools/build_site_zip.py --mode full` 打包并发布更新 `https://kids-island.tonglu.ai/`，完整保留 `/data/kids.db` 既有数据与 `#699` 4 项权限及 scopes。
