# 目标 #1076 验收记录：《魔法神笔造物主》（`ai_magic_studio`）

## 验收范围

1. **新增模板与 4 大主题造物工坊关卡**：`ai_magic_studio` 模板（`templates_src/ai_magic_studio.src.html` → `templates/ai_magic_studio.html`）、Schema（`templates/schemas/ai_magic_studio.json`）与 `courses/island/weeks/ai_magic_studio.json`（`week=133`：`ms-space-beast`、`ms-deep-sub`、`ms-magic-treehouse`、`ms-future-expo`）。
2. **AI 实时造物与即兴挑战闭环**：验证 `stage_context` 完整暴露及 `stage.act`（`conjure_creature`、`add_part`、`set_style`、`cast_effect`、`set_scene`、`spawn_quest`、`complete_quest`、`render_custom_svg`）实时驱动舞台与结算落库。
3. **动态 SVG 安全防 XSS**：后端单测与 Playwright 真实浏览器注入攻击载荷（`<script>`、`<svg onload=...>`、`<foreignObject>`、`javascript:`、`on*` 属性）验证零脚本执行、零危险节点/属性残留及反向变异击杀。
4. **无 AI 降级与零识字全语音**：4 关均可纯点击通关落库，防误触点读小喇叭 `Kit.attachSpeakBtn` 与 `Kit.setReadAloud` 通过 K1~K5 与 `#1069` 全关卡守卫。
5. **四视口一号红线与正式站上线**：`1024×768`、`390×844`、`352×626`、`844×390` 无裁切、核心按钮 ≥44px、零碰撞；合入 `master` 云端 CI 全绿后上线 `https://kids-island.tonglu.ai/`，保持 private（匿名 302）与 `/data/kids.db` 17 表零污染。
