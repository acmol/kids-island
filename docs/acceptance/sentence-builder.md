# 目标 #800（G-P1-01）句型语法医院与词块造句火车验收文档

## 验收范围与检查项
1. **构建、Schema、语义校验与大纲一致性**
   - `python3 tools/build_templates.py --check` 通过；
   - `python3 tools/check_knowledge_coverage.py` 0 错误，全站 655 关（保留既有 635 关 + 新增 20 关句型语法关）100% 含合法 Meta，语文 `literacy` 覆盖提升至 37/42（88.1%），既有识字/拼音/数感/生活数学/古诗词/英语自然拼读 100% 零回退；
   - `python3 tools/validate_master_syllabus.py --json` 0 错误，未破坏 `knowledge_catalog.json` 与 `master_syllabus.json`。
2. **后端专项、反向变异与全量回归**
   - `pytest backend/tests/test_sentence_builder.py` 全部通过（含 6 组反向变异断言：破坏车厢目标句、标点拼合不一致、关联词跨槽缺失、病句删/换/调操作结果不一致、非法 Schema mode）；
   - 另行执行至少 1 项真实代码级反向变异验证（临时改坏校验判定使单测真实变红，留存原始 FAILED 输出，还原后全绿）；
   - `pytest backend/tests` 全量通过，零破坏既有 635 关与 `/data/kids.db`。
3. **无头 Chromium Playwright 双视口 E2E（1024×768 & 390×844）与安全验证**
   - 首页不预加载 `sentence_builder.html` 与 `weeks/sentence_builder.json`，进关按需懒加载；
   - 真实交互跑通全部 4 类玩法：`train_compose`（词块造句火车含干扰词纠偏与发车）、`punctuation_signal`（标点信号灯含错标点语气提示与全绿通关）、`track_switch`（把/被字句变轨与关联词铁轨桥含“虽然…所以…”跨家族混搭拦截）、`sentence_clinic`（病句小医院增/删/调/换四器械手术康复）；
   - 验证 `#713` 整局仅推 1 次 `notifyAgent=true`、`#714` SQLite 星星落库、`#707` 语音通话静音门控；
   - 验证 XSS 安全渲染（注入 `<img src=x onerror=...><script>...</script>` 仅纯文本展示、零脚本执行）、静态 JSON 直访 404 与路径穿越 404；
   - 0 console error / 0 pageerror / 0 HTTP 5xx / 双视口零溢出，产出多张高清脱敏截图。
