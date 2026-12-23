# 验收标准：查字典小侦探与词语成语擂台（#801）

1. **构建与校验全绿**：`python3 tools/build_templates.py --check`、`python3 tools/check_knowledge_coverage.py`、`python3 tools/validate_master_syllabus.py --json` 全部通过；全站 675 关 100% 含合法 Meta，零破坏既有 655 关。
2. **四大互动机制与 G2–G5 分年级覆盖**：`idiom_vocab_arena` 模板与 Week 71–74（20 关 / 80 轮）完整覆盖音序查字典、部首查字典工坊、多音字变声剧场与词语成语擂台（近反义词天平 / 成语接龙 / 语境与褒贬辨析），与 `#796` 既有成语零重复。
3. **v35 `system_prompt` 长度工程债闭环**：`backend/app/tonglu.py` 与 `site.json` 三处 `system_prompt` 严格一致、纳入 `idiom_vocab_arena` 且均 `<= 4000` 字符，具备自动化单测守卫。
4. **单测、反向变异与安全验证**：全量后端 `pytest` 通过；具备真实代码级反向变异先红后绿输出与多项数据语义反向变异测试；验证原始 JSON 404、路径穿越 404、XSS 注入零执行。
5. **Playwright 双视口真实 E2E 与云端 CI**：在 1024×768（iPad 横屏）与 390×844（手机窄屏）跑通 4 模式完整通关、按需懒加载、过关回调/记星、语音静音门控、0 console error / 0 pageerror / 0 5xx、无错位溢出，产出脱敏截图；PR 全部 4 项云端 CI 全绿且 `mergeable_state=clean`。
