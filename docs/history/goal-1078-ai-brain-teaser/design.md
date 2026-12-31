# 设计文档：AI 原生游戏 5 ——《AI 脑洞急转弯擂台》（`ai_brain_teaser` · 目标 #1078）

## 1. 目标与核心铁律对齐
- **用户原话（最高权威）**：新增脑筋急转弯题目；强调幼儿游戏特别是 5 岁启蒙阶段必须全语音，没有语音小孩玩不了。
- **架构原则**：
  1. **模板 × 题库彻底解耦**：`templates_src/ai_brain_teaser.src.html` 编译输出自包含 `templates/ai_brain_teaser.html`，由 `templates/schemas/ai_brain_teaser.json` 严格校验结构，`courses/island/weeks/ai_brain_teaser.json`（`week: 121`）定义 4 个分龄主题关卡共 22 题。
  2. **零识字全语音优先（对齐 K1–K5 与 VA1–VA6）**：
     - 进关、切题、撕锦囊、展开与点读备选脑洞卡、翻牌揭晓反转答案与解析、切换「换我考波波」反转模式、通关颁奖，全部走 `Kit.speak`（托管态委托 `stage.demo_speak` -> 父窗口 `AudioArbiter` 仲裁，零裸调 `speechSynthesis.speak`）。
     - 注册 `Kit.setReadAloud(...)` 对接顶栏 `kit-read-aloud` 与波波点击；备选脑洞卡点读喇叭使用 `Kit.makeSpeakBtn(...)`，反考示范卡挂载 `Kit.attachSpeakBtn(...)`，全部显式标 `userInitiated: true`。
  3. **初始 DOM 零剧透 × 完整 `stage_context` × `stage.act` 双向联动**：
     - 未翻牌前 DOM 不渲染参考反转答案、解析与未拆锦囊文本；备选卡仅在用户点击「选脑洞卡」后渲染且 `is_answer` 仅存内存闭包。
     - 通过包装 `Kit.emit` 向 `stage.actions_sync` / `stage.interact_result` 注入完整 `stage_context`，开放 `reveal_hint`、`npc_react`、`judge_answer`（`exact`/`creative`/`close`/`miss`）、`flip_answer`、`next_riddle`、`switch_mode`、`complete_round`、`read_aloud` 等指令。
  4. **无 AI 降级人工闭环 & 全关卡回归接入（#1069）**：
     - 无 AI 时可撕锦囊 + 点读备选脑洞卡 / 直接翻牌揭秘 + 下一题完成全部题目并真实落库星星；接入 `all_levels_catalog.py` / `all_levels_player.py`（`science_ai` 分组）。
