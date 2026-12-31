# 目标 #1075 设计说明：《奇幻探案局 · 自由提问推理》（`ai_detective`）

## 1. 背景与核心目标
响应属主 2026-12-30 两项最高权威诉求：
1. **AI 原生游戏**：设计真正充分利用常驻语音 AI 的开放式推理游戏（多角色 AI NPC 自由盘问 + 可视化侦探线索板实时联动）；
2. **幼儿完全不识字·全语音优先**：面向 5 岁不识字幼儿，每一关全部关键信息（案件背景、每个 NPC 身份与回答、每张钉上侦探板的线索与矛盾点、每个快捷提问气泡、指认候选卡与破案解析）全部通过清晰语音播报（自动播报 + 点哪读哪 + 大号「再听一遍」喇叭按钮），配合纯内联彩色绘本 SVG 图标，零识字也能全程玩通。

## 2. 架构设计
- **模板源码与编译**：`templates_src/ai_detective.src.html` → `python3 tools/build_templates.py` 生成自包含 `templates/ai_detective.html`（无外链、无 `<script src>`）。
- **轻量 `Kit.VoiceActions.setContextProvider(fn)` 扩展**（`templates_src/kit.js`）：向后兼容 0 破坏，将 `ai_detective` 紧凑导演剧本（<1.2KB，确保 `bridge/sync` 全量快照远低于 8192B 上限）实时并入 `stage_context`。
- **反剧透隔离**：`ai_director_secret`（`culprit_id` / `culprit_name` / `key_contradiction` / `truth_summary`）仅存在于 JS 内存闭包与上报给 AI 导演的 `stage_context`，初始渲染 DOM（`#app`）严禁出现任何真凶标识或真相剧透，直到破案结算才渲染揭晓。
- **`stage.act` 驱动协议**：支持 `focus_suspect`、`npc_react`、`pin_clue`（预设/AI 即兴线索）、`mark_contradiction`、`verdict_reveal`（含追问与颁奖）、`read_aloud`、`show_hint`、`ai_comment`、`celebrate`、`reset`。
- **固定框架 × 教学大纲解耦**：
  - Schema：`templates/schemas/ai_detective.json` + 示例 `templates/schemas/examples/ai_detective.json` + `generator/validator.py` 注册 `KNOWN_TEMPLATES` 与语义校验（唯一 ID、合法 `culprit_id`/`clue_id`、`min_clues` 范围、背景反剧透拦截）；
  - 首发 4 关独立模块：`courses/island/weeks/ai_detective.json`（Week 132）：《谁偷吃了熊奶奶的蜂蜜派》（4–6 岁）、《博物馆消失的恐龙蛋》（5–7 岁）、《彩虹药水奇案》（6–9 岁）、《神秘百宝箱·20 问》（6–10 岁）；
  - 无 AI 降级：内置大图标快捷「侦探提问气泡」，支持点选盘问、表情变化、钉板标矛盾、指认与颁徽章完整通关。
- **路由与站点助手同步**：更新 `director.py`、`main.py`、`daily_quest.py`、`learning_prefs.py`，以及 `site.json`（`agent` / `site_agent`）与 `backend/app/tonglu.py` 三处一致的系统提示词（严格控制在 3217/3400 字零告警预算内，≤3250 预警线，且完整保留 PR #124 通话态方案 A 与 `stage.act/read_aloud` 规则）。
