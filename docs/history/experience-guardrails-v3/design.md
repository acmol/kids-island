# 启蒙岛双视口与窄屏满载/深嵌套体验防线三期设计（目标 #1036）

## 1. 任务背景与范围约束
- **触发背景**：平台 `master_check_plan` 报 `repeated_fault_alerts`（域 `topic:block_maze/修复启蒙`），在一期 `#924`（E1~E6）与二期 `#979/#980`（E7~E10）防线落地后，`block_maze` 模板仍在 14 天内连续发生 2 次窄屏显示缺陷：`#930`（手机左右转积木无文字仅显色块）与 `#1034`（窄屏 `352×626` 下两层重复嵌套后 `#program`、`#badge-text`、`#hint` 截断）。
- **并发防冲突铁律**：并行任务 `#1034`（Task `#3048`）正在修复 `block_maze` 模板源码、`#1035`（Task `#3049`）正在修复魔法改题提示与保分引导。本任务**零修改业务展示/模板/提示词/结算源码**，仅增补独立静态守卫、棘轮基线、独立 E2E 测试、后端契约单测、CI 接线与复盘文档。

## 2. 架构设计（双层防线 + 棘轮基线）
### 2.1 第一层：三期静态防复发守卫（`tools/check_experience_quality_v3_guardrails.py`）
- 扫描对象：全仓 26 个模板源码文件（23 个 `templates_src/*.src.html` + `templates_src/kit.css` + 2 个独立未编译模板 `templates/sample_tap.html`、`templates/stage_count.html`）。
- 4 条规则（`E11~E14`）：
  1. `E11_NARROW_INTERACTIVE_HEIGHT_TRAP`：精确解析 `<style>` 顶层与嵌套 `@media` 规则，阻断核心交互/编程/阅读容器过紧 `max-height`（固定 `<160px` / `<28vh` / `clamp` 下限 `<140px` 或中值 `<30vh`）以及 `overflow:hidden` 不可滚静默纵裁；
  2. `E12_TEXT_SILENT_TRUNCATION_STATIC`：阻断标题/徽章/提示条设置 `overflow:hidden` + `white-space:nowrap`/`text-overflow:ellipsis`；
  3. `E13_BUTTON_VISIBLE_LABEL_AND_FONT_SAFETY`：阻断 `@media` 手机端隐藏语义文字/按钮标签、阻断裸罕见 Unicode 符号作为唯一按钮文案，并锁死 `block_maze` `BLK_ICON_SVG` + `.blk-lbl` 防回退契约；
  4. `E14_V3_GUARDRAIL_SELF_INTEGRITY`（零债务）：强校验必检文件存在性、三期 E2E 双窄屏视口与深嵌套场景覆盖、以及 `.github/workflows/backend-tests.yml` CI 接线。
- 棘轮机制（`tools/experience_quality_v3_baseline.json`）：默认模式锁定当前 20 条存量（9 条归属 `#1034`、11 条归属跨模板后续治理 `backlog:narrow-v3`），允许减少/归零（自动标记 `RETIRED DEBT`），严禁任何新增或计数扩张；支持 `--strict-no-debt` 锁死零债务。

### 2.2 第二层：窄屏极限交互态 Playwright E2E（`frontend_tests/test_goal1036_narrow_viewport_dense_guardrails_e2e.py`）
- 严格遵循 `#1018` V25 等待治理：0 处 `wait_for_timeout` / `time.sleep`，全量采用确定性 `wait_for_function` / `wait_for_selector`。
- 双窄屏视口：`352×626`（真实 App WebView 窄矮屏）+ `390×844`（标准手机）。
- 覆盖内容：① `maze-g3-cond-01` 两层重复嵌套 + 多块积木实时几何与按钮可读性校验（含棘轮上限防恶化）；② 跨学科 10 类高密度代表模板 `352×626` 矩阵（含 `hanzi_grade` 8 字口袋）；③ 真实浏览器 4 类在线 DOM 反向变异击杀 + XSS 纯文本安全边界校验。

### 2.3 CI 集成
- `.github/workflows/backend-tests.yml` 新增必填步骤 `python tools/check_experience_quality_v3_guardrails.py`；
- `frontend_tests/test_goal1036_narrow_viewport_dense_guardrails_e2e.py` 自动由 `tools/e2e_shards.py` 动态纳入 4 分片 `frontend-tests` CI。
