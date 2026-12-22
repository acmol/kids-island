# 目标 #796（G-P0-04）古诗词花园与成语寓言互动剧场验收文档

## 验收范围与检查项
1. **构建、Schema 与全站一致性**
   - `python3 tools/build_templates.py --check` 通过；
   - `python3 tools/check_knowledge_coverage.py` 0 错误，全站 635 关（含 #797 英语 24 关与 #796 古诗词/成语/小古文 20 关）100% 含合法 Meta，6 大语文古诗/成语/小古文 KP 全部 ≥ 3 关覆盖，英语自然拼读 13/22 覆盖零回退；
   - `python3 tools/validate_master_syllabus.py --json` 0 错误，未改动 `knowledge_catalog.json` 与 `master_syllabus.json`。
2. **后端专项与全量回归**
   - `pytest backend/tests/test_poetry_garden.py` 全部通过（含 5 组反向变异断言）；
   - `pytest backend/tests` 全量通过，零破坏既有 591 关与 `/data/kids.db`。
3. **无头 Chromium Playwright 双视口 E2E（1024×768 & 390×844）**
   - 首页不预加载 `poetry_garden.html` 与 `weeks/poetry_garden.json`，点关按需懒加载；
   - 真实交互跑通 `poem_canvas`（寻意象 + 拼句 + 飞花令）、`idiom_theater`（分镜寓言 + 古今词义配对）、`bamboo_scroll`（竹简断句 + 文言词义连线 + 通译思辨）全流程通关；
   - 验证 `#713` 整局仅推 1 次 `notifyAgent=true`、`#714` SQLite 星星落库、`#707` 语音通话静音门控；
   - 验证 XSS 安全渲染（含 `<img src=x onerror=...>` 载荷时纯文本安全展示、不执行脚本）；
   - 0 console error / 0 pageerror / 0 HTTP 5xx / 双视口零溢出，并输出多张高清脱敏截图。
