# 目标 #1077 验收清单：《跨时空情境对话屋》（`ai_roleplay_world`）

1. **首发 4 大跨学科情境关与大纲解耦**：
   - 选课抽屉与 `/api/courses`、`/api/agent/navigate` 精准可见并可直达 4 关：`rp-london-bakery`、`rp-star-market`、`rp-tang-libai`、`rp-dino-camp`；
   - Schema 与语义校验拦截非法场景、缺失救生圈、空语音文案与非法找零金额（反向变异单测击杀）。
2. **AI 深度联动协议实证（`stage_context` + `stage.act`）**：
   - `/api/agent/state` 返回完整 `stage_context`（含 `role_persona`、`language_mode`、`supported_actions` 等）；
   - `serve_item`、`show_bill`、`give_coins`、`show_artifact`、`show_lifeline`、`npc_mood`、`advance_goal`、`read_aloud`、`complete_mission` 与 `voice.transcript` 实时驱动舞台变化；
   - `site.json` 与 `backend/app/tonglu.py` 三处 `system_prompt` 同步包含 `ai_roleplay_world` 说明且满足 `#1002` 3400 字预算硬限。
3. **无 AI 完整降级可玩 + 5 岁幼儿全语音闭环**：
   - 4 关均可纯点击完成全部任务闭环、弹出结算卡并在 SQLite `results` 表真实落库 4 条通关记录；
   - 自动开场播报、点哪读哪、大号重读、「语音救生圈」发声及 `#1064` `read_aloud` / 方案 A 全通。
4. **一号红线与四视口适配**：
   - `1024×768`、`390×844`、`352×626`、`844×390` 四视口无溢出无裁切、核心按钮 ≥44px、0 console error / pageerror / 4xx-5xx；
   - 纳入 `#979/#980` 全部 15 个 `mountCue` 模板碰撞矩阵 E2E 守卫与 `#1064` 全量 24 模板静态守卫。
5. **工程门禁与正式站上线实证**：
   - `build_templates.py --check`、`build_frontend.py --check`、全量静态护栏、后端全量 `pytest`、前端核心 E2E 与云端 CI 全绿后 squash 合并删分支；
   - 发布至 `https://kids-island.tonglu.ai/`（`site_id: c6a10e8f-ff03-465b-94ca-3adf9a3e682a`），保持私有（匿名 302）与 `/data/kids.db` 17 表零污染，完成多视口正式站实拍截图、隔离会话 `stage.act` 实证与 `verify_site_release.py` 校验。
