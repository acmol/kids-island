# 目标 #1074 设计与验收文档：《我是小老师 · 教笨笨机器人》（`ai_tutor_bot`）

## 1. 原始用户诉求（最高权威）
- （Task #17，2026-12-30）启蒙岛能不能再设计一些能够充分利用 AI 的一些游戏？不用我来挑，你都做出来了。做个几个，三四个。然后后面继续，我觉得好的你再继续去完善。
- （Task #17，2026-12-30 追加硬要求）而且你这个很多游戏一定要有语音的，这是幼儿游戏；前面启蒙的关卡特别是 5 岁左右的，没有语音小孩根本玩不了，每一关的关键信息全部一定要用语音说出来，小朋友根本不识字。

## 2. 核心设计方案
### 2.1 费曼反向教学舞台（`templates_src/ai_tutor_bot.src.html` → `templates/ai_tutor_bot.html`）
- **迷糊小机器人「波比」**：5 种 SVG 动态表情（`confused` 迷糊冒问号、`scratch` 抓耳挠腮、`spark` 眼睛发亮、`aha` 恍然大悟亮灯泡、`graduated` 戴皇冠欢呼升级）。
- **可视化错误黑板 / 实验台**：数据驱动支持 4 套跨学科互动场景（`math_concat` 苹果拼数纠错、`science_float` 橡皮泥小船沉浮实验台、`chinese_measure` 量词与古诗绘本纠错、`english_plural` 英语 `I have two apples` 词块纠错），随教学进度 `demoStage = 0→3` 现场动态演示。
- **悟性灯泡进度（0→3 星）与金句贴纸板**：每讲清一步点亮 1 颗立体灯泡并在黑板贴上孩子的口语金句便利贴，满 3 颗颁出「金牌小老师徽章」通关记星。

### 2.2 5 岁完全不识字全语音优先闭环
- 进关自动语音播报规则、题目与机器人犯的错（`Kit.speak(..., { essentialPrompt: true })` 经父窗口 `AudioArbiter` 单一音频仲裁，与实时 AI 通话严格零叠音冲突）。
- 显眼大号「再听一遍」喇叭按钮、`读黑板` 按钮、点击机器人重听、每张示范卡右上角独立 44×44px 小喇叭（先听卡片内容再选择）+ 错选语音追问 + 过关语音颁奖词。

### 2.3 站点助手 AI 导演联动协议（`stage_context` + `stage.act`）
- `Kit.reportState` 上报：`problem`、`bot_mistake`、`teaching_goal`、`key_points`、`received_points`、`understanding`（0→3）、`bot_mood`、`demo_stage`、`notes`、`graduated`。
- 支持 `stage.act` 指令：
  - `bot_try`：孩子只说“你错了”未给理由时，驱动机器人挠头追问并播报语音；
  - `bot_demo_step`：驱动黑板/实验台按孩子教的方法现场演示一步；
  - `bot_lightbulb`：点亮悟性灯泡并更新机器人表情与语音；
  - `bot_note`：把孩子的口语金句贴到黑板便利贴上（纯文本转义防 XSS）；
  - `bot_graduated`：机器人毕业欢呼、颁金牌小老师徽章并触发真实记分落库；
  - `read_aloud` / `show_hint` / `ai_comment`：朗读、提示高亮与点评联动。

### 2.4 课程包解耦、全护栏对齐与无 AI 降级
- 独立周包 `courses/island/weeks/ai_tutor_bot.json`（`week: 132`，与 `ai_roleplay_world` 的 `week: 131` 无冲突，标题「AI 创意玩法 · 我是小老师（教笨笨机器人）」），首发 4 关跨学科（数学 5 岁启蒙、科学沉浮、语文量词古诗、英语复数与 have），在选课抽屉靠前位置一眼可见；无 AI 时通过「点黑板找错处 + 点听/选图文示范卡」完整通关得星。
- 全面对齐最新 master 护栏：已接入 `Kit.setReadAloud`（通过 VA1–VA6 音频路由护栏与 K1–K5 零识字全语音护栏）、纳入 `all_levels_catalog.py` / `all_levels_player.py`（通过 #1069 全关卡覆盖守卫）、三处 `system_prompt` 严格字节级一致且控制在 3247/3250 零告警预算内（通过 SH1–SH5 `--strict-no-debt` 与 `verify_site_release.py --strict-proxy`），五视口（`1024×768`、`768×1024`、`390×844`、`352×626`、`844×390`）零裁切零重叠。
