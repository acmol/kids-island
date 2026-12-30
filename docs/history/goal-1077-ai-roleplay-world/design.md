# 目标 #1077 设计说明：AI 原生游戏 4《跨时空情境对话屋》（`ai_roleplay_world`）

## 1. 背景与目标
响应用户原话（Task #17，2026-12-30）“启蒙岛能不能再设计一些能够充分利用 AI 的一些游戏？……做个几个，三四个”，在启蒙岛落地第 4 个 AI 原生游戏模板《跨时空情境对话屋》（`ai_roleplay_world`），将英语口语、生活数学、语文诗词历史与自然科学探索融入活态角色扮演舞台。

## 2. 核心机制与架构
1. **固定框架 × 教学大纲彻底解耦**：
   - 模板源码：`templates_src/ai_roleplay_world.src.html`（编译生成 `templates/ai_roleplay_world.html`）；
   - 严格 JSON Schema：`templates/schemas/ai_roleplay_world.json` 与 `generator/validator.py` 语义校验（强制校验 `greeting_speak`、`goals[].speak`、`quick_replies[].speak`、`lifelines[].speak` 及找零合法性）；
   - 首发 4 个跨学科关卡配置在 `courses/island/weeks/ai_roleplay_world.json`（Week 131）：
     1. `rp-london-bakery`：《伦敦魔法面包店（英语点单）》
     2. `rp-star-market`：《星际小老板的杂货铺（算账找零）》
     3. `rp-tang-libai`：《穿越唐朝：和李白对诗聊天》
     4. `rp-dino-camp`：《白垩纪连线：恐龙探险营地》
2. **AI 深度联动协议（`stage_context` + `stage.act` + 站点助手提示词）**：
   - 通过 `Kit.emit` 拦截注入完整 `stage_context`（`scenario`、`role_persona`、`language_mode`、`mission_goal`、`menu_items`、`tray_items`、`bill`、`artifacts_unlocked`、`lifeline_open`、`lifeline_cards`、`supported_actions`）；
   - 支持 12 类 `stage.act` 动作：`serve_item`、`show_bill`、`give_coins`、`show_artifact`、`show_lifeline`、`npc_mood`、`advance_goal`、`complete_mission`、`ai_comment`、`show_hint`、`read_aloud`、`reset`；
   - 兼容 `voice.transcript` 实时语音意图解析（自动识别救生圈求助、重读、点单、找零与解锁文物）；
   - 同步更新 `backend/app/tonglu.py`、`site.json`（`agent` + `site_agent` 三处字节级一致，控制在 `#1002` 3400 字符预算内），并接入 `director.py`、`main.py`、`daily_quest.py`、`learning_prefs.py` 语音导航与每日探险体系。
3. **全语音幼儿优先与无 AI 完整降级可玩**：
   - 对齐 `#1064`（PR #124）：关通话态进关自动播报、大号「再听一遍」与顶栏「🔊 读题」手动重读、点哪读哪（面包店英文发音）、一键呼出「语音救生圈」词卡；开通话态严格遵守方案 A（页面零直放，经 `suggestedSpeech` 转交波波统一 `[say]`）；
   - 无 AI 时纯点击货架/托盘/金币/文物明信片/对话短语卡即可完成 4 关全部任务闭环并真实落库得星。
4. **一号红线多视口适配**：
   - 100dvh 满屏绘本剧场、全内联离线 SVG、立体按压手感、0ms 音效动效、核心按钮 ≥44px；
   - 适配 `1024×768`、`390×844`、`352×626`、`844×390` 四视口无溢出无裁切无死锁，纳入 `#979/#980` 15 模板碰撞矩阵守卫。
