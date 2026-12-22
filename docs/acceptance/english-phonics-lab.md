# 目标 #797 验收文档：启蒙岛自然拼读魔法岛（`english_phonics_lab` / `G-P0-05`）

## 验收范围与核对项
1. **构建与契约门禁**：
   - `python3 tools/build_templates.py --check` 通过，`templates/english_phonics_lab.html` 与 `templates_src/english_phonics_lab.src.html` 100% 一致；
   - `templates/schemas/english_phonics_lab.json` 通过 Draft202012 Schema 校验，四模式示例与全部 24 关均通过 `generator/validator.py` 严格语义规则校验；
   - `python3 tools/check_knowledge_coverage.py` 零错误，英语学科覆盖率从 `0/22 (0.0%)` 提升至 `13/22 (59.1%)`（K小班–G2 全部 13 个英语知识点 100% 覆盖），既有 591 关保持不变（总计 615 关）；
   - `python3 tools/validate_master_syllabus.py --json` 通过且零报错。
2. **后端专项单测、全量 pytest 与反向变异**：
   - `backend/tests/test_english_phonics.py` 覆盖模板注册、Schema、24 关语义校验、26 字母/5 短元音/Magic-e/二合字母/高频词覆盖审计、`/api/knowledge/phonics` 接口、安全探针（路径穿越 / JSON 直访 404 / XSS 字符安全）及真实反向变异测试；
   - 真实反向变异：破坏 CVC 拼写规则或 Magic-e 变身规则或盲听泄题，验证 `validate_course_pack` / 单测真实 FAIL，还原后全量 PASS。
3. **无头浏览器 Playwright 双视口 E2E 实测与高清截图**：
   - CDP 1 Mbps 弱网实测：首屏零加载 `/api/courses/english`、`/templates/english_phonics_lab.html` 与全量 TTF；
   - iPad 横屏（1024×768）真实跑通：选课切换至「自然拼读魔法岛」分区 → 字母音盲听零泄题通关 → CVC 拼读小火车组装通关 → Magic-e 魔法棒变身动画与长短音听辨通关 → 二合字母工坊通关 → Sight Words 气泡与语境拼句通关及 `game_finished` / 星星入库回调；
   - 手机窄屏（390×844）实测：CVC 小火车与 Magic-e 变身无溢出、无错位；
   - `#707/#722` 语音通话防回声协调实测：非语音模式不抢占上行、进入 Sight Words 正确挂接、示范发音携带 `en-US` 语言且触发上行暂避、离关自动恢复；
   - 0 console error / 0 pageerror / 0 5xx。
4. **PR 门禁与未验证项说明**：
   - 独立 PR 云端全部 CI（`pytest`/`build`/`e2e`）全绿且 `mergeable_state=clean`，未通过平台独立验收前不自行合并；
   - 物理真机/真实麦克风与扬声器声学效果标注在未验证项中供上线后复核。
