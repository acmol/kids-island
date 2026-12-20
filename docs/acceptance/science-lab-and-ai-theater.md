# 目标 #700 验收文档：启蒙岛「动手科普实验」与「AI 语音共创绘本剧场」

## 1. 验收基准与覆盖范围
1. **旧版彻底下线**：`age-4-5` 与 `island` 课程包中 `story_theater` 课程数为 0，`age-4-5` 中静态 `science_svg` 科普海报数为 0。
2. **新版内容完备**：
   - `age-4-5` 12 周 60 课包含 15 节 `science_lab`（覆盖 W1–W12 全部科普与习惯主题 + 造雨、浮沉、混色经典实验）与 7 节 `ai_theater`（覆盖 W3/W4/W6/W8/W9/W11/W12）；
   - `island` 体验包包含 3 节旗舰 `science_lab`（造雨/浮沉/混色）与 1 节 `ai_theater`（小熊月球大冒险）；
   - 所有 26 节新建关卡均含对齐 `#735` 权威总清单的规范多知识点 `meta` 字段（`category` / `knowledge_points`≥2 / `difficulty` / `age_range`），零悬空 ID。
3. **按需懒加载（1 Mbps 弱网友好）**：首页首屏加载 0 次 `/templates/science_lab.html`、0 次 `/templates/ai_theater.html`、0 次 `/courses/*/media/*` 请求，仅进入具体关卡时按需拉取模板。
4. **多端交互与 AI 联动**：
   - iPad 横屏（1024×768）与竖屏（768×1024）全屏无滚动条、无溢出、无控制台报错；
   - 造雨实验支持真实拖拽太阳升温→吹风→下雨→开花彩虹；浮沉池支持物品入水物理水波 + 橡皮泥捏空心小船浮起；
   - AI 剧场支持离线奇思妙想按钮 + `#699` 语音转写（`voice.transcript`）+ AI 导演 `stage.act(apply_story_beat)` + 舞台彩蛋点击；
   - 通关后 3 颗星准确写入 SQLite 档案且保留线上既有 `/data/kids.db` 数据。

## 2. 自动化测试入口
- 模板编译一致性：`python3 tools/build_templates.py --check`
- 后端全量测试：`python3 -m pytest backend/tests -v`（含 `backend/tests/test_goal700_science_and_ai_theater.py`）
- 前端 E2E 实测：`python3 -m pytest frontend_tests/test_goal700_science_and_ai_theater.py frontend_tests/test_stage3_templates.py frontend_tests/test_stage4_curriculum.py -v`
- 线上站非破坏性冒烟与截图验证：`https://kids-island.tonglu.ai/`
