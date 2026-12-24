# 启蒙岛分级英语互动绘本馆验收清单（目标 #844）

- [x] `templates_src/english_reader.src.html` → `templates/english_reader.html` 满足 `python3 tools/build_templates.py --check` 零差异；
- [x] `templates/schemas/english_reader.json` 与 `templates/schemas/examples/english_reader.json` 合法，确定性校验器集成至 `generator/validator.py`；
- [x] `courses/island/weeks/english_reader.json` 包含 25 篇 100% 原创分级绘本（G1–G5 各 5 篇，覆盖 RAZ D–U 与虚构/非虚构），`english` 学科知识图谱覆盖 22/22（100%）；
- [x] `tonglu.py` 与 `site.json` 三处 `system_prompt` 严格一致且 `len <= 4000`；
- [x] 全量后端 `pytest`、专项测试与真实代码级反向变异验证（先红后绿）通过；
- [x] 无头 Chromium 双视口（1024×768 & 390×844）Playwright E2E 全通（翻页/点读高亮/低高段词卡/3 类情景任务/`#713`/`#714`/`#821`/`#837` 音频仲裁兼容/懒加载/XSS 安全防御），0 console error / 0 pageerror / 0 5xx / 零溢出；
- [x] 站点发布包防丢权守卫 `build_site_zip.py` + `verify_site_release.py` 通过。
