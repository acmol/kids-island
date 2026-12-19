# 阶段 4 验收基准：教学大纲驱动课程包生成管道与 4～5 岁 12 周课程包（目标 #622）

## 1. 核心验收条目

1. **教学大纲完备性**：`curriculum/age-4-5.yaml` 严格映射 `docs/curriculum-4-5.md` 的 12 周、L1～L3 三阶、4 大领域（30/25/25/20）、64 个高频汉字（24+24+16）与 7 天周循环（含周日无屏幕日）。
2. **编译器与全量/增量重生成**：`python -m generator.build_course --curriculum curriculum/age-4-5.yaml --output-dir courses` 全量通过全部 6 类模板 JSON Schema、迷宫求解器、算术/语义与资产完整性校验；`--weeks N` 增量重生成仅更新指定周且保留其他周。
3. **改大纲无需改框架闭环**：修改大纲某周主题与汉字后重跑编译器，不修改任何前后端代码即可通过校验、被后端热加载并在前端主舞台正常渲染游玩。
4. **童趣 TTS 预生成安全机制**：`--with-tts` 读取环境变量、支持哈希缓存去重与无凭证安全降级；默认离线零费用；代码中无硬编码密钥，日志/异常零 token 泄露。
5. **前端选课目录与向后兼容**：iPad 横屏（1024×768）与竖屏（768×1024）下支持切换 `age-4-5`、按周次/领域筛选、查看亲子 1 分钟延伸卡并流畅通关记分落库（星星 + `known_hanzi`），同时原有 `island` 体验课、算术 28 关与编程 24 关全部完好。
6. **线上永久站实测**：PR 合入 `master` 且镜像构建绿后发布更新至 `https://kids-island.tonglu.ai/`，保持私有门禁（匿名 302）与 `/data/kids.db` 持久化，在线上站完成横竖屏 E2E 实测并附脱敏截图。

## 2. 自动化测试命令

```bash
# 后端与生成器全量单测（含改大纲重生成、TTS Mock、安全边界与 6 项变异测试）
python -m pytest backend/tests -v

# 模板源码一致性检查
python tools/build_templates.py --check

# 本地 Playwright 全量 E2E（含既有阶段2/3、算术28关、编程24关与阶段4 12周课程包）
KIDS_SHOTS_DIR=artifacts/frontend python -m pytest frontend_tests -v

# 线上永久站非破坏性 E2E 实测
KIDS_E2E_BASE_URL=https://kids-island.tonglu.ai KIDS_E2E_LOGIN_FILE=/tmp/live-login.json \
  KIDS_E2E_LOGIN_ORIGIN=https://tonglu.ai KIDS_E2E_TIMEOUT_SCALE=5 \
  KIDS_SHOTS_DIR=artifacts/live-stage4 python -m pytest frontend_tests/test_stage4_live.py -v
```
