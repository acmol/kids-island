# 验收文档：AI 原生游戏 5 ——《AI 脑洞急转弯擂台》（`ai_brain_teaser` · 目标 #1078）

## 1. 目标定位与用户原话对齐
- 围绕 5 岁不识字幼儿及 6–10 岁进阶学段，新增全语音优先、深度结合 AI 语义接梗的《AI 脑洞急转弯擂台》（`ai_brain_teaser`）。
- 全程以「用户完全不识字」作为第一准则：进关、切题、撕开 3 枚灵感锦囊、展开并点读 3 张无 AI 降级备选脑洞卡、3D 翻牌揭晓搞笑反转答案与笑点解析、切换「换我考波波！」反转模式、通关颁奖，全部通过 `Kit.speak`（托管时经 `stage.demo_speak` 走父窗口 `AudioArbiter` 与实时 AI 语音防重叠仲裁）清晰发声，并配大号「再听一遍」喇叭与点哪读哪交互。

## 2. 核心设计要点
1. **模板与题库解耦**：
   - 模板源码 `templates_src/ai_brain_teaser.src.html` -> `python3 tools/build_templates.py` -> `templates/ai_brain_teaser.html`；
   - JSON Schema：`templates/schemas/ai_brain_teaser.json` + 示例 `templates/schemas/examples/ai_brain_teaser.json`；
   - 课程包模块：`courses/island/weeks/ai_brain_teaser.json`（`week: 121`），首发 4 关 22 题：
     - `bt-k45-animals`《动物王国奇思妙想》（4–6 岁，L1，6 题）
     - `bt-g12-hanzi`《汉字谐音笑翻天》（6–8 岁，L2，6 题）
     - `bt-g23-campus`《校园生活大反转》（6–9 岁，L2，5 题）
     - `bt-g34-math`《小小福尔摩斯·数理脑洞王》（8–10 岁，L3，5 题）
2. **初始 DOM 零剧透 & 完整 `stage_context`**：
   - 未翻牌前 DOM 绝不渲染参考反转答案、解析与未拆锦囊文本；未点击「选脑洞卡」前不渲染备选卡，备选卡 `is_answer` 仅存在内存闭包不写入 DOM 属性；
   - 通过包装 `Kit.emit` 向 `stage.actions_sync` / `stage.interact_result` 注入完整 `stage_context`（谜面、参考反转答案、可接受语义要点、3 级渐进提示、已揭锦囊数、模式、连胜、火花数），不修改共享 `kit.js` 实现并行零冲突。
3. **`stage.act` 双向联动**：
   - 支持 `reveal_hint`、`npc_react`、`judge_answer`（`exact`/`creative`/`close`/`miss`）、`flip_answer`、`next_riddle`、`switch_mode`、`complete_round`、`read_aloud`、`show_hint`、`ai_comment`、`celebrate`、`reset`。
   - 已同步更新 `site.json`、`backend/app/tonglu.py`、`director.py`、`main.py`、`daily_quest.py`、`learning_prefs.py`、`generator/validator.py`。

## 3. 自动化与实测验收标准
- `tools/build_templates.py --check`、`tools/build_frontend.py --check` 全绿；
- 全部 11 项静态护栏（E1~E17、P1~P3、V1~V30）零阻塞；
- `pytest backend/tests/test_goal1078_ai_brain_teaser.py` 及全量后端单测全绿；
- `pytest frontend_tests/test_goal1078_ai_brain_teaser_e2e.py` 全绿（覆盖 4 关切换、全语音、零剧透、无 AI 通关、`stage.act` 闭环、4 视口零溢出且核心按钮 ≥44px）；
- 云端 CI 全绿后 squash 合入 `master` 并发布上线 `https://kids-island.tonglu.ai/`，完成正式站多视口实拍、`stage.act` 与语音读题实证、`verify_site_release.py` 与 `/data/kids.db` 17 表前后 `exact_match` 校验。
