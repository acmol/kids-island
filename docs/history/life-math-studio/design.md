# 目标 #794 设计文档：启蒙岛生活数学实战工坊（`life_math_studio`）

> 关联目标：`#794`（源自 `#790` K–G5 综合教学大纲路线图 `G-P0-02`）

## 1. 背景与目标
对照 `data/curriculum/master_syllabus.json` 与 `docs/curriculum/k-to-g5-master-syllabus.md`，既有 `backend/data/knowledge_catalog.json`（81 个权威知识点）中，幼儿园大班至小学二年级（K大班–G2）生活数学存在 4 大未覆盖核心空白：
- `math.shapes_3d`（立体图形辨认：球体/正方体/长方体/圆柱）
- `math.clock_time`（认识钟表与时间：整点/半点/5分刻度/经过时间）
- `math.money_rmb`（认识人民币与简单购物换算找零）
- `math.length_measurement`（长度单位与直尺测量：厘米/米、0刻度对齐与断尺进阶）

本设计新建绘本级通用交互模板 `life_math_studio` 与 12 节 K大班–G2 分阶关卡，在零冲突、零破坏既有 135 节关卡与 `/data/kids.db` 的前提下，将数学学科权威知识点覆盖率从 21/26（80.8%）提升至 **26/26（100.0%）**。

## 2. 核心设计决策

1. **四合一通用模板架构（`templates_src/life_math_studio.src.html` → `templates/life_math_studio.html`）**
   - 复用共享 `kit.css` / `kit.js`（`Kit.chrome` / `Kit.Run` / `Kit.bridge` / `Kit.VoiceCall` / `Kit.reportState`），通过 `tools/build_templates.py` 内联编译为单文件离线模板（零外链 CDN、零内联事件、零真钞扫描图）。
   - 四大动手模式均提供真实物理/具象操作而非纯选择题：
     - `shapes_3d`：斜坡滚动与堆叠实验台（`lab_roll_stack`）+ 生活实物立体配对（`real_match`）+ 积木城堡分类计数（`castle_count`）；
     - `clock`：支持 Pointer Events 直接拖拽时针/分针与步进微调的绘本大钟面（`set_time` / `elapsed_time` / `read_clock`），实时联动数字时钟与日常作息插画；
     - `money`：100% 自绘矢量卡通启蒙代币（1角/5角/1元/5元/10元/20元/50元），整数“角”记账零浮点误差，支持凑钱付款（`pay_exact`）、收银找零（`make_change`）与元角动态天平（`exchange`）；
     - `ruler`：木工测量台 + 可拖拽磁性吸附 0 刻度的厘米直尺（`measure_cm` align_zero=true）、断尺非 0 刻度跳格数大格（`measure_cm` align_zero=false）与米/厘米估测换算（`unit_convert`）。
2. **严格 JSON Schema 与数学语义守卫**
   - `templates/schemas/life_math_studio.json` 使用 JSON Schema Draft 2020-12（`additionalProperties: false` + 按 `mode` 条件校验 `rounds`）；
   - `generator/validator.py` 注册 `life_math_studio` 并增加数学语义校验：立体图形物理结论校验、钟表经过时间模 720 分钟验算、人民币凑钱/找零/换算 DP 可构造性校验（≤18 枚代币）、断尺区间越界校验与选项覆盖校验。
3. **并行零冲突模块化课程包（`courses/island/weeks/life_math.json`）**
   - 利用 `CourseStore._merge_week_modules()` 机制将新增 4 周（Week 41–44，共 12 节，每主题 L1→L2→L3）放入独立文件，不改动 `knowledge_catalog.json`、`courses/age-4-5/course-pack.json`、`courses/island/course-pack.json` 及 `#791`/`#792` 识字拼音文件。
   - 静态路由自动屏蔽 `/courses/island/weeks/life_math.json`（404），首屏按需懒加载 `#737` 零退化。
4. **全平台协议对接**
   - `#735`：12 节新关 100% 携带规范多知识点 `meta`（每关 ≥2 个既有 KP）；
   - `#713`：中间回合仅发静默 `kids-island:game_progress` 与 `<8KB` `stage.state`，整局通关经 `Kit.Run.finish()` 触发唯一一次 `lesson.result` → `notifyAgent=true`；
   - `#714`：标准记分落库星星；
   - `#707`：完整接入 `Kit.VoiceCall`（`voice.tts_mute` 静音门控与通话防叠音）。
