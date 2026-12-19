# 阶段 4 设计记录：教学大纲驱动的课程包生成管道与 4～5 岁 12 周首期课程包（目标 #622）

## 1. 设计目标与解耦原则

实现“**改教学大纲即可重新生成全套题目和课程包，无需改框架代码**”的生产管道：
- **单一事实源**：`curriculum/age-4-5.yaml` 严格映射 `docs/curriculum-4-5.md`（12 周、L1～L3 三阶、4 大领域、64 个高频汉字、7 天周循环与家长 1 分钟生活延伸）。
- **确定性编译器**：`generator/build_course.py` 支持全量与按周增量编译（`--weeks 3` / `--weeks 1,5-7`）、自动生成象形字演变 SVG 与 12 周科普/习惯绘本 SVG、执行全量校验后原子写盘。
- **零侵入向后兼容**：完整保留 `courses/island/` 既有体验课、#686 算术 28 关（`weeks/arithmetic.json`）与 #687 编程 24 关（`weeks/block_maze.json`）；前端默认仍打开 `island`，在选课抽屉内以零主舞台占用方式提供多课程包切换与周次/领域筛选。

## 2. 模块划分

| 模块 | 职责 |
|---|---|
| `curriculum/age-4-5.yaml` | 4～5 岁 12 周结构化教学大纲（含 64 汉字字典、7 天周循环、短视频清单与 12 周单元声明） |
| `generator/build_course.py` | 大纲编译 CLI 与核心管线，支持全量/按周增量重生成、`--validate-only`、`--with-tts` |
| `generator/svg_factory.py` | 64 个高频汉字象形演变 SVG + 12 周科普/习惯绘本图卡 SVG + 象形字总览图卡（纯白名单矢量、零脚本零外链） |
| `generator/validator.py` | 严格校验：Draft 2020-12 JSON Schema + `tools/block_maze_solver.py` 可解性与 `par_blocks` + 算术/故事/分类语义 + `Pack` 模型 + 资产路径与防穿越 + 64 汉字覆盖 |
| `generator/tts_volc.py` | 火山引擎 OpenSpeech HTTP TTS v1 预生成客户端：环境变量读凭证、SHA-256 哈希增量缓存、token 脱敏、默认离线零付费 |
| `courses/age-4-5/` | 首期落仓 4～5 岁 12 周完整课程包（12 周、63 课、64 汉字、13 张 SVG 图卡、1 个 CC0 科普短片） |
| `backend/app/courses.py` | `catalog()` 向后兼容透传 `stage`/`summary`/`hanzi`/`parent_tips`/`weekly_rhythm`/`video_manifest` 扩展元数据 |
| `frontend/index.html`, `app.js`, `styles.css` | 选课抽屉内动态课程包切换条、领域筛选、周次筛选、阶段徽章、每周新字条与折叠式「每日亲子 1 分钟延伸卡」 |

## 3. 关键设计决策记录

1. **默认课程包保持 `island`**：防止破坏既有 E2E 与用户已有算术/编程闯关入口；通过选课抽屉顶部动态切换条一键进入 `age-4-5` 或任意热加载新包，同时支持 URL 参数 `?pack=<pack_id>` 直达。
2. **火山 TTS 零未授权付费策略**：构建默认不触发网络请求；`--with-tts` 仅在环境变量配置了 `VOLC_TTS_APPID` 与 `VOLC_TTS_TOKEN` 时调用，支持 `--tts-fallback=skip|error` 与内容哈希缓存去重，绝不硬编码或打印任何密钥。
3. **无常驻主舞台横幅**：遵循 `100dvh` 绘本游戏视口红线，课程包切换与筛选全部收纳在选课抽屉浮层内。
