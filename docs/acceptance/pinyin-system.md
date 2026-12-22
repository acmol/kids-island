# 目标 #792 验收对照：启蒙岛完整汉语拼音学习体系与绘本互动游戏

| 验收项 | 对照标准 | 验证方式与证据 |
|---|---|---|
| 23 声母 + 24 韵母 + 16 整体认读 100% 覆盖 | `validate_pinyin_pack_coverage` 全指标 100%，`complete=True` | `pytest backend/tests/test_pinyin_system.py` |
| 四声调/轻声、标调规则与 `j q x y + ü` 省点规则 | 覆盖全部标调口诀（含 `i u` 并列标在后）及 `n/l + ü` 留点对照 | 自动化单测 + 源码反向变异验证 |
| #735 多知识点 Meta 守卫 | 全部 18 节拼音课具备合法结构化 `meta`，零悬空 ID，全站 `pinyin` 类别覆盖 6/6（100%） | `pytest backend/tests/test_knowledge_meta.py` |
| #737 1 Mbps 弱网懒加载与缓存命中 | 首屏 0 拼音目录/模板/全量 TTF 请求，回切命中内存缓存 | `pytest frontend_tests/test_lazy_loading_1mbps_e2e.py` + `test_pinyin_system_e2e.py` |
| Playwright 真实端到端全流程（iPad 横屏 + 窄屏） | 进入拼音分区 → 单韵母/声调过山车 → `j+ü→ju` 摘帽组装 → 易混辨析/整体认读通关回调，0 console error / 0 5xx / 清晰无乱码 | `pytest frontend_tests/test_pinyin_system_e2e.py` + 脱敏截图 |
| 安全验证 | 课程 JSON 直访 404、路径穿越 404、模板零外链/零内联事件、`sandbox="allow-scripts"` | `backend/tests/test_pinyin_system.py` + `test_lazy_loading_and_cache.py` |
