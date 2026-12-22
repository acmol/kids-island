# 目标 #791 验收对照：启蒙岛全量分年级识字大纲（幼儿园至小学五年级）

| 验收项 | 对应要求 | 验证手段与用例 | 预期结果 |
|---|---|---|---|
| 1. 全量分年级字库与统计表 | 覆盖幼儿园（小中班+大班幼小衔接）至小学五年级上下册共 12 学段，去重 2500+～2800+（实装 **3000 去重字**、412 关、6–10 字/关） | `tools/build_hanzi_grade_bank.py --check` + `backend/tests/test_hanzi_grade_bank.py::test_full_k_to_g5_bank_integrity_and_meta_guard` | 0 重复、0 缺拼音/部首/结构/组词/例句/口诀/形近字、136 多音字标注、100% 通过 `#735` Meta 守卫 |
| 2. 首屏按需懒加载红线（#737） | 3000 字严禁首屏全量拉取，按年级/单元分片懒加载 | `backend/tests/test_hanzi_grade_bank.py::test_hanzi_lazy_load_api_etag_and_security` + `frontend_tests/test_lazy_loading_1mbps_e2e.py` + `frontend_tests/test_hanzi_grades_e2e.py` | 首屏 1 Mbps 总传输 < 160 KB、0 请求 `/api/hanzi/*`、`/api/hanzi/index` gzip ~1.1 KB、切换年级仅拉对应单年级、ETag 304 生效 |
| 3. 分年级选课与递进互动玩法 | 幼儿园~五年级清晰切换，低年级象形/听音/跟读 + 中高年级形近字/多音字/组词填空/语境选字 + 通关通知 & 星星激励 | `frontend_tests/test_hanzi_grades_e2e.py`（iPad 1024×768 + 窄屏 390×844） | 依次完成幼儿园、一年级、三年级、五年级闯关，低年级双层盲听零泄题通过，中高年级四类进阶题型通过，`gameFinish` 与 `known_hanzi`/星星真实落库，0 console/pageerror/5xx |
| 4. 反向变异验证 | 改坏字库缺拼音或破坏首屏懒加载约束时守卫真实变红 | 临时注入变异运行 pytest，保留原始 FAILED 与还原后 PASS 输出 | 变异必红、还原全绿 |
| 5. 安全验证 | 路径穿越、XSS 反射、跨账号 profile 越权探测 | `test_hanzi_lazy_load_api_etag_and_security` | 非法路径 404/422、无 `<script>` 反射、跨账号进度 0 泄漏 |
| 6. 兼容既有全站回归与 CI | 零破坏既有课程包、`/data/kids.db` 与全部前后端 CI | `python3 tools/build_templates.py --check` + `pytest backend/tests` + `pytest frontend_tests` + GitHub Actions CI | 全部全绿、`mergeable_state=clean` |
