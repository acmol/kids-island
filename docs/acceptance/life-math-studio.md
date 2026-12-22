# 目标 #794 验收文档：启蒙岛生活数学实战工坊（`life_math_studio`）

## 1. 验收基准与覆盖范围
1. **模板与 Schema 一致性**：
   - `templates_src/life_math_studio.src.html` 与编译产物 `templates/life_math_studio.html` 通过 `python3 tools/build_templates.py --check`；
   - `templates/schemas/life_math_studio.json` 与 4 模式示例 `templates/schemas/examples/life_math_studio.json` 通过 JSON Schema Draft 2020-12 校验；
   - `generator/validator.py` 完整注册 `life_math_studio` 并在反向变异测试中拦截非法时间/无法找零/断尺越界/错误物理结论/非法 Schema。
2. **四大生活数学动手模式与 K大班–G2 递进关卡包**：
   - `courses/island/weeks/life_math.json` 包含 4 周 12 节递进关卡（Week 41–44，每主题 L1/L2/L3），静态直访返回 404；
   - `python3 tools/check_knowledge_coverage.py` 零校验错误，4 个既有数学空白 KP（`math.shapes_3d`、`math.clock_time`、`math.money_rmb`、`math.length_measurement`）全部覆盖 ≥3 关，数学学科覆盖率达 **26/26（100.0%）**；
   - 零修改 `knowledge_catalog.json` 与语文/拼音模块，零破坏既有 135 节关卡与 `/data/kids.db`。
3. **Playwright 真实浏览器双视口 E2E 与规范遵从**：
   - 首页首屏懒加载守卫：0 次预加载 `/templates/life_math_studio.html`（`#737`）；
   - iPad 横屏（1024×768）与手机窄屏（390×844）零溢出、0 console error、0 pageerror、0 HTTP 5xx；
   - 全部 4 种模式真实操作通关（斜坡滚动/实物配对、拨钟表拖拽与步进、卡通代币凑钱与找零、直尺拖拽对齐 0 刻度与断尺跳格），验证 `#713` 唯一通关通知、`#714` SQLite 记星持久化与 `#707` `voice.tts_mute` 静音门控；
   - 安全合规：零外链 HTTP/HTTPS、零 `<script src>`、零内联事件、零真实人民币扫描图（全自绘矢量 SVG 启蒙代币）。

## 2. 自动化测试入口
- 模板编译一致性：`python3 tools/build_templates.py --check`
- 全站 Meta 与知识点覆盖度：`python3 tools/check_knowledge_coverage.py`
- 后端专项与全量测试：`python3 -m pytest backend/tests/test_life_math_studio.py -v`、`python3 -m pytest backend/tests -v`
- 前端 Playwright 双视口 E2E：`KIDS_SHOTS_DIR=artifacts/goal794 python3 -m pytest frontend_tests/test_life_math_studio_e2e.py -v`
