# 启蒙岛分级英语互动绘本馆设计文档（目标 #844 / #790 G-P1-05）

## 1. 目标与边界
- 对标 RAZ D–U（蓝思 180L–930L）与《义务教育英语课程标准（2022年版）》预备级/一级/二级，补齐小学 1–5 年级（`grade1`–`grade5`）原创英语互动分级阅读体系。
- 100% 原创英文短篇绘本与自绘矢量 SVG 插画，零版权搬运 RAZ 原文或扫描图。
- 严格兼容 `#735` 多知识点 Meta、`#737` 单关按需懒加载、`#713` 通关通知助手、`#714` 记星激励与 `#812`/`#821`/`#837` 最新单一音频仲裁规范。

## 2. 架构与核心模块
1. **绘本互动模板（`templates_src/english_reader.src.html` → `templates/english_reader.html`）**：
   - 蓝思/课标/RAZ 分级视觉徽章与题材标签（`原创故事` / `非虚构科普`）；
   - 14 套自包含矢量 SVG 场景插画与 8 种情景互动动效（填对词句拼图实时激活插画变化）；
   - 分级逐句点读与逐词同步高亮，点击核心词弹出分级词卡（G1–G2 图词对应 / G3–G5 英英微释义+词性）并支持收藏至个人单词本；
   - 3 类情景互动微任务：`scene_fill`（点选/拖拽词句拼图点亮画面）、`story_match` / `story_order`（听读找图或剧情卡片排序）、`speak_echo`（开口跟读联动 `voiceRouter` + 静默点选兜底）。
2. **确定性校验器（`backend/app/english_reader_rules.py` + `generator/validator.py` + `templates/schemas/english_reader.json`）**：
   - 校验 G1–G5 分级码与 RAZ/Lexile/词汇层级映射、页与句结构、核心词词形对齐、3 类任务完备性与答案唯一性、以及危险脚本片段拦截。
3. **25 关原创分级绘本包（`courses/island/weeks/english_reader.json` + `tools/build_english_reader_pack.py`）**：
   - 横跨 weeks 92–96（G1–G5 各 5 关，共 25 关，12 篇虚构 + 13 篇非虚构），覆盖全部 15 个小学英语知识图谱 KP，使全站 `english` 学科覆盖率由 59.1%（13/22）提升至 **100.0%（22/22）**。
4. **导航、音频协同与提示词**：
   - `courses/island/course-pack.json` 增补 `english` 域；`director.py` 与 `main.py` 接入绘本馆导航别名（置于通用「绘本/英语」之前，不破坏 `english_phonics_lab` 与 `ai_theater`）；
   - `frontend/app.js` 为 `english_reader` 的 `speak_echo` 阶段接入 `voiceRouter` 协同；
   - `tonglu.py` 与 `site.json` 三处 `system_prompt` 保持严格一致且远低于 4000 字符上限。

## 3. 决策记录
- **关卡包落点**：采用 `courses/island/weeks/english_reader.json` 模块化独立周文件（weeks 92–96）并在 `courses/island/course-pack.json` 增补 `english` 域，既满足主体验课直达，又延续 `#737` 首页零 args 泄露与原始 JSON 404 隔离。
- **双段词汇卡片分层**：低段（G1–G2）突出矢量图词直观联想，高段（G3–G5）切换英英微释义 + 词性标注以培养英文思维，校验器强制约束分级与卡片层级一致。
