# 阶段 3 设计说明与决策记录（目标 #648）

## 范围
首批 6 个**通用、独立自包含**的 HTML 交互模板 + 严格 JSON Schema + 多主题样例。模板只定义玩法与参数结构，不写死年龄段或题目；换大纲只换 `args`。

| 模板 | 玩法 | 关键 `stage.act` |
|---|---|---|
| `count_bond` | 点数逐个亮起报数；分堆凑数（数的组成） | `highlight_steps`（波波逐个高亮带数） |
| `pattern_strip` | 排队找规律补全（ABAB/AABB/ABC/自定义序列、分组高亮提示） | `hint_group` |
| `flash_card` | SVG 图文演变卡 + 听音多选辨认 | `play_evolution` |
| `story_theater` | 关键词点亮、分支选择、复述 | — |
| `block_maze` | 积木编程走迷宫（顺序/方向） | — |
| `classify_lab` | 教学 → 考试 → 纠错：真实在线 softmax 学习的“小 AI” | — |

## 目录
- `templates_src/`：`kit.css`、`kit.js`（共用：StageBridge 对接、Run 记分、音效、抖动/引导、SVG 清洗）+ 每模板 `*.src.html`。
- `tools/build_templates.py`：把 kit 内联进源码，生成 `templates/<id>.html`（零外部依赖）；`--check` 校验产物与源码一致（CI 执行）。
- `templates/schemas/<id>.json`（draft 2020-12，`additionalProperties:false`）与 `schemas/examples/<id>.json`（每模板 2 组不同主题）。
- `courses/island` 新增 week 2「通用模板试玩周」6 门课，作为主舞台内玩通入口。

## 契约（对齐 architecture.md §5）
`StageBridge`：接收 `stage.init(args)`、`stage.act`；上报 `stage.ready/wrong/lesson.result`。结果字段：`score/stars/wrong_count/wrong_details`，各模板另有扩展（如 `learned_chars`）。

## 决策记录
1. **源码+内联构建**（否决：运行时 `<script src>` 共享 kit）：产物须独立自包含，沙箱 iframe 与离线 PWA 都不依赖额外请求；代价是产物入库，用 `--check` 防漂移。
2. **答错只轻晃 + 分步引导，不弹窗、不扣情绪**：符合 4～5 岁红线（§1）。
3. **统一记分在 `Kit.Run`**：score=100−12×错−4×提示，下限 40；服务端 ≥90 且 0 错为 3 星。各模板不自行算分。
4. **默认示例只是兜底**：未收到 `stage.init` 时用一组中性示例，Schema 不含年龄/题目枚举。
5. **classify_lab 用真实轻量 softmax**（否决：预置脚本假装学习）：纠错真的更新权重，可视化脑图条随之变化，测试断言权重 W 变化。
6. **SVG 清洗**：flash_card 的演变 SVG 经白名单清洗（去 script/事件属性/外链）后再插入。
7. **课程包 week 2 作为主舞台入口**：后端 lesson-result 要求课程在包内，所以必须经课程卡进入而非直推。
8. Schema 中 count_bond 分堆 `given` 上限写 19，实际由代码按 total 限制。

## 回滚
删除 `templates_src/ tools/ templates/{6}.html templates/schemas/` 与 week 2 课程，并还原 `test_stage2_e2e.py` 的课卡数 7、`test_courses.py` 的模板清单。
