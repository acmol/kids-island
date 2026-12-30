# 目标 #1060 验收说明：启蒙岛 P1-F1 字体防雪崩与 P1-F2 请求风暴/轮询单飞/缓存治理

## 1. 验收范围
- 对应目标：`#1060`
- 唯一运行与测试环境：正式永久站 `https://kids-island.tonglu.ai/`（`site_id: c6a10e8f-ff03-465b-94ca-3adf9a3e682a`，`tier=private`，`KIDS_DB=/data/kids.db`）
- 严禁触碰并行目标 `#1061`（字幕/竖屏按钮样式）与 `#1062`（多孩交互/家长看板刷新钮/无麦 Toast）。

## 2. 自动化与反向变异门禁
1. 后端与静态契约：`backend/tests/test_goal1060_perf_f1_f2.py`、`test_lazy_loading_and_cache.py`、`test_goal1002_site_json_budget_governance.py`、`test_goal1012_*`、`test_goal1024_*` 及全套 12 项静态守卫全绿，首屏壳体积 `144.24 KB <= 148 KB`（零告警）。
2. Playwright E2E：`frontend_tests/test_goal1060_perf_f1_f2_e2e.py` 与 `test_lazy_loading_1mbps_e2e.py` 全绿，覆盖零大字体雪崩、切关 15ms 突发=1、`agent/commands` 慢网 6 并发在途峰值=1、`boot()` 并行及 SW 模板重载缓存命中与安全边界。
3. 反向变异验证：分别破坏 CSS 字体声明、`agent/commands` 单飞锁、`scheduleStateReport` 微批合并与模板哈希同步，对应单测/E2E/构建校验均立即判红。

## 3. 正式站上线验收项
1. 改前(v98) vs 改后 正式站 CDP Network 瀑布量化对比（冷首屏、热首屏、首次开选课抽屉+进迷宫、二次/三次切关、重载回访模板缓存、家长锁）。
2. 三视口（`1024×768`、`390×844`、`352×626`）脱敏实拍截图。
3. 安全与发布校验：匿名 `/` 与 `/healthz` 双 302、容器 `/healthz` 200、`tools/verify_site_release.py`（4 权限 + 4 `platform_scopes` + `has_agent=true`）、`#865` 线上语音探针 `site_voice_e2e_probe.py` 与 `/data/kids.db` 17 表前后零污染精确核验。
