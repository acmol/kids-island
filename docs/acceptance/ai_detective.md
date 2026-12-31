# 验收清单：《奇幻探案局 · 自由提问推理》（`ai_detective`，目标 #1075）

## 1. 功能与全语音验收项
- [x] `ai_detective` 注册于 `KNOWN_TEMPLATES`、`templates/ai_detective.html`、`templates/schemas/ai_detective.json` 与 `templates/schemas/examples/ai_detective.json`。
- [x] 4 个由浅入深关卡位于 `courses/island/weeks/ai_detective.json` 并接入选课抽屉：`ai-det-honey-pie`、`ai-det-dino-egg`、`ai-det-rainbow-potion`、`ai-det-mystery-box`。
- [x] **幼儿全语音优先**：进关自动播报案件背景；大号「再听一遍」喇叭与案发现场卡点读；切换聚焦 NPC 自动播报台词；对话气泡、侦探线索卡、快捷提问气泡、指认候选卡与破案解析全部支持语音播报与点哪读哪。
- [x] **反剧透与状态桥**：初始 `#app` DOM 零真凶/真相剧透，`stage_context` 实时暴露 `ai_director_secret` 且总快照 < 8192B（0 HTTP 422）。
- [x] **`stage.act` 全指令**：`focus_suspect`、`npc_react`、`pin_clue`、`mark_contradiction`、`verdict_reveal`、`read_aloud`、`show_hint`、`ai_comment`、`celebrate`、`reset` 均实测通过。
- [x] **无 AI 降级闭环**：不依赖 AI 即可通过快捷提问气泡收集线索、标矛盾、指认并获「小小大侦探徽章」与星星落库。

## 2. 视口、护栏与发布验收项
- [x] 四视口（`1024×768`、`390×844`、`352×626`、`844×390` 横屏）零横向溢出、零按钮裁切、核心按钮热区 ≥ 44px、0 console/pageerror/5xx/422 报错。
- [x] 已纳入 `COLLISION_MATRIX_LESSONS`（15 个 `mountCue` 模板全覆盖），所有静态门禁（experience v1~v4、parent jargon、voice wakeup v2~v7）、`build_templates.py --check`、`build_frontend.py --check`、`e2e_shards.py --verify` 与 `verify_site_release.py` 全绿。
- [x] 上线正式永久站 `https://kids-island.tonglu.ai/`（`site_id: c6a10e8f-ff03-465b-94ca-3adf9a3e682a`），保持私有访问（匿名 `/` 与 `/healthz` 302）与 `/data/kids.db` 17 表零污染。
