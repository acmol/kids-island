# 目标 #735 验收清单：统一多知识点 Meta、权威大纲字库与覆盖度统计

1. **权威大纲与合规素材文档**：
   - `docs/curriculum-standards.md` 覆盖教育部《3–6 岁指南》、2022 版语文/数学/科学课标、汉语拼音（23/24/16）、统编版一二年级《识字表》及合法合规开源素材清单（含许可证与按需接入方式，明确排除 AGPL-3.0）。
2. **结构化数据完整性**：
   - `backend/data/knowledge_catalog.json` 含 8 学科、7 学段、81 个知识点，每条含 `domain` 与 `skill_tag`（互通 #714）。
   - `backend/data/hanzi_curriculum.json` 含学前 64 字与统编一上/一下/二上/二下四册识字表（一二年级累计去重 1600 字）。
3. **全站 119 节内置关卡 100% Meta 覆盖与零悬空引用**：
   - `python tools/check_knowledge_coverage.py` 返回退出码 0，0 校验错误；
   - `pytest backend/tests/test_knowledge_meta.py` 通过，且变异验证（悬空 ID / 缺 meta）均能准确拦截变红。
4. **动态关卡、API、状态注入与弱网懒加载**：
   - `POST /api/courses/dynamic/lessons` 支持写入多知识点 `meta`，悬空 ID / 空数组返回 422，不传 `meta` 向后兼容；
   - `GET /api/agent/state` 透出精简 `current_lesson_meta` 且总响应 <8KB；
   - `GET /api/knowledge/coverage` 默认轻量（<40KB，不含 1600 全量缺字），`GET /api/knowledge/hanzi?stage=...` 支持按需分页；
   - Playwright E2E 验证首页 `boot()` 期间零请求 `/api/knowledge/*`，仅打开家长看板才请求覆盖度摘要，点击「看缺字」才懒加载对应学段缺字。
5. **线上发布与数据留存**：
   - 合入 `master` 后云端 CI 全绿，以 `full` 模式更新 `https://kids-island.tonglu.ai/`，保留 `/data/kids.db` 既有数据与 `#699` 权限并完成线上接口与页面实测。
